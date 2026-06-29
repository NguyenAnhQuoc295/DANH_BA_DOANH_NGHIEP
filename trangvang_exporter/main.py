from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("TRANGVANG_DB", BASE_DIR / "trangvang.db")).resolve()
EXPORT_DIR = Path(os.getenv("TRANGVANG_EXPORT_DIR", BASE_DIR / "working" / "exports")).resolve()
STATIC_DIR = Path(__file__).resolve().parent / "static"
TRANGVANG_SOURCE_DOMAIN = "trangvangvietnam.com"
TRANGVANG_SOURCE_URL = "https://trangvangvietnam.com"
MASOTHUE_DOMAIN = "masothue.com"
MASOTHUE_INDUSTRY_PATH = "/tra-cuu-ma-so-thue-theo-nganh-nghe"

CONTACT_FILTER = "(coalesce(trim(ct.phone),'') <> '' OR coalesce(trim(ct.email),'') <> '')"
EXPORT_HEADERS = [
    "STT",
    "Tên Công Ty",
    "Địa Chỉ",
    "Số Điện Thoại",
    "Email",
    "Website",
    "Ngành Nghề",
    "Link",
]
CONTACT_HEADERS = ["Số Điện Thoại", "Email"]
EXCEL_ILLEGAL_CHARACTERS = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")
PHONE_CELL_SEPARATOR = re.compile(r"[,;\r\n]+")
TRANGVANG_LISTING_LINK = re.compile(
    r"<a[^>]+href=[\"']([^\"']*?/listings/[^\"']+)[\"'][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
JSON_LD_SCRIPT = re.compile(
    r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
MAILTO_LINK = re.compile(r"mailto:([^\"'>\s]+)", re.IGNORECASE)
TEL_LINK = re.compile(r"tel:([^\"'>\s]+)", re.IGNORECASE)
DEFAULT_HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}
MAX_AUTO_WORKERS = 8
MAX_CATEGORY_PAGE_SCAN = 1000
ESTIMATE_SAMPLE_CATEGORIES = 12
DETAIL_BATCH_FACTOR = 2
CANCEL_REQUESTED_STATUSES = {"cancel_requested", "cancelling"}
FINAL_JOB_STATUSES = {"completed", "failed", "cancelled", "canceled"}
PAGINATION_QUERY_KEYS = {"page", "p", "trang"}
ANCHOR_LINK_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.IGNORECASE | re.DOTALL)
HREF_ATTR_RE = re.compile(r"\bhref\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Category:
    id: int
    name: str
    url: str


@dataclass(frozen=True)
class LiveCategory:
    id: int | None
    name: str
    url: str


@dataclass(frozen=True)
class LiveListing:
    category: LiveCategory
    position: int
    name: str
    url: str


@dataclass(frozen=True)
class LiveCompany:
    listing: LiveListing
    name: str
    address: str
    phone: str
    fax: str
    email: str
    website: str
    tax_code: str
    founded_year: int | None
    employee_size: str
    business_type: str
    legal_representative: str
    status: str
    categories: list[str]
    raw_payload: dict[str, Any]


class SourcePayload(BaseModel):
    name: str
    domain: str
    start_url: str = ""
    adapter_key: str = "config"
    enabled: bool = True
    crawl_delay_seconds: float = Field(default=1.0, ge=0)
    config: dict[str, Any] = Field(default_factory=dict)
    notes: str = ""


class SmartPreviewPayload(BaseModel):
    category_urls: list[str] = Field(default_factory=list, max_length=5)
    limit_per_category: int = Field(default=10, ge=1, le=20)
    workers: int = Field(default=0, ge=0, le=32)
    delay_seconds: float = Field(default=1.0, ge=0)


class LoginPayload(BaseModel):
    username: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=1, max_length=512)
    remember: bool = False


app = FastAPI(title="IMM BDA")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

_category_cache: list[Category] | None = None
AUTH_COOKIE_NAME = "imm_bda_session"
AUTH_DEFAULT_MAX_AGE = 8 * 60 * 60
AUTH_REMEMBER_MAX_AGE = 7 * 24 * 60 * 60


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def sha256_text(value: Any) -> str:
    text = "" if value is None else str(value)
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def auth_username() -> str:
    return clean_text(os.getenv("IMM_BDA_LOGIN_USER", "admin"))


def auth_password_hash() -> str:
    return clean_text(os.getenv("IMM_BDA_PASSWORD_HASH", ""))


def auth_plain_password() -> str:
    return os.getenv("IMM_BDA_LOGIN_PASSWORD", "")


def auth_is_configured() -> bool:
    return bool(auth_password_hash() or auth_plain_password())


def auth_signing_secret() -> bytes:
    configured = os.getenv("IMM_BDA_SESSION_SECRET", "")
    if configured:
        return configured.encode("utf-8")
    material = auth_password_hash() or auth_plain_password()
    return hashlib.sha256(f"imm-bda-session:{material}".encode("utf-8")).digest()


def auth_cookie_secure() -> bool:
    return clean_text(os.getenv("IMM_BDA_COOKIE_SECURE", "")).casefold() in {"1", "true", "yes", "on"}


def verify_pbkdf2_password(password: str, encoded_hash: str) -> bool:
    try:
        scheme, iterations_text, salt_text, digest_text = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def verify_login_password(password: str) -> bool:
    encoded_hash = auth_password_hash()
    if encoded_hash:
        return verify_pbkdf2_password(password, encoded_hash)
    plain_password = auth_plain_password()
    return bool(plain_password) and hmac.compare_digest(password, plain_password)


def make_session_token(username: str, max_age: int) -> str:
    expires_at = int(time.time()) + max_age
    nonce = secrets.token_urlsafe(18)
    payload = f"{username}|{expires_at}|{nonce}"
    signature = hmac.new(auth_signing_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    raw = f"{payload}|{signature}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def read_session_token(token: str) -> dict[str, Any] | None:
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        username, expires_text, nonce, signature = raw.rsplit("|", 3)
        payload = f"{username}|{expires_text}|{nonce}"
        expected = hmac.new(auth_signing_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        expires_at = int(expires_text)
        if expires_at < int(time.time()):
            return None
        return {"username": username, "expires_at": expires_at}
    except Exception:
        return None


def request_session(request: Request) -> dict[str, Any] | None:
    token = request.cookies.get(AUTH_COOKIE_NAME, "")
    return read_session_token(token) if token else None


def safe_next_path(value: str) -> str:
    path = clean_text(value) or "/"
    if not path.startswith("/") or path.startswith("//"):
        return "/"
    if path.startswith("/login"):
        return "/"
    return path


def connect_db(read_only: bool = True) -> sqlite3.Connection:
    if read_only and not DB_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Không tìm thấy database: {DB_PATH}")

    if read_only:
        conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    else:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.create_function("sha256_text", 1, sha256_text)
    if read_only:
        conn.execute("PRAGMA query_only = ON")
    return conn


def clean_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def preview_cell_text(value: Any, first_fragment: bool = False) -> str:
    text = html.unescape(clean_text(value))
    if first_fragment and "<" in text:
        text = text.split("<", 1)[0]
    text = re.sub(r"<[^>]*>", " ", text)
    return " ".join(text.split())


def excel_text(value: Any) -> str:
    return EXCEL_ILLEGAL_CHARACTERS.sub("", clean_text(value))


def split_phone_cells(value: Any) -> list[str]:
    phones: list[str] = []
    seen: set[str] = set()

    for part in PHONE_CELL_SEPARATOR.split(excel_text(value)):
        phone = part.strip()
        if not phone or not re.search(r"\d", phone) or phone in seen:
            continue
        seen.add(phone)
        phones.append(phone)

    return phones


def case_text(value: str) -> str:
    return clean_text(value).casefold()


def strip_accents(value: str) -> str:
    text = clean_text(value).replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def slugify(value: str, fallback: str = "nganh") -> str:
    text = strip_accents(value).casefold()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60] or fallback


def normalize_url(value: str, base_url: str = TRANGVANG_SOURCE_URL) -> str:
    url = html.unescape(clean_text(value))
    if not url:
        return ""
    return urljoin(base_url, url)


def is_trangvang_category_url(value: str) -> bool:
    return bool(re.search(r"/categories/\d+/", clean_text(value)))


def is_trangvang_listing_url(value: str) -> bool:
    return bool(re.search(r"/listings/\d+/", clean_text(value)))


def iter_anchor_links(html_text: str, base_url: str) -> list[tuple[str, str, str]]:
    links: list[tuple[str, str, str]] = []
    for match in ANCHOR_LINK_RE.finditer(html_text):
        attrs = match.group(1)
        href_match = HREF_ATTR_RE.search(attrs)
        if href_match is None:
            continue
        href = href_match.group(2)
        url = normalize_url(href, base_url)
        if not url:
            continue
        links.append((url, clean_link_label(match.group(2)), attrs))
    return links


def normalize_page_url(value: str) -> str:
    parsed = urlparse(normalize_url(value))
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, ""))


def page_group_key(value: str) -> str:
    parsed = urlparse(normalize_url(value))
    query = [
        (key, val)
        for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if key.casefold() not in PAGINATION_QUERY_KEYS
    ]
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), parsed.params, urlencode(query), ""))


def page_number_from_url(value: str) -> int | None:
    parsed = urlparse(normalize_url(value))
    for key, val in parse_qsl(parsed.query, keep_blank_values=True):
        if key.casefold() in PAGINATION_QUERY_KEYS and re.fullmatch(r"\d+", val or ""):
            number = int(val)
            return number if number > 0 else None
    return None


def number_from_label(value: str) -> int | None:
    label = preview_cell_text(value)
    return int(label) if re.fullmatch(r"\d+", label) else None


def looks_like_next_page_label(label: str, attrs: str) -> bool:
    text = strip_accents(f"{label} {attrs}").casefold()
    if re.search(r"\b(next|tiep|trang sau|sau|forward)\b", text):
        return True
    compact = preview_cell_text(label)
    return compact in {">", ">>", "›", "»", "Next"}


def same_pagination_group(current_url: str, candidate_url: str) -> bool:
    if normalize_domain(current_url) != normalize_domain(candidate_url):
        return False
    if page_group_key(current_url) == page_group_key(candidate_url):
        return True
    current_path = urlparse(normalize_url(current_url)).path.rstrip("/")
    candidate_path = urlparse(normalize_url(candidate_url)).path.rstrip("/")
    if not current_path or not candidate_path:
        return False
    return (
        candidate_path.startswith(current_path + "/")
        or current_path.startswith(candidate_path + "/")
    )


def find_next_listing_page_url(
    current_url: str,
    html_text: str,
    visited_urls: set[str],
) -> str:
    current_page = page_number_from_url(current_url) or 1
    candidates: list[tuple[int, int, str]] = []
    for url, label, attrs in iter_anchor_links(html_text, current_url):
        if not url.startswith(("http://", "https://")):
            continue
        normalized = normalize_page_url(url)
        if normalized in visited_urls:
            continue
        if not same_pagination_group(current_url, url):
            continue
        url_page = page_number_from_url(url)
        label_page = number_from_label(label)
        is_next = looks_like_next_page_label(label, attrs)
        target_page = url_page or label_page
        if target_page is not None and target_page <= current_page:
            continue
        if is_next:
            candidates.append((0, target_page or current_page + 1, normalized))
        elif target_page is not None:
            priority = 1 if target_page == current_page + 1 else 2
            candidates.append((priority, target_page, normalized))

    if not candidates:
        return ""
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    return candidates[0][2]


def parse_loose_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return int(value) if value >= 0 else default
    text = clean_text(value)
    if not text:
        return default
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else default


def extract_jsonld_number_of_items(html_text: str) -> int:
    for data in load_json_ld_objects(html_text):
        if not isinstance(data, dict):
            continue
        value = data.get("numberOfItems") or data.get("numberOfElements")
        total = parse_loose_int(value)
        if total > 0:
            return total
        item_list = data.get("mainEntity")
        if isinstance(item_list, dict):
            total = parse_loose_int(item_list.get("numberOfItems"))
            if total > 0:
                return total
    return 0


def pagination_page_count(html_text: str, page_url: str) -> int:
    current_page = page_number_from_url(page_url) or 1
    max_page = current_page
    for url, label, _attrs in iter_anchor_links(html_text, page_url):
        if not same_pagination_group(page_url, url):
            continue
        max_page = max(max_page, page_number_from_url(url) or number_from_label(label) or 0)
    return max_page


def estimate_total_from_listing_page(
    page_url: str,
    html_text: str,
    first_page_count: int,
) -> tuple[int, int]:
    item_total = extract_jsonld_number_of_items(html_text)
    page_total = pagination_page_count(html_text, page_url)
    if item_total > 0:
        return item_total, max(page_total, 1)
    if first_page_count > 0 and page_total > 1:
        return first_page_count * page_total, page_total
    return first_page_count, 1 if first_page_count > 0 else 0


def duration_text(seconds: int) -> str:
    seconds = max(int(seconds), 0)
    if seconds < 60:
        return f"~{max(seconds, 1)} giây"
    minutes = seconds // 60
    if minutes < 60:
        return f"~{minutes} phút"
    hours = minutes // 60
    rem_minutes = minutes % 60
    if hours < 24:
        return f"~{hours} giờ {rem_minutes} phút" if rem_minutes else f"~{hours} giờ"
    days = hours // 24
    rem_hours = hours % 24
    return f"~{days} ngày {rem_hours} giờ" if rem_hours else f"~{days} ngày"


def estimate_crawl_seconds(
    company_total: int,
    listing_page_total: int,
    category_total: int,
    workers: int,
    delay_seconds: float,
    live: bool,
) -> int:
    if not live:
        return max(3, int(company_total * 0.0008 + category_total * 0.002 + 3))
    workers = max(workers, 1)
    request_total = max(company_total + listing_page_total + 1, 1)
    delay_cost = request_total * max(delay_seconds, 0)
    listing_network = max(listing_page_total, category_total, 1) * 0.45
    detail_network = company_total * 0.45 / workers
    return max(5, int(delay_cost + listing_network + detail_network))


def resolve_worker_count(value: Any = None) -> int:
    try:
        workers = int(value or 0)
    except (TypeError, ValueError):
        workers = 0
    if workers > 0:
        return max(1, min(workers, 32))
    cpu_count = os.cpu_count() or 4
    return max(2, min(cpu_count, MAX_AUTO_WORKERS))


def parse_positive_int(value: Any, default: int | None = None) -> int | None:
    if value in (None, "", 0, "0"):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


class RequestRateLimiter:
    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = max(float(delay_seconds or 0), 0)
        self._lock = threading.Lock()
        self._last_request_at = 0.0

    def wait(self) -> None:
        if self.delay_seconds <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait_for = self.delay_seconds - (now - self._last_request_at)
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_request_at = time.monotonic()


def fetch_live_html(url: str, limiter: RequestRateLimiter | None = None, timeout: int = 30) -> str:
    if limiter is not None:
        limiter.wait()
    request = Request(normalize_url(url), headers=DEFAULT_HTTP_HEADERS)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            content_type = response.headers.get("content-type", "")
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} khi tải {url}") from exc
    except URLError as exc:
        raise RuntimeError(f"Lỗi mạng khi tải {url}: {exc.reason}") from exc

    charset_match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    charset = charset_match.group(1) if charset_match else "utf-8"
    return raw.decode(charset, errors="replace")


def extract_title(text: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    return preview_cell_text(match.group(1)) if match else ""


def clean_link_label(value: str) -> str:
    return preview_cell_text(value).replace("+ Chi tiết...", "").strip()


def link_label_rank(value: str) -> tuple[int, int]:
    text = clean_text(value)
    return (0 if not text or re.fullmatch(r"\d+", text) else 1, len(text))


def should_replace_link_candidate(
    current: tuple[int, str] | None,
    score: int,
    label: str,
) -> bool:
    if current is None:
        return True
    current_score, current_label = current
    return score > current_score or (
        score == current_score and link_label_rank(label) > link_label_rank(current_label)
    )


def extract_live_listings(category: LiveCategory, html_text: str, limit: int | None = None) -> list[LiveListing]:
    listings: list[LiveListing] = []
    seen: set[str] = set()
    for href, label in TRANGVANG_LISTING_LINK.findall(html_text):
        url = normalize_url(href)
        if not url or url in seen:
            continue
        name = clean_link_label(label)
        if not name:
            continue
        seen.add(url)
        listings.append(LiveListing(category=category, position=len(listings) + 1, name=name, url=url))
        if limit and len(listings) >= limit:
            break
    return listings


def load_json_ld_objects(html_text: str) -> list[Any]:
    objects: list[Any] = []
    for match in JSON_LD_SCRIPT.finditer(html_text):
        raw = html.unescape(match.group(1).strip())
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            objects.extend(data)
        else:
            objects.append(data)
    return objects


def jsonld_type_contains(data: dict[str, Any], expected: str) -> bool:
    value = data.get("@type")
    if isinstance(value, list):
        return any(case_text(str(item)) == case_text(expected) for item in value)
    return case_text(str(value)) == case_text(expected)


def pick_business_jsonld(html_text: str) -> dict[str, Any]:
    for data in load_json_ld_objects(html_text):
        if isinstance(data, dict) and (
            jsonld_type_contains(data, "LocalBusiness") or jsonld_type_contains(data, "Organization")
        ):
            return data
    return {}


def value_list(*values: Any) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, list):
            candidates = value
        else:
            candidates = [value]
        for candidate in candidates:
            text = preview_cell_text(candidate)
            if text and text not in seen:
                seen.add(text)
                output.append(text)
    return output


def parse_founded_year(value: Any) -> int | None:
    match = re.search(r"\d{4}", clean_text(value))
    return int(match.group(0)) if match else None


def smart_visible_text(html_text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html_text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|section|article|h[1-6])>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def smart_first_labeled_value(text: str, labels: list[str]) -> str:
    for label in labels:
        pattern = rf"(?im)^\s*{re.escape(label)}\s*[:：-]\s*(.+)$"
        match = re.search(pattern, text)
        if match:
            return preview_cell_text(match.group(1))
    for label in labels:
        pattern = rf"(?is){re.escape(label)}\s*[:：-]\s*(.{{1,180}})"
        match = re.search(pattern, text)
        if match:
            value = re.split(r"\n|(?:\s{2,})", match.group(1), maxsplit=1)[0]
            return preview_cell_text(value)
    return ""


def smart_extract_external_links(html_text: str, page_url: str) -> list[str]:
    page_domain = normalize_domain(page_url)
    links: list[str] = []
    seen: set[str] = set()
    for href in re.findall(r"<a[^>]+href=[\"']([^\"']+)[\"']", html_text, re.IGNORECASE):
        url = normalize_url(href, page_url)
        domain = normalize_domain(url)
        if not url.startswith(("http://", "https://")):
            continue
        if not domain or domain == page_domain:
            continue
        if any(blocked in domain for blocked in ("facebook.com", "zalo.me", "google.", "youtube.com")):
            continue
        if url not in seen:
            seen.add(url)
            links.append(url)
    return links


def looks_like_company_name(text: str) -> bool:
    lower_text = text.lower()
    company_keywords = (
        "tnhh", "cổ phần", "co.ltd", "co.,", "co.,ltd", "ltd", "jsc", "corp",
        "corporation", "một thành viên", "1 thành viên", "chi nhánh",
        "văn phòng đại diện", "vpđd", "hợp tác xã", "tư nhân", "cong ty", "công ty"
    )
    if len(lower_text) >= 10 and any(kw in lower_text for kw in company_keywords):
        return True
    return False


def is_masothue_url(url: str) -> bool:
    return MASOTHUE_DOMAIN in normalize_domain(url)


def is_masothue_industry_url(url: str) -> bool:
    return is_masothue_url(url) and MASOTHUE_INDUSTRY_PATH in clean_text(url)


def is_masothue_industry_index_url(url: str) -> bool:
    path = clean_text(url).split("?", 1)[0].split("#", 1)[0].rstrip("/")
    return is_masothue_url(path) and path.endswith(MASOTHUE_INDUSTRY_PATH)


def clean_masothue_industry_name(value: Any) -> str:
    text = preview_cell_text(value)
    text = re.sub(r"\s*-\s*MaSoThue(?:\.com)?\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Mã\s+số\s+thuế\s+công\s+ty\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Ma\s+so\s+thue\s+cong\s+ty\s+", "", text, flags=re.IGNORECASE)
    text = text.strip(" -")
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text


def extract_masothue_industry_name(html_text: str, category_url: str, fallback: Any = "") -> str:
    nav_match = re.search(
        r"<nav[^>]+(?:BreadcrumbList|woocommerce-breadcrumb)[^>]*>(.*?)</nav>",
        html_text,
        re.IGNORECASE | re.DOTALL,
    )
    if nav_match:
        nav_html = nav_match.group(1)
        industry_anchor = list(
            re.finditer(
                rf"<a[^>]+href=[\"'][^\"']*{re.escape(MASOTHUE_INDUSTRY_PATH)}/?[\"'][^>]*>.*?</a>",
                nav_html,
                re.IGNORECASE | re.DOTALL,
            )
        )
        if industry_anchor:
            text = clean_masothue_industry_name(nav_html[industry_anchor[-1].end():])
            if text:
                return text

        breadcrumb_text = preview_cell_text(nav_html)
        if "Ngành nghề" in breadcrumb_text:
            text = clean_masothue_industry_name(breadcrumb_text.rsplit("Ngành nghề", 1)[-1])
            if text:
                return text

    title = extract_title(html_text)
    return clean_masothue_industry_name(fallback or title or category_url)


def normalized_lookup_text(value: Any) -> str:
    text = strip_accents(clean_text(value)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def is_masothue_inactive_status(value: Any) -> bool:
    status = normalized_lookup_text(value)
    inactive_markers = (
        "ngung hoat dong va da hoan thanh thu tuc cham dut hieu luc mst",
        "ngung hoat dong va da dong mst",
        "khong hoat dong",
    )
    return any(marker in status for marker in inactive_markers)


def should_skip_masothue_company(company: LiveCompany) -> bool:
    return is_masothue_url(company.listing.url) and is_masothue_inactive_status(company.status)


def parse_masothue_company(listing: LiveListing, html_text: str) -> LiveCompany:
    name = ""
    h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, re.IGNORECASE | re.DOTALL)
    if h1_match:
        name = preview_cell_text(h1_match.group(1))
        # Clean name if it starts with tax code, e.g. "0500579177 - CÔNG TY TNHH..."
        clean_name_match = re.match(r"^\d{10}(?:-\d{3})?\s*-\s*(.+)$", name)
        if clean_name_match:
            name = clean_name_match.group(1).strip()
    if not name:
        name = listing.name

    # Extract table rows Key-Value
    table_data = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, re.IGNORECASE | re.DOTALL):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.IGNORECASE | re.DOTALL)
        if len(tds) >= 2:
            key = preview_cell_text(tds[0]).strip()
            val = preview_cell_text(tds[1]).strip()
            if key:
                table_data[key] = val

    tax_code = table_data.get("Mã số thuế", "")
    if not tax_code:
        # Fallback to URL path
        url_path = listing.url.split("/")[-1]
        mst_match = re.match(r"^(\d{10}(?:-\d{3})?)-", url_path)
        tax_code = mst_match.group(1) if mst_match else ""

    address = table_data.get("Địa chỉ", table_data.get("Địa chỉ Thuế", ""))
    phone = table_data.get("Điện thoại", "")
    if "Ẩn số điện thoại" in phone:
        phone = phone.replace("Ẩn số điện thoại", "").strip()

    website = table_data.get("Website", "")
    email = table_data.get("Email", "")
    status = table_data.get("Tình trạng", "")
    representative = table_data.get("Người đại diện", "")
    business_type = table_data.get("Loại hình DN", "")
    founded_year = parse_founded_year(table_data.get("Ngày hoạt động", ""))
    employee_size = table_data.get("Số lao động", "")

    # For Mã Số Thuế category crawls, one listing page represents one industry.
    categories_list = []
    representative_cat = clean_masothue_industry_name(listing.category.name)
    if representative_cat:
        categories_list.append(representative_cat)

    main_cat = table_data.get("Ngành nghề chính", "")
    if main_cat and not categories_list:
        categories_list.append(main_cat)

    return LiveCompany(
        listing=listing,
        name=name,
        address=address,
        phone=phone,
        fax="",
        email=email,
        website=website,
        tax_code=tax_code,
        founded_year=founded_year,
        employee_size=employee_size,
        business_type=business_type,
        legal_representative=representative,
        status=status,
        categories=categories_list,
        raw_payload=table_data,
    )


def smart_link_score(href: str, label: str, base_url: str) -> int:
    """Score a link to guess if it points to a company detail page."""
    url = normalize_url(href, base_url)
    if not url.startswith(("http://", "https://")):
        return -100
    lower_url = case_text(url)
    lower_label = case_text(label)
    if any(skip in lower_url for skip in ("javascript:", "mailto:", "tel:", "#", ".jpg", ".png", ".gif", ".pdf", "login", "signup", "register", "contact", "about")):
        return -100

    if is_masothue_url(base_url):
        # Company detail URLs on masothue start with a slash followed by 10 digits (optionally -xxx) and a dash
        # e.g., /0500579177-cong-ty-tnhh-lien-thuong-quoc-te
        path = url.split("?")[0].split("#")[0]
        if path.startswith("http"):
            path = "/" + "/".join(path.split("/")[3:])
        if re.match(r"^/(?:\d{10})(?:-\d{3})?-", path):
            return 100
        return -100

    score = 0
    if looks_like_company_name(label):
        score += 20
    detail_tokens = ("detail", "chi-tiet", "profile", "cong-ty", "co-phan", "tnhh", "doanh-nghiep", "hoso", "ho-so")
    if any(token in lower_url for token in detail_tokens):
        score += 10
    if re.search(r"/\d{4,}", lower_url) or re.search(r"-\d{4,}\.html?$", lower_url):
        score += 5
    if len(lower_label) >= 12:
        score += 3
    if any(token in lower_label for token in ("chi tiết", "detail", "xem thêm", "more", "xem chi tiết")):
        score += 5
    listing_tokens = ("category", "categories", "danh-muc", "nganh-nghe", "nganh", "linh-vuc", "danh-sach", "list", "search", "tim-kiem", "tag")
    if any(token in lower_url for token in listing_tokens):
        score -= 15
    if any(token in lower_label for token in ("ngành", "danh mục", "lĩnh vực", "directory", "category", "danh sách")):
        score -= 15
    return score


def smart_extract_detail_links(
    category_url: str,
    html_text: str,
    limit: int | None,
    category_name: str = "",
    page_url: str = "",
) -> list[LiveListing]:
    link_base_url = page_url or category_url
    title = extract_title(html_text)
    category_label = category_name
    if is_masothue_industry_url(category_url):
        title = extract_masothue_industry_name(html_text, category_url, category_name or title)
        category_label = clean_masothue_industry_name(category_name) or title
        if re.fullmatch(r"\d+", category_label):
            category_label = title
    category = LiveCategory(id=None, name=category_label or title, url=category_url)
    if normalize_domain(category_url) == TRANGVANG_SOURCE_DOMAIN:
        return extract_live_listings(category, html_text, limit)

    candidates: dict[str, tuple[int, str]] = {}
    for href, label_html in re.findall(r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html_text, re.IGNORECASE | re.DOTALL):
        label = clean_link_label(label_html)
        url = normalize_url(href, link_base_url)
        score = smart_link_score(href, label, link_base_url)
        if score < 3:
            continue
        current = candidates.get(url)
        if should_replace_link_candidate(current, score, label):
            candidates[url] = (score, label)

    ordered = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
    listings: list[LiveListing] = []
    limited_items = ordered if limit is None else ordered[:limit]
    for url, (_, label) in limited_items:
        listings.append(
            LiveListing(
                category=category,
                position=len(listings) + 1,
                name=label or url,
                url=url,
            )
        )
    return listings


def smart_parse_company(listing: LiveListing, html_text: str) -> LiveCompany:
    if is_masothue_url(listing.url):
        return parse_masothue_company(listing, html_text)

    business = pick_business_jsonld(html_text)
    visible = smart_visible_text(html_text)
    address_data = business.get("address") if isinstance(business.get("address"), dict) else {}
    address = ", ".join(
        value_list(
            address_data.get("streetAddress") if isinstance(address_data, dict) else "",
            address_data.get("addressRegion") if isinstance(address_data, dict) else "",
            smart_first_labeled_value(visible, ["Địa chỉ", "Dia chi", "Address", "Location"]),
        )
    )
    contact_point = business.get("contactPoint") if isinstance(business.get("contactPoint"), dict) else {}
    phone_values = value_list(
        business.get("telephone"),
        contact_point.get("telephone") if isinstance(contact_point, dict) else "",
        TEL_LINK.findall(html_text),
        re.findall(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,11}(?!\d)", visible),
    )
    email_values = value_list(
        business.get("email"),
        MAILTO_LINK.findall(html_text),
        re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", visible),
    )
    page_domain = normalize_domain(listing.url)
    filtered_email_values = [
        email_value
        for email_value in email_values
        if normalize_domain(email_value.split("@")[-1]) != page_domain
    ]
    if filtered_email_values:
        email_values = filtered_email_values
    page_domain = normalize_domain(listing.url)
    domain_label_links = []
    for href, label_html in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html_text, re.IGNORECASE | re.DOTALL):
        label = clean_link_label(label_html)
        url = normalize_url(href, listing.url)
        domain = normalize_domain(url)
        if not url.startswith(("http://", "https://")) or not domain or domain == page_domain:
            continue
        if any(blocked in domain for blocked in ("facebook.com", "zalo.me", "google.", "youtube.com", "instagram.com", "twitter.com", "tiktok.com")):
            continue
        label_lower = label.lower()
        if any(suffix in label_lower for suffix in (".com", ".vn", ".net", ".org", ".edu", ".gov", ".biz", ".info")):
            domain_label_links.append(url)
        elif any(token in label_lower for token in ("website", "trang web", "ghé thăm", "visit", "url", "link web")):
            domain_label_links.append(url)

    web_from_text = smart_first_labeled_value(visible, ["Website", "Web", "Trang web", "Homepage"])
    if web_from_text:
        web_from_text = web_from_text.strip()
        if normalize_domain(web_from_text) == page_domain or any(skip in web_from_text.lower() for skip in ("cập nhật", "update", "chưa có", "none", "không", "n/a")):
            web_from_text = ""
        else:
            if not web_from_text.startswith(("http://", "https://")):
                web_from_text = "http://" + web_from_text

    external_links = smart_extract_external_links(html_text, listing.url)
    website_values = value_list(
        business.get("sameAs"),
        business.get("url") if normalize_domain(business.get("url", "")) != page_domain else "",
        domain_label_links,
        web_from_text,
        external_links[:1],
    )
    categories = value_list(
        business.get("knowsAbout"),
        smart_first_labeled_value(visible, ["Ngành nghề", "Nganh nghe", "Industry", "Business line", "Lĩnh vực"]),
        listing.category.name,
    )
    title_name = extract_title(html_text).split("|", 1)[0].strip()
    name = preview_cell_text(business.get("name") or "", first_fragment=True)
    if not name:
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, re.IGNORECASE | re.DOTALL)
        name = preview_cell_text(h1.group(1), first_fragment=True) if h1 else ""
    if not name:
        name = preview_cell_text(listing.name or title_name, first_fragment=True)

    employee_size = business.get("numberOfEmployees")
    if isinstance(employee_size, dict):
        employee_size = employee_size.get("value")

    return LiveCompany(
        listing=listing,
        name=name,
        address=address,
        phone=", ".join(phone_values[:5]),
        fax="",
        email=", ".join(email_values[:5]),
        website=website_values[0] if website_values else "",
        tax_code=preview_cell_text(business.get("taxID")),
        founded_year=parse_founded_year(business.get("foundingDate")),
        employee_size=preview_cell_text(employee_size),
        business_type=preview_cell_text(business.get("additionalType")),
        legal_representative="",
        status="",
        categories=categories,
        raw_payload=business,
    )


def smart_fetch_company(listing: LiveListing, limiter: RequestRateLimiter) -> LiveCompany:
    html_text = fetch_live_html(listing.url, limiter)
    return smart_parse_company(listing, html_text)


def smart_link_is_listing_page(href: str, label: str, base_url: str) -> int:
    """Score a link to guess if it points to a listing/category page (not a detail page)."""
    url = normalize_url(href, base_url)
    if not url.startswith(("http://", "https://")):
        return -100
    lower_url = case_text(url)
    lower_label = case_text(label)
    if any(skip in lower_url for skip in ("javascript:", "mailto:", "tel:", "#", ".jpg", ".png", ".gif", ".pdf", "login", "signup", "register", "contact", "about")):
        return -100
    base_domain = normalize_domain(base_url)
    link_domain = normalize_domain(url)
    if link_domain != base_domain:
        return -100
    if looks_like_company_name(label):
        return -100

    if is_masothue_url(base_url):
        # Category URLs on masothue look like: /tra-cuu-ma-so-thue-theo-nganh-nghe/...
        if is_masothue_industry_index_url(url):
            return -100
        if is_masothue_industry_url(url):
            return 100
        return -100

    score = 0
    listing_tokens = (
        "category", "categories", "danh-muc", "nganh-nghe", "nganh",
        "linh-vuc", "directory", "danh-sach", "list", "tim-kiem",
        "search", "catalog", "tag", "topic", "sector", "industry"
    )
    if any(token in lower_url for token in listing_tokens):
        score += 15
    if any(token in lower_label for token in ("ngành", "danh mục", "lĩnh vực", "directory", "category", "danh sách", "tất cả")):
        score += 10
    detail_tokens = ("detail", "chi-tiet", "profile", "cong-ty", "co-phan", "tnhh", "doanh-nghiep")
    if any(token in lower_url for token in detail_tokens):
        score -= 15
    if len(lower_label) >= 3 and len(lower_label) <= 50:
        score += 2
    else:
        score -= 5
    if lower_url.rstrip("/") == case_text(base_url).rstrip("/"):
        score -= 20
    return score


def smart_discover_listing_urls(
    start_url: str,
    limiter: RequestRateLimiter,
    max_pages: int | None = None,
) -> list[LiveCategory]:
    """Discover category/listing page URLs by crawling the start URL."""
    html_text = fetch_live_html(start_url, limiter)
    title = extract_title(html_text)
    if is_masothue_industry_url(start_url) and not is_masothue_industry_index_url(start_url):
        return [
            LiveCategory(
                id=None,
                name=extract_masothue_industry_name(html_text, start_url, title or start_url),
                url=normalize_url(start_url),
            )
        ]

    candidates: dict[str, tuple[int, str]] = {}
    for href, label_html in re.findall(
        r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        html_text,
        re.IGNORECASE | re.DOTALL,
    ):
        label = clean_link_label(label_html)
        url = normalize_url(href, start_url)
        score = smart_link_is_listing_page(href, label, start_url)
        if score < 3:
            continue
        current = candidates.get(url)
        if should_replace_link_candidate(current, score, label):
            candidates[url] = (score, label)

    ordered = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
    limit = max_pages if max_pages is not None else len(ordered)
    categories: list[LiveCategory] = []
    for url, (_, label) in ordered[:limit]:
        categories.append(LiveCategory(id=None, name=label or url, url=url))

    if not categories:
        categories.append(LiveCategory(id=None, name=title or start_url, url=start_url))

    return categories


def collect_smart_listings(
    categories: list[LiveCategory],
    limiter: RequestRateLimiter,
    max_companies: int | None,
    limit_per_category: int | None = 20,
    check_cancel: Callable[[], None] | None = None,
) -> list[LiveListing]:
    """Fetch each category page, including pagination, and extract detail links."""
    check_cancel = check_cancel or (lambda: None)
    listings: list[LiveListing] = []
    seen: set[str] = set()
    for category in categories:
        check_cancel()
        page_url = category.url
        visited_pages: set[str] = set()
        category_count = 0
        pages_scanned = 0
        while page_url and pages_scanned < MAX_CATEGORY_PAGE_SCAN:
            check_cancel()
            if max_companies and len(listings) >= max_companies:
                break
            if limit_per_category and category_count >= limit_per_category:
                break

            normalized_page = normalize_page_url(page_url)
            if normalized_page in visited_pages:
                break
            visited_pages.add(normalized_page)
            pages_scanned += 1

            global_remaining = max_companies - len(listings) if max_companies else None
            category_remaining = limit_per_category - category_count if limit_per_category else None
            limits = [value for value in (global_remaining, category_remaining) if value is not None]
            effective_limit = min(limits) if limits else None
            if effective_limit is not None and effective_limit <= 0:
                break

            try:
                html_text = fetch_live_html(page_url, limiter)
            except Exception:
                break
            check_cancel()

            found = smart_extract_detail_links(category.url, html_text, effective_limit, category.name, page_url)
            for listing in found:
                if listing.url in seen:
                    continue
                seen.add(listing.url)
                listings.append(
                    LiveListing(
                        category=listing.category,
                        position=len(listings) + 1,
                        name=listing.name,
                        url=listing.url,
                    )
                )
                category_count += 1
                if max_companies and len(listings) >= max_companies:
                    break
                if limit_per_category and category_count >= limit_per_category:
                    break

            next_page_url = find_next_listing_page_url(page_url, html_text, visited_pages)
            if not next_page_url:
                break
            page_url = next_page_url
        if max_companies and len(listings) >= max_companies:
            break
    return listings


def smart_source_live_options(source: sqlite3.Row, options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build crawl options for a smart-adapter source."""
    config = decode_config(source["config_json"])
    options = options or {}
    delay = options.get("delay_seconds", config.get("delay_seconds", source["crawl_delay_seconds"]))
    try:
        delay_seconds = float(delay)
    except (TypeError, ValueError):
        delay_seconds = float(source["crawl_delay_seconds"] or 1.0)
    return {
        "workers": resolve_worker_count(options.get("workers", config.get("workers", 0))),
        "delay_seconds": max(delay_seconds, 0),
        "max_categories": parse_positive_int(options.get("max_categories", config.get("max_categories"))),
        "max_companies": parse_positive_int(options.get("max_companies", config.get("max_companies"))),
        "start_url": clean_text(options.get("start_url")) or clean_text(config.get("start_url")) or clean_text(source["start_url"]),
    }


def preview_smart_live_source(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    limit: int,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Preview companies from a smart-adapter source by live-crawling."""
    live_options = smart_source_live_options(source, options)
    start_url = live_options["start_url"]
    if not start_url:
        raise HTTPException(status_code=400, detail="Nguồn smart cần có URL bắt đầu")

    limiter = RequestRateLimiter(float(live_options["delay_seconds"]))
    categories = smart_discover_listing_urls(
        start_url, limiter, live_options["max_categories"] or 5,
    )
    listings = collect_smart_listings(categories, limiter, limit, limit)
    workers = min(resolve_worker_count(live_options["workers"]), max(len(listings), 1))

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    source_id = int(source["id"])
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {executor.submit(smart_fetch_company, listing, limiter): listing for listing in listings}
        for future in as_completed(future_map):
            listing = future_map[future]
            try:
                company = future.result()
                if should_skip_masothue_company(company):
                    continue
                status = live_source_status(conn, source_id, company)
                rows.append(live_company_to_preview_row(company, status, len(rows) + 1))
            except Exception as exc:
                errors.append({"url": listing.url, "error": str(exc)})

    rows.sort(key=lambda row: row["stt"])
    sample_counts = {"new": 0, "updated": 0, "unchanged": 0}
    for row in rows:
        status = row.get("status", "new")
        if status in sample_counts:
            sample_counts[status] += 1

    return {
        "source_id": source_id,
        "limit": limit,
        "live": True,
        "smart": True,
        "workers": workers,
        "category_total": len(categories),
        "listing_url_total": len(listings),
        "company_total": len(rows),
        "new_count": sample_counts["new"],
        "tracked_count": sample_counts["updated"] + sample_counts["unchanged"],
        "missing_count": 0,
        "sample_new_count": sample_counts["new"],
        "sample_updated_count": sample_counts["updated"],
        "sample_unchanged_count": sample_counts["unchanged"],
        "per_category": [{"url": c.url, "title": c.name, "listing_count": "?"} for c in categories[:10]],
        "errors": errors[:20],
        "rows": rows,
    }


def run_smart_live_crawl(
    conn: sqlite3.Connection,
    job_id: int,
    source_id: int,
    options: dict[str, Any] | None = None,
) -> None:
    """Full crawl pipeline for smart-adapter sources."""
    source = get_source_row(conn, source_id)
    live_options = smart_source_live_options(source, options)
    start_url = live_options["start_url"]
    if not start_url:
        raise RuntimeError("Nguồn smart cần có URL bắt đầu")

    workers = resolve_worker_count(live_options["workers"])
    limiter = RequestRateLimiter(float(live_options["delay_seconds"]))
    timestamp = now_text()
    max_companies = live_options["max_companies"]
    check_cancel = lambda: raise_if_job_cancelled(conn, job_id, clean_text(conn.execute("SELECT phase FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()["phase"]))

    # Phase 1: Discover listing/category URLs
    check_cancel()
    update_job(conn, job_id, phase="smart_discover")
    add_job_log(conn, job_id, f"Smart: Đang khám phá trang danh sách từ {start_url}", "smart_discover")
    conn.commit()

    check_cancel()
    categories = smart_discover_listing_urls(
        start_url, limiter, live_options["max_categories"],
    )
    check_cancel()
    update_job(conn, job_id, total_categories=len(categories))
    add_job_log(
        conn, job_id,
        f"Smart: Tìm thấy {len(categories)} trang danh sách, "
        f"tối đa {max_companies or 'tất cả'} công ty, {workers} luồng, "
        f"delay {float(live_options['delay_seconds']):g}s.",
        "smart_discover",
    )
    conn.commit()

    # Phase 2: Extract detail links from listing pages
    check_cancel()
    update_job(conn, job_id, phase="smart_listings")
    conn.commit()
    listings = collect_smart_listings(
        categories,
        limiter,
        max_companies,
        None if max_companies is None else 20,
        lambda: raise_if_job_cancelled(conn, job_id, "smart_listings"),
    )
    check_cancel()
    update_job(conn, job_id, total_companies=len(listings))
    add_job_log(conn, job_id, f"Smart: Đã lấy {len(listings):,} URL chi tiết công ty.", "smart_listings")
    conn.commit()

    if not listings:
        add_job_log(conn, job_id, "Smart: Không tìm thấy URL chi tiết công ty nào.", "smart_listings", "error")
        update_job(conn, job_id, error_count=1)
        conn.commit()
        return

    # Phase 3: Fetch and save company details
    check_cancel()
    update_job(conn, job_id, phase="smart_details")
    conn.commit()
    counters = {"new": 0, "updated": 0, "unchanged": 0, "skipped": 0, "errors": 0, "processed": 0}
    max_workers = min(workers, len(listings))
    batch_size = max(max_workers * DETAIL_BATCH_FACTOR, 1)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for start in range(0, len(listings), batch_size):
            raise_if_job_cancelled(conn, job_id, "smart_details")
            batch = listings[start:start + batch_size]
            future_map = {executor.submit(smart_fetch_company, listing, limiter): listing for listing in batch}
            for future in as_completed(future_map):
                raise_if_job_cancelled(conn, job_id, "smart_details")
                listing = future_map[future]
                try:
                    company = future.result()
                    if should_skip_masothue_company(company):
                        counters["skipped"] += 1
                    else:
                        status = upsert_live_company(conn, source_id, company, timestamp)
                        counters[status] = counters.get(status, 0) + 1
                except Exception as exc:
                    counters["errors"] += 1
                    add_job_log(conn, job_id, f"{listing.url}: {exc}", "smart_details", "error")
                counters["processed"] += 1
                update_job(
                    conn,
                    job_id,
                    phase="smart_details",
                    processed_companies=counters["processed"],
                    new_count=counters["new"],
                    updated_count=counters["updated"],
                    unchanged_count=counters["unchanged"],
                    error_count=counters["errors"],
                )
                if counters["processed"] % 5 == 0 or counters["processed"] == len(listings):
                    add_job_log(
                        conn,
                        job_id,
                        (
                            f"Smart detail {counters['processed']:,}/{len(listings):,}: "
                            f"mới {counters['new']:,}, cập nhật {counters['updated']:,}, "
                            f"không đổi {counters['unchanged']:,}, "
                            f"bỏ qua {counters['skipped']:,}, lỗi {counters['errors']:,}."
                        ),
                        "smart_details",
                    )
                conn.commit()
    conn.commit()



def preview_smart_adapter(payload: SmartPreviewPayload) -> dict[str, Any]:
    urls = [normalize_url(url) for url in payload.category_urls if clean_text(url)]
    urls = list(dict.fromkeys(urls))[:5]
    if not urls:
        raise HTTPException(status_code=400, detail="Nhập ít nhất 1 URL ngành/trang danh sách")

    limiter = RequestRateLimiter(float(payload.delay_seconds))
    listings: list[LiveListing] = []
    per_category: list[dict[str, Any]] = []
    for url in urls:
        html_text = fetch_live_html(url, limiter)
        title = extract_title(html_text)
        if is_masothue_industry_url(url):
            title = extract_masothue_industry_name(html_text, url, title)
        found = collect_smart_listings(
            [LiveCategory(id=None, name=title or url, url=url)],
            limiter,
            payload.limit_per_category,
            payload.limit_per_category,
        )
        per_category.append({"url": url, "title": title, "listing_count": len(found)})
        listings.extend(found)

    seen: set[str] = set()
    unique_listings: list[LiveListing] = []
    for listing in listings:
        if listing.url in seen:
            continue
        seen.add(listing.url)
        unique_listings.append(listing)

    workers = min(resolve_worker_count(payload.workers), max(len(unique_listings), 1))
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {executor.submit(smart_fetch_company, listing, limiter): listing for listing in unique_listings}
        for future in as_completed(future_map):
            listing = future_map[future]
            try:
                company = future.result()
                if should_skip_masothue_company(company):
                    continue
                rows.append(live_company_to_preview_row(company, "sample", len(rows) + 1))
            except Exception as exc:
                errors.append({"url": listing.url, "error": str(exc)})

    rows.sort(key=lambda row: row["stt"])
    return {
        "source_id": 0,
        "limit": payload.limit_per_category,
        "live": True,
        "smart": True,
        "workers": workers,
        "category_total": len(urls),
        "listing_url_total": len(unique_listings),
        "company_total": len(rows),
        "new_count": len(rows),
        "tracked_count": 0,
        "missing_count": 0,
        "sample_new_count": len(rows),
        "sample_updated_count": 0,
        "sample_unchanged_count": 0,
        "per_category": per_category,
        "errors": errors[:20],
        "rows": rows,
    }


MANAGEMENT_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS sources (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        domain TEXT NOT NULL UNIQUE,
        start_url TEXT NOT NULL DEFAULT '',
        adapter_key TEXT NOT NULL DEFAULT 'config',
        enabled INTEGER NOT NULL DEFAULT 1,
        crawl_delay_seconds REAL NOT NULL DEFAULT 1.0,
        config_json TEXT NOT NULL DEFAULT '{}',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_categories (
        id INTEGER PRIMARY KEY,
        source_id INTEGER NOT NULL,
        category_id INTEGER,
        source_category_key TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        last_crawled_at TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        last_error TEXT NOT NULL DEFAULT '',
        UNIQUE(source_id, source_category_key),
        FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY(category_id) REFERENCES categories(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS company_sources (
        id INTEGER PRIMARY KEY,
        company_id INTEGER NOT NULL,
        source_id INTEGER NOT NULL,
        source_url TEXT NOT NULL DEFAULT '',
        source_company_key TEXT NOT NULL,
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        last_crawled_at TEXT,
        last_hash TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active',
        last_error TEXT NOT NULL DEFAULT '',
        raw_name TEXT NOT NULL DEFAULT '',
        raw_payload_json TEXT NOT NULL DEFAULT '{}',
        UNIQUE(source_id, source_company_key),
        FOREIGN KEY(company_id) REFERENCES companies(id),
        FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crawl_jobs (
        id INTEGER PRIMARY KEY,
        source_id INTEGER NOT NULL,
        mode TEXT NOT NULL DEFAULT 'full',
        status TEXT NOT NULL DEFAULT 'queued',
        phase TEXT NOT NULL DEFAULT 'queued',
        total_categories INTEGER NOT NULL DEFAULT 0,
        total_companies INTEGER NOT NULL DEFAULT 0,
        processed_companies INTEGER NOT NULL DEFAULT 0,
        new_count INTEGER NOT NULL DEFAULT 0,
        updated_count INTEGER NOT NULL DEFAULT 0,
        unchanged_count INTEGER NOT NULL DEFAULT 0,
        missing_count INTEGER NOT NULL DEFAULT 0,
        error_count INTEGER NOT NULL DEFAULT 0,
        error_message TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        updated_at TEXT NOT NULL,
        FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crawl_job_logs (
        id INTEGER PRIMARY KEY,
        job_id INTEGER NOT NULL,
        level TEXT NOT NULL DEFAULT 'info',
        phase TEXT NOT NULL DEFAULT '',
        message TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(job_id) REFERENCES crawl_jobs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS company_change_logs (
        id INTEGER PRIMARY KEY,
        company_id INTEGER NOT NULL,
        source_id INTEGER NOT NULL,
        job_id INTEGER,
        field_name TEXT NOT NULL,
        old_value TEXT NOT NULL DEFAULT '',
        new_value TEXT NOT NULL DEFAULT '',
        changed_at TEXT NOT NULL,
        FOREIGN KEY(company_id) REFERENCES companies(id),
        FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY(job_id) REFERENCES crawl_jobs(id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sources_domain ON sources(domain)",
    "CREATE INDEX IF NOT EXISTS idx_source_categories_source ON source_categories(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_company_sources_source ON company_sources(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_company_sources_company ON company_sources(company_id)",
    "CREATE INDEX IF NOT EXISTS idx_company_sources_status ON company_sources(status)",
    "CREATE INDEX IF NOT EXISTS idx_crawl_jobs_source ON crawl_jobs(source_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_crawl_job_logs_job ON crawl_job_logs(job_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_company_change_logs_company ON company_change_logs(company_id, id DESC)",
)


def normalize_domain(value: str) -> str:
    domain = clean_text(value).casefold()
    domain = re.sub(r"^https?://", "", domain)
    domain = domain.split("/")[0].strip()
    return domain[4:] if domain.startswith("www.") else domain


def detect_source_adapter(domain: str, start_url: str = "") -> str:
    source_domain = normalize_domain(domain)
    start_domain = normalize_domain(start_url)
    if source_domain == TRANGVANG_SOURCE_DOMAIN or start_domain == TRANGVANG_SOURCE_DOMAIN:
        return "trangvang"
    return "smart"


def decode_config(value: Any) -> dict[str, Any]:
    try:
        data = json.loads(clean_text(value) or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def sync_source_categories(conn: sqlite3.Connection, source_id: int) -> int:
    timestamp = now_text()
    conn.execute(
        """
        INSERT OR IGNORE INTO source_categories (
            source_id,
            category_id,
            source_category_key,
            name,
            url,
            first_seen_at,
            last_seen_at,
            status
        )
        SELECT
            ?,
            id,
            COALESCE(NULLIF(TRIM(url), ''), 'category:' || id),
            COALESCE(name, ''),
            COALESCE(url, ''),
            ?,
            ?,
            'active'
        FROM categories
        """,
        (source_id, timestamp, timestamp),
    )
    conn.execute(
        """
        UPDATE source_categories
        SET
            category_id = (
                SELECT c.id
                FROM categories c
                WHERE COALESCE(NULLIF(TRIM(c.url), ''), 'category:' || c.id) = source_categories.source_category_key
                LIMIT 1
            ),
            name = (
                SELECT COALESCE(c.name, '')
                FROM categories c
                WHERE COALESCE(NULLIF(TRIM(c.url), ''), 'category:' || c.id) = source_categories.source_category_key
                LIMIT 1
            ),
            url = (
                SELECT COALESCE(c.url, '')
                FROM categories c
                WHERE COALESCE(NULLIF(TRIM(c.url), ''), 'category:' || c.id) = source_categories.source_category_key
                LIMIT 1
            ),
            last_seen_at = ?,
            status = 'active',
            last_error = ''
        WHERE source_id = ?
          AND EXISTS (
              SELECT 1
              FROM categories c
              WHERE COALESCE(NULLIF(TRIM(c.url), ''), 'category:' || c.id) = source_categories.source_category_key
          )
        """,
        (timestamp, source_id),
    )
    row = conn.execute(
        "SELECT COUNT(*) AS total FROM source_categories WHERE source_id = ?",
        (source_id,),
    ).fetchone()
    return int(row["total"] or 0)


def seed_default_source(conn: sqlite3.Connection) -> int | None:
    timestamp = now_text()
    config_json = json.dumps(
        {
            "pipeline": ["categories", "listings", "details"],
            "identity_key": "detail_url",
            "source": "existing_trangvang_db",
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO sources (
            name,
            domain,
            start_url,
            adapter_key,
            enabled,
            crawl_delay_seconds,
            config_json,
            notes,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, ?, 1, 1.0, ?, ?, ?, ?)
        """,
        (
            "Trang Vàng Việt Nam",
            TRANGVANG_SOURCE_DOMAIN,
            TRANGVANG_SOURCE_URL,
            "trangvang",
            config_json,
            "Nguồn mặc định được tạo từ dữ liệu Trang Vàng hiện có.",
            timestamp,
            timestamp,
        ),
    )
    row = conn.execute(
        "SELECT id FROM sources WHERE domain = ?",
        (TRANGVANG_SOURCE_DOMAIN,),
    ).fetchone()
    if row is None:
        return None
    source_id = int(row["id"])
    sync_source_categories(conn, source_id)
    return source_id


def ensure_management_schema() -> None:
    if not DB_PATH.exists():
        return

    with connect_db(read_only=False) as conn:
        for statement in MANAGEMENT_SCHEMA:
            conn.execute(statement)
        seed_default_source(conn)
        conn.commit()


@app.on_event("startup")
def startup() -> None:
    ensure_management_schema()


def load_categories() -> list[Category]:
    global _category_cache
    if _category_cache is not None:
        return _category_cache

    with connect_db() as conn:
        rows = conn.execute("SELECT id, name, url FROM categories ORDER BY name").fetchall()

    _category_cache = [
        Category(id=int(row["id"]), name=clean_text(row["name"]), url=clean_text(row["url"]))
        for row in rows
    ]
    return _category_cache


def parse_category_ids(raw_ids: str) -> list[int]:
    ids: list[int] = []
    for item in raw_ids.split(","):
        item = item.strip()
        if not item:
            continue
        if not item.isdigit():
            raise HTTPException(status_code=400, detail="category_ids không hợp lệ")
        ids.append(int(item))

    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        raise HTTPException(status_code=400, detail="Chưa chọn ngành nghề")
    return unique_ids


def category_rank(name: str, query: str) -> tuple[int, int, int]:
    query_value = case_text(query)
    name_value = case_text(name)
    if not query_value:
        return (0, 0, len(name_value))
    if name_value == query_value:
        return (0, 0, len(name_value))
    if name_value.startswith(query_value):
        return (1, 0, len(name_value))
    position = name_value.find(query_value)
    if position >= 0:
        return (2, position, len(name_value))
    return (9, len(name_value), len(name_value))


def category_group_key(name: str) -> str:
    return " ".join(case_text(name).split())


def count_companies_for_categories(category_ids: list[int]) -> int:
    if not category_ids:
        return 0

    placeholders = ",".join("?" for _ in category_ids)
    sql = f"""
        SELECT COUNT(DISTINCT CASE
            WHEN coalesce(trim(c.url),'') <> '' THEN c.url
            ELSE 'company:' || c.id
        END) AS total
        FROM company_category_mapping m
        JOIN companies c ON c.id = m.company_id
        JOIN company_contacts ct ON ct.company_id = c.id
        WHERE m.category_id IN ({placeholders})
          AND {CONTACT_FILTER}
    """

    with connect_db() as conn:
        row = conn.execute(sql, category_ids).fetchone()
    return int(row["total"] or 0)


def search_category_groups(query: str, limit: int) -> list[dict[str, Any]]:
    query_value = clean_text(query)
    if not query_value:
        return []

    matched = [category for category in load_categories() if case_text(query_value) in case_text(category.name)]
    matched.sort(key=lambda category: category_rank(category.name, query_value))

    grouped: dict[str, dict[str, Any]] = {}
    for category in matched:
        key = category_group_key(category.name)
        if key not in grouped:
            grouped[key] = {
                "name": category.name,
                "url": category.url,
                "ids": [],
                "_rank": category_rank(category.name, query_value),
            }
        grouped[key]["ids"].append(category.id)

    groups = sorted(grouped.values(), key=lambda item: item["_rank"])[:limit]

    response: list[dict[str, Any]] = []
    for group in groups:
        ids = group["ids"]
        response.append(
            {
                "name": group["name"],
                "url": group["url"],
                "ids": ids,
                "company_count": count_companies_for_categories(ids),
            }
        )
    return response


def choose_value(current: str, candidate: str) -> str:
    current_value = clean_text(current)
    candidate_value = clean_text(candidate)
    if not current_value:
        return candidate_value
    if not candidate_value:
        return current_value
    return candidate_value if len(candidate_value) > len(current_value) else current_value


def add_company_candidate(records: dict[str, dict[str, Any]], row: sqlite3.Row, query: str) -> None:
    link = clean_text(row["url"])
    key = link or f"company:{row['id']}"
    record = records.setdefault(
        key,
        {
            "name": "",
            "address": "",
            "phone": "",
            "email": "",
            "website": "",
            "link": link,
            "categories": {},
        },
    )

    record["name"] = choose_value(record["name"], row["name"])
    record["address"] = choose_value(record["address"], row["headquarters_address"])
    record["phone"] = choose_value(record["phone"], row["phone"])
    record["email"] = choose_value(record["email"], row["email"])
    record["website"] = choose_value(record["website"], row["main_website"])
    record["link"] = choose_value(record["link"], link)

    category_name = clean_text(row["category_name"])
    if category_name:
        rank = category_rank(category_name, query)
        current_rank = record["categories"].get(category_name)
        if current_rank is None or rank < current_rank:
            record["categories"][category_name] = rank


def fetch_companies(category_ids: list[int], query: str) -> list[dict[str, Any]]:
    placeholders = ",".join("?" for _ in category_ids)
    sql = f"""
        SELECT
            c.id,
            c.name,
            c.url,
            c.headquarters_address,
            c.main_website,
            ct.phone,
            ct.email,
            cat.name AS category_name
        FROM company_category_mapping m
        JOIN companies c ON c.id = m.company_id
        JOIN company_contacts ct ON ct.company_id = c.id
        JOIN categories cat ON cat.id = m.category_id
        WHERE m.category_id IN ({placeholders})
          AND {CONTACT_FILTER}
        ORDER BY c.url, c.id
    """

    records: dict[str, dict[str, Any]] = {}
    with connect_db() as conn:
        for row in conn.execute(sql, category_ids):
            add_company_candidate(records, row, query)

    companies: list[dict[str, Any]] = []
    for record in records.values():
        categories = record.pop("categories")
        if categories:
            record["category"] = sorted(categories.items(), key=lambda item: item[1])[0][0]
        else:
            record["category"] = ""
        companies.append(record)

    companies.sort(key=lambda item: (case_text(item["name"]), case_text(item["link"])))
    return companies


def fetch_unique_contacts() -> list[dict[str, str]]:
    sql = """
        SELECT phone, email
        FROM (
            SELECT
                trim(coalesce(phone, '')) AS phone,
                trim(coalesce(email, '')) AS email
            FROM company_contacts
            WHERE coalesce(trim(phone),'') <> ''
            GROUP BY trim(coalesce(phone, '')), trim(coalesce(email, ''))
        )
        ORDER BY phone, email
    """

    with connect_db() as conn:
        rows = conn.execute(sql).fetchall()

    contacts: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        email = excel_text(row["email"])
        for phone in split_phone_cells(row["phone"]):
            key = (phone, email)
            if key in seen:
                continue
            seen.add(key)
            contacts.append({"phone": phone, "email": email})
    return contacts


def as_hyperlink(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    if text.startswith(("http://", "https://", "mailto:")):
        return text
    if "@" in text and " " not in text:
        return f"mailto:{text}"
    return f"https://{text}"


def make_excel(companies: list[dict[str, Any]], query: str) -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "BaoCao"
    worksheet.freeze_panes = "A2"
    worksheet.sheet_view.showGridLines = False

    header_fill = PatternFill("solid", fgColor="0F766E")
    odd_fill = PatternFill("solid", fgColor="FFFFFF")
    even_fill = PatternFill("solid", fgColor="F8FAFC")
    border_color = "D9E2EC"
    border = Border(
        left=Side(style="thin", color=border_color),
        right=Side(style="thin", color=border_color),
        top=Side(style="thin", color=border_color),
        bottom=Side(style="thin", color=border_color),
    )
    header_font = Font(color="FFFFFF", bold=True)
    body_font = Font(color="111827")
    link_font = Font(color="2563EB", underline="single")

    worksheet.append(EXPORT_HEADERS)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    worksheet.row_dimensions[1].height = 26

    max_lengths = {index: len(header) for index, header in enumerate(EXPORT_HEADERS, start=1)}
    for row_index, company in enumerate(companies, start=2):
        values = [
            row_index - 1,
            excel_text(company["name"]),
            excel_text(company["address"]),
            excel_text(company["phone"]),
            excel_text(company["email"]),
            excel_text(company["website"]),
            excel_text(company["category"]),
            excel_text(company["link"]),
        ]
        worksheet.append(values)
        fill = even_fill if row_index % 2 == 0 else odd_fill
        long_text_size = max(len(clean_text(values[2])), len(clean_text(values[6])))
        worksheet.row_dimensions[row_index].height = 36 if long_text_size > 90 else 24

        for column_index, cell in enumerate(worksheet[row_index], start=1):
            cell.fill = fill
            cell.border = border
            cell.font = body_font
            cell.alignment = Alignment(
                horizontal="center" if column_index == 1 else "left",
                vertical="top",
                wrap_text=column_index in {2, 3, 7, 8},
            )
            max_lengths[column_index] = max(max_lengths[column_index], len(clean_text(cell.value)))

        worksheet.cell(row=row_index, column=4).number_format = "@"

        website_cell = worksheet.cell(row=row_index, column=6)
        if clean_text(website_cell.value):
            website_cell.hyperlink = as_hyperlink(clean_text(website_cell.value))
            website_cell.font = link_font

        link_cell = worksheet.cell(row=row_index, column=8)
        if clean_text(link_cell.value):
            link_cell.hyperlink = as_hyperlink(clean_text(link_cell.value))
            link_cell.font = link_font

    worksheet.auto_filter.ref = f"A1:H{max(worksheet.max_row, 1)}"

    width_limits = {
        1: (7, 7),
        2: (28, 48),
        3: (35, 62),
        4: (18, 30),
        5: (24, 42),
        6: (22, 36),
        7: (28, 48),
        8: (38, 68),
    }
    for column_index, (minimum, maximum) in width_limits.items():
        width = min(max(max_lengths.get(column_index, minimum) + 2, minimum), maximum)
        worksheet.column_dimensions[get_column_letter(column_index)].width = width

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"trangvang_{slugify(query)}_{timestamp}.xlsx"
    output_path = EXPORT_DIR / filename
    workbook.save(output_path)
    return output_path


def make_contacts_excel(contacts: list[dict[str, str]]) -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet(title="PhoneEmail")
    worksheet.title = "PhoneEmail"
    worksheet.freeze_panes = "A2"
    worksheet.sheet_view.showGridLines = False

    header_fill = PatternFill("solid", fgColor="0F766E")
    odd_fill = PatternFill("solid", fgColor="FFFFFF")
    even_fill = PatternFill("solid", fgColor="F8FAFC")
    border = Border(
        left=Side(style="thin", color="D9E2EC"),
        right=Side(style="thin", color="D9E2EC"),
        top=Side(style="thin", color="D9E2EC"),
        bottom=Side(style="thin", color="D9E2EC"),
    )
    header_font = Font(color="FFFFFF", bold=True)
    body_font = Font(color="111827")

    header_cells = []
    for header in CONTACT_HEADERS:
        cell = WriteOnlyCell(worksheet, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        header_cells.append(cell)
    worksheet.append(header_cells)

    max_lengths = {1: len(CONTACT_HEADERS[0]), 2: len(CONTACT_HEADERS[1])}
    for row_index, contact in enumerate(contacts, start=2):
        values = [contact["phone"], contact["email"]]
        fill = even_fill if row_index % 2 == 0 else odd_fill
        row_cells = []

        for column_index, value in enumerate(values, start=1):
            cell = WriteOnlyCell(worksheet, value=value)
            cell.fill = fill
            cell.border = border
            cell.font = body_font
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            cell.number_format = "@"
            max_lengths[column_index] = max(max_lengths[column_index], len(clean_text(value)))
            row_cells.append(cell)
        worksheet.append(row_cells)

    worksheet.auto_filter.ref = f"A1:B{len(contacts) + 1}"
    worksheet.column_dimensions["A"].width = min(max(max_lengths[1] + 2, 20), 42)
    worksheet.column_dimensions["B"].width = min(max(max_lengths[2] + 2, 26), 52)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = EXPORT_DIR / f"imm_bda_phone_email_{timestamp}.xlsx"
    workbook.save(output_path)
    return output_path


def source_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": clean_text(row["name"]),
        "domain": clean_text(row["domain"]),
        "start_url": clean_text(row["start_url"]),
        "adapter_key": clean_text(row["adapter_key"]),
        "enabled": bool(row["enabled"]),
        "crawl_delay_seconds": float(row["crawl_delay_seconds"] or 0),
        "config": decode_config(row["config_json"]),
        "notes": clean_text(row["notes"]),
        "created_at": clean_text(row["created_at"]),
        "updated_at": clean_text(row["updated_at"]),
        "category_count": int(row["category_count"] or 0) if "category_count" in row.keys() else 0,
        "company_count": int(row["company_count"] or 0) if "company_count" in row.keys() else 0,
        "job_count": int(row["job_count"] or 0) if "job_count" in row.keys() else 0,
        "last_job_status": clean_text(row["last_job_status"]) if "last_job_status" in row.keys() else "",
        "last_job_phase": clean_text(row["last_job_phase"]) if "last_job_phase" in row.keys() else "",
        "last_job_at": clean_text(row["last_job_at"]) if "last_job_at" in row.keys() else "",
    }


def job_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "source_id": int(row["source_id"]),
        "source_name": clean_text(row["source_name"]) if "source_name" in row.keys() else "",
        "mode": clean_text(row["mode"]),
        "status": clean_text(row["status"]),
        "phase": clean_text(row["phase"]),
        "total_categories": int(row["total_categories"] or 0),
        "total_companies": int(row["total_companies"] or 0),
        "processed_companies": int(row["processed_companies"] or 0),
        "new_count": int(row["new_count"] or 0),
        "updated_count": int(row["updated_count"] or 0),
        "unchanged_count": int(row["unchanged_count"] or 0),
        "missing_count": int(row["missing_count"] or 0),
        "error_count": int(row["error_count"] or 0),
        "error_message": clean_text(row["error_message"]),
        "created_at": clean_text(row["created_at"]),
        "started_at": clean_text(row["started_at"]),
        "finished_at": clean_text(row["finished_at"]),
        "updated_at": clean_text(row["updated_at"]),
    }


def get_source_row(conn: sqlite3.Connection, source_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn dữ liệu")
    return row


def get_source_response(source_id: int) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT
                s.*,
                (SELECT COUNT(*) FROM source_categories sc WHERE sc.source_id = s.id) AS category_count,
                (SELECT COUNT(*) FROM company_sources cs WHERE cs.source_id = s.id) AS company_count,
                (SELECT COUNT(*) FROM crawl_jobs j WHERE j.source_id = s.id) AS job_count,
                (SELECT j.status FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_status,
                (SELECT j.phase FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_phase,
                (SELECT j.updated_at FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_at
            FROM sources s
            WHERE s.id = ?
            """,
            (source_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn dữ liệu")
    return source_to_dict(row)


def add_job_log(
    conn: sqlite3.Connection,
    job_id: int,
    message: str,
    phase: str = "",
    level: str = "info",
) -> None:
    conn.execute(
        """
        INSERT INTO crawl_job_logs (job_id, level, phase, message, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (job_id, level, phase, message, now_text()),
    )


def update_job(conn: sqlite3.Connection, job_id: int, **fields: Any) -> None:
    allowed_fields = {
        "status",
        "phase",
        "total_categories",
        "total_companies",
        "processed_companies",
        "new_count",
        "updated_count",
        "unchanged_count",
        "missing_count",
        "error_count",
        "error_message",
        "started_at",
        "finished_at",
    }
    updates = {key: value for key, value in fields.items() if key in allowed_fields}
    if not updates:
        return
    updates["updated_at"] = now_text()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    values = list(updates.values())
    values.append(job_id)
    conn.execute(f"UPDATE crawl_jobs SET {assignments} WHERE id = ?", values)


class CrawlCancelled(RuntimeError):
    pass


def is_cancel_requested_status(value: Any) -> bool:
    return clean_text(value).casefold() in CANCEL_REQUESTED_STATUSES


def is_final_job_status(value: Any) -> bool:
    return clean_text(value).casefold() in FINAL_JOB_STATUSES


def job_cancel_requested(conn: sqlite3.Connection, job_id: int) -> bool:
    row = conn.execute("SELECT status FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()
    return row is not None and is_cancel_requested_status(row["status"])


def raise_if_job_cancelled(
    conn: sqlite3.Connection,
    job_id: int,
    phase: str = "cancelled",
) -> None:
    if not job_cancel_requested(conn, job_id):
        return
    update_job(conn, job_id, status="cancelled", phase=phase, finished_at=now_text())
    add_job_log(conn, job_id, "Đã dừng job theo yêu cầu.", phase, "warn")
    conn.commit()
    raise CrawlCancelled()


def create_crawl_job(source_id: int, mode: str) -> int:
    timestamp = now_text()
    with connect_db(read_only=False) as conn:
        get_source_row(conn, source_id)
        cursor = conn.execute(
            """
            INSERT INTO crawl_jobs (source_id, mode, status, phase, created_at, updated_at)
            VALUES (?, ?, 'queued', 'queued', ?, ?)
            """,
            (source_id, clean_text(mode) or "full", timestamp, timestamp),
        )
        job_id = int(cursor.lastrowid)
        add_job_log(conn, job_id, "Đã tạo job thu thập dữ liệu.", "queued")
        conn.commit()
    return job_id


def get_job_response(job_id: int) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT j.*, s.name AS source_name
            FROM crawl_jobs j
            JOIN sources s ON s.id = j.source_id
            WHERE j.id = ?
            """,
            (job_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")
    return job_to_dict(row)


def source_live_options(source: sqlite3.Row, options: dict[str, Any] | None = None) -> dict[str, Any]:
    config = decode_config(source["config_json"])
    options = options or {}
    delay = options.get("delay_seconds", config.get("delay_seconds", source["crawl_delay_seconds"]))
    try:
        delay_seconds = float(delay)
    except (TypeError, ValueError):
        delay_seconds = float(source["crawl_delay_seconds"] or 1.0)
    return {
        "workers": resolve_worker_count(options.get("workers", config.get("workers", 0))),
        "delay_seconds": max(delay_seconds, 0),
        "max_categories": parse_positive_int(options.get("max_categories", config.get("max_categories"))),
        "max_companies": parse_positive_int(options.get("max_companies", config.get("max_companies"))),
        "start_url": clean_text(options.get("start_url")) or clean_text(config.get("start_url")) or clean_text(source["start_url"]),
    }


def estimate_existing_sync(conn: sqlite3.Connection, source: sqlite3.Row) -> dict[str, Any]:
    category_total = int(
        conn.execute(
            """
            SELECT COUNT(DISTINCT COALESCE(NULLIF(TRIM(url), ''), 'category:' || id)) AS total
            FROM categories
            """
        ).fetchone()["total"]
        or 0
    )
    listing_total = int(
        conn.execute(
            """
            SELECT COUNT(DISTINCT TRIM(url)) AS total
            FROM listings
            WHERE COALESCE(TRIM(url), '') != ''
            """
        ).fetchone()["total"]
        or 0
    )
    company_total = int(
        conn.execute(
            """
            SELECT COUNT(DISTINCT TRIM(url)) AS total
            FROM companies
            WHERE COALESCE(TRIM(url), '') != ''
            """
        ).fetchone()["total"]
        or 0
    )
    seconds = estimate_crawl_seconds(company_total, 0, category_total, 1, 0, live=False)
    return {
        "source_id": int(source["id"]),
        "source_name": clean_text(source["name"]),
        "adapter_key": clean_text(source["adapter_key"]),
        "mode": "full",
        "live": False,
        "category_total": category_total,
        "category_sampled": category_total,
        "listing_page_total": 0,
        "listing_url_total": listing_total,
        "company_total": company_total,
        "workers": 1,
        "delay_seconds": 0,
        "estimated_seconds": seconds,
        "estimated_duration": duration_text(seconds),
        "confidence": "cao",
        "notes": ["Đồng bộ từ SQLite hiện có, không gọi website live."],
    }


def estimate_category_page(
    category: LiveCategory,
    limiter: RequestRateLimiter,
    adapter_key: str,
) -> tuple[int, int, str]:
    try:
        html_text = fetch_live_html(category.url, limiter)
    except Exception as exc:
        return 0, 0, f"{category.url}: {exc}"
    if adapter_key == "trangvang":
        first_page_count = len({listing.url for listing in extract_live_listings(category, html_text, None)})
    else:
        first_page_count = len({
            listing.url
            for listing in smart_extract_detail_links(category.url, html_text, None, category.name, category.url)
        })
    company_total, page_total = estimate_total_from_listing_page(category.url, html_text, first_page_count)
    return company_total, page_total, ""


def estimate_trangvang_live(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    live_options = source_live_options(source, options)
    categories = live_category_seeds(conn, source, live_options)
    workers = resolve_worker_count(live_options["workers"])
    delay_seconds = float(live_options["delay_seconds"])
    max_companies = live_options["max_companies"]
    category_ids = [category.id for category in categories if category.id is not None]
    notes: list[str] = []
    company_total = 0
    confidence = "trung bình"

    if category_ids:
        distinct_urls: set[str] = set()
        for start in range(0, len(category_ids), 800):
            chunk = category_ids[start:start + 800]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT DISTINCT TRIM(url) AS url
                FROM listings
                WHERE category_id IN ({placeholders})
                  AND COALESCE(TRIM(url), '') != ''
                """,
                chunk,
            ).fetchall()
            distinct_urls.update(clean_text(row["url"]) for row in rows)
        company_total = len(distinct_urls)
        confidence = "cao"
        notes.append("Ước lượng từ dữ liệu listing Trang Vàng đã có trong SQLite.")

    unknown_categories = [category for category in categories if category.id is None]
    if not company_total and categories:
        unknown_categories = categories

    sampled = 0
    sampled_company_total = 0
    sampled_page_total = 0
    if unknown_categories:
        limiter = RequestRateLimiter(0)
        for category in unknown_categories[:ESTIMATE_SAMPLE_CATEGORIES]:
            total, pages, error = estimate_category_page(category, limiter, "trangvang")
            if error:
                notes.append(error)
                continue
            sampled += 1
            sampled_company_total += total
            sampled_page_total += pages
        if sampled:
            average = sampled_company_total / sampled
            company_total = int(average * len(categories))
            confidence = "trung bình" if sampled < len(categories) else "cao"
            notes.append(f"Đã sample {sampled}/{len(categories)} ngành live để ước lượng.")

    if max_companies:
        company_total = min(company_total or max_companies, max_companies)
    listing_page_total = max(len(categories), int((company_total + 37) / 38)) if company_total else len(categories)
    if sampled_page_total and sampled:
        listing_page_total = max(listing_page_total, int((sampled_page_total / sampled) * len(categories)))
    seconds = estimate_crawl_seconds(company_total, listing_page_total, len(categories), workers, delay_seconds, live=True)
    return {
        "source_id": int(source["id"]),
        "source_name": clean_text(source["name"]),
        "adapter_key": "trangvang",
        "mode": "live",
        "live": True,
        "category_total": len(categories),
        "category_sampled": sampled or len(categories),
        "listing_page_total": listing_page_total,
        "listing_url_total": company_total,
        "company_total": company_total,
        "workers": workers,
        "delay_seconds": delay_seconds,
        "estimated_seconds": seconds,
        "estimated_duration": duration_text(seconds),
        "confidence": confidence,
        "notes": notes[:5],
    }


def estimate_smart_live(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    live_options = smart_source_live_options(source, options)
    start_url = live_options["start_url"]
    if not start_url:
        raise HTTPException(status_code=400, detail="Nguồn smart cần có URL bắt đầu để ước lượng")
    workers = resolve_worker_count(live_options["workers"])
    delay_seconds = float(live_options["delay_seconds"])
    limiter = RequestRateLimiter(delay_seconds)
    categories = smart_discover_listing_urls(start_url, limiter, live_options["max_categories"])
    sample_size = min(len(categories), ESTIMATE_SAMPLE_CATEGORIES)
    sampled_company_total = 0
    sampled_page_total = 0
    notes: list[str] = []
    sampled = 0
    for category in categories[:sample_size]:
        total, pages, error = estimate_category_page(category, limiter, "smart")
        if error:
            notes.append(error)
            continue
        sampled += 1
        sampled_company_total += total
        sampled_page_total += pages

    if sampled:
        company_total = int((sampled_company_total / sampled) * len(categories))
        listing_page_total = max(len(categories), int((sampled_page_total / sampled) * len(categories)))
    else:
        company_total = live_options["max_companies"] or 0
        listing_page_total = len(categories)

    if live_options["max_companies"]:
        company_total = min(company_total or live_options["max_companies"], live_options["max_companies"])
    confidence = "cao" if sampled == len(categories) else "trung bình"
    if sampled:
        notes.insert(0, f"Đã sample {sampled}/{len(categories)} ngành/trang danh sách live.")
    seconds = estimate_crawl_seconds(company_total, listing_page_total, len(categories), workers, delay_seconds, live=True)
    return {
        "source_id": int(source["id"]),
        "source_name": clean_text(source["name"]),
        "adapter_key": "smart",
        "mode": "live",
        "live": True,
        "category_total": len(categories),
        "category_sampled": sampled,
        "listing_page_total": listing_page_total,
        "listing_url_total": company_total,
        "company_total": company_total,
        "workers": workers,
        "delay_seconds": delay_seconds,
        "estimated_seconds": seconds,
        "estimated_duration": duration_text(seconds),
        "confidence": confidence,
        "notes": notes[:5],
    }


def estimate_source_crawl(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    mode: str,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    adapter_key = clean_text(source["adapter_key"]).casefold()
    mode = clean_text(mode).casefold() or "full"
    if adapter_key == "smart":
        return estimate_smart_live(conn, source, options)
    if mode == "live":
        return estimate_trangvang_live(conn, source, options)
    return estimate_existing_sync(conn, source)


def live_category_seeds(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    options: dict[str, Any],
) -> list[LiveCategory]:
    start_url = clean_text(options.get("start_url"))
    max_categories = parse_positive_int(options.get("max_categories"))
    if start_url and is_trangvang_category_url(start_url):
        row = conn.execute("SELECT id, name, url FROM categories WHERE url = ?", (start_url,)).fetchone()
        if row is not None:
            return [LiveCategory(id=int(row["id"]), name=clean_text(row["name"]), url=clean_text(row["url"]))]
        return [LiveCategory(id=None, name="", url=normalize_url(start_url))]

    rows = conn.execute(
        """
        SELECT id, name, url
        FROM categories
        WHERE COALESCE(url, '') != ''
        ORDER BY id
        LIMIT ?
        """,
        (max_categories or 1000000,),
    ).fetchall()
    return [
        LiveCategory(id=int(row["id"]), name=clean_text(row["name"]), url=clean_text(row["url"]))
        for row in rows
    ]


def parse_live_company(listing: LiveListing, html_text: str) -> LiveCompany:
    business = pick_business_jsonld(html_text)
    address_data = business.get("address") if isinstance(business.get("address"), dict) else {}
    address = ", ".join(
        value_list(
            address_data.get("streetAddress") if isinstance(address_data, dict) else "",
            address_data.get("addressRegion") if isinstance(address_data, dict) else "",
            address_data.get("addressCountry") if isinstance(address_data, dict) else "",
        )
    )
    contact_point = business.get("contactPoint") if isinstance(business.get("contactPoint"), dict) else {}
    phone_values = value_list(
        business.get("telephone"),
        contact_point.get("telephone") if isinstance(contact_point, dict) else "",
        TEL_LINK.findall(html_text),
    )
    email_values = value_list(business.get("email"), MAILTO_LINK.findall(html_text))
    same_as = business.get("sameAs")
    website_values = value_list(same_as if isinstance(same_as, list) else same_as)
    categories = value_list(business.get("knowsAbout"), listing.category.name)
    employee_size = business.get("numberOfEmployees")
    if isinstance(employee_size, dict):
        employee_size = employee_size.get("value")

    name = preview_cell_text(business.get("name") or listing.name, first_fragment=True)
    if not name:
        name = extract_title(html_text).split("|", 1)[0].strip()

    return LiveCompany(
        listing=listing,
        name=name,
        address=address,
        phone=", ".join(phone_values),
        fax="",
        email=", ".join(email_values),
        website=website_values[0] if website_values else "",
        tax_code=preview_cell_text(business.get("taxID")),
        founded_year=parse_founded_year(business.get("foundingDate")),
        employee_size=preview_cell_text(employee_size),
        business_type=preview_cell_text(business.get("additionalType")),
        legal_representative="",
        status="",
        categories=categories,
        raw_payload=business,
    )


def company_detail_hash(company: LiveCompany) -> str:
    return sha256_text(
        company.name
        + chr(31)
        + company.tax_code
        + chr(31)
        + company.address
        + chr(31)
        + company.website
        + chr(31)
        + company.business_type
        + chr(31)
        + company.legal_representative
        + chr(31)
        + company.status
        + chr(31)
        + company.phone
        + chr(31)
        + company.fax
        + chr(31)
        + company.email
    )


def ensure_live_category(conn: sqlite3.Connection, category: LiveCategory, timestamp: str) -> int:
    if category.id is not None:
        conn.execute(
            "UPDATE categories SET name = COALESCE(NULLIF(?, ''), name), scraped_at = ? WHERE id = ?",
            (category.name, timestamp, category.id),
        )
        return category.id

    name = category.name or extract_title(fetch_live_html(category.url))
    conn.execute(
        """
        INSERT OR IGNORE INTO categories (name, url, scraped_at)
        VALUES (?, ?, ?)
        """,
        (name, category.url, timestamp),
    )
    conn.execute(
        """
        UPDATE categories
        SET name = COALESCE(NULLIF(?, ''), name), scraped_at = ?
        WHERE url = ?
        """,
        (name, timestamp, category.url),
    )
    row = conn.execute("SELECT id FROM categories WHERE url = ?", (category.url,)).fetchone()
    if row is None:
        raise RuntimeError(f"Không lưu được ngành live: {category.url}")
    return int(row["id"])


def upsert_live_company(
    conn: sqlite3.Connection,
    source_id: int,
    company: LiveCompany,
    timestamp: str,
) -> str:
    category_id = ensure_live_category(conn, company.listing.category, timestamp)
    conn.execute(
        """
        INSERT OR IGNORE INTO listings (category_id, page, position, name, url, source, scraped_at)
        VALUES (?, 1, ?, ?, ?, 'trangvang_live', ?)
        """,
        (category_id, company.listing.position, company.listing.name, company.listing.url, timestamp),
    )
    conn.execute(
        """
        UPDATE listings
        SET position = ?, name = ?, source = 'trangvang_live', scraped_at = ?
        WHERE category_id = ? AND url = ?
        """,
        (company.listing.position, company.listing.name, timestamp, category_id, company.listing.url),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO companies (
            category_id,
            name,
            url,
            source,
            scraped_at,
            tax_code,
            headquarters_address,
            founded_year,
            employee_size,
            business_type,
            legal_representative,
            main_website,
            trang_thai_hoat_dong
        )
        VALUES (?, ?, ?, 'trangvang_live', ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            category_id,
            company.name,
            company.listing.url,
            timestamp,
            company.tax_code,
            company.address,
            company.founded_year,
            company.employee_size,
            company.business_type,
            company.legal_representative,
            company.website,
            company.status,
        ),
    )
    conn.execute(
        """
        UPDATE companies
        SET
            name = ?,
            source = 'trangvang_live',
            scraped_at = ?,
            tax_code = ?,
            headquarters_address = ?,
            founded_year = ?,
            employee_size = ?,
            business_type = ?,
            legal_representative = ?,
            main_website = ?,
            trang_thai_hoat_dong = ?
        WHERE category_id = ? AND url = ?
        """,
        (
            company.name,
            timestamp,
            company.tax_code,
            company.address,
            company.founded_year,
            company.employee_size,
            company.business_type,
            company.legal_representative,
            company.website,
            company.status,
            category_id,
            company.listing.url,
        ),
    )
    company_row = conn.execute(
        "SELECT id FROM companies WHERE category_id = ? AND url = ?",
        (category_id, company.listing.url),
    ).fetchone()
    if company_row is None:
        raise RuntimeError(f"Không lưu được công ty live: {company.listing.url}")
    company_id = int(company_row["id"])
    conn.execute(
        """
        INSERT OR REPLACE INTO company_contacts (company_id, phone, fax, email)
        VALUES (?, ?, ?, ?)
        """,
        (company_id, company.phone, company.fax, company.email),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO company_category_mapping (company_id, category_id, source_url, found_at)
        VALUES (?, ?, ?, ?)
        """,
        (company_id, category_id, company.listing.url, timestamp),
    )

    detail_hash = company_detail_hash(company)
    raw_payload_json = json.dumps(company.raw_payload, ensure_ascii=False, sort_keys=True)
    source_row = conn.execute(
        """
        SELECT id, last_hash, raw_name
        FROM company_sources
        WHERE source_id = ? AND source_company_key = ?
        """,
        (source_id, company.listing.url),
    ).fetchone()
    if source_row is None:
        conn.execute(
            """
            INSERT INTO company_sources (
                company_id,
                source_id,
                source_url,
                source_company_key,
                first_seen_at,
                last_seen_at,
                last_crawled_at,
                last_hash,
                status,
                raw_name,
                raw_payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                company_id,
                source_id,
                company.listing.url,
                company.listing.url,
                timestamp,
                timestamp,
                timestamp,
                detail_hash,
                company.name,
                raw_payload_json,
            ),
        )
        return "new"

    old_hash = clean_text(source_row["last_hash"])
    preview_status = "unchanged" if old_hash == detail_hash else "updated"
    if preview_status == "updated" and clean_text(source_row["raw_name"]) != company.name:
        conn.execute(
            """
            INSERT INTO company_change_logs (
                company_id, source_id, field_name, old_value, new_value, changed_at
            )
            VALUES (?, ?, 'name', ?, ?, ?)
            """,
            (company_id, source_id, clean_text(source_row["raw_name"]), company.name, timestamp),
        )
    conn.execute(
        """
        UPDATE company_sources
        SET
            company_id = ?,
            source_url = ?,
            last_seen_at = ?,
            last_crawled_at = ?,
            last_hash = ?,
            status = 'active',
            last_error = '',
            raw_name = ?,
            raw_payload_json = ?
        WHERE id = ?
        """,
        (
            company_id,
            company.listing.url,
            timestamp,
            timestamp,
            detail_hash,
            company.name,
            raw_payload_json,
            int(source_row["id"]),
        ),
    )
    return preview_status


def live_company_to_preview_row(company: LiveCompany, source_status: str, index: int) -> dict[str, Any]:
    return {
        "stt": index,
        "company_id": 0,
        "status": source_status,
        "name": preview_cell_text(company.name, first_fragment=True),
        "address": preview_cell_text(company.address),
        "phone": preview_cell_text(company.phone),
        "email": preview_cell_text(company.email),
        "website": preview_cell_text(company.website),
        "categories": preview_cell_text(", ".join(company.categories)),
        "link": clean_text(company.listing.url),
        "source_company_key": clean_text(company.listing.url),
        "last_seen_at": now_text(),
    }


def live_source_status(conn: sqlite3.Connection, source_id: int, company: LiveCompany) -> str:
    row = conn.execute(
        """
        SELECT last_hash
        FROM company_sources
        WHERE source_id = ? AND source_company_key = ?
        """,
        (source_id, company.listing.url),
    ).fetchone()
    if row is None:
        return "new"
    return "unchanged" if clean_text(row["last_hash"]) == company_detail_hash(company) else "updated"


def collect_live_listings(
    categories: list[LiveCategory],
    limiter: RequestRateLimiter,
    max_companies: int | None,
    check_cancel: Callable[[], None] | None = None,
) -> list[LiveListing]:
    check_cancel = check_cancel or (lambda: None)
    listings: list[LiveListing] = []
    seen: set[str] = set()
    for category in categories:
        check_cancel()
        page_url = category.url
        visited_pages: set[str] = set()
        pages_scanned = 0
        category_name = category.name
        while page_url and pages_scanned < MAX_CATEGORY_PAGE_SCAN:
            check_cancel()
            normalized_page = normalize_page_url(page_url)
            if normalized_page in visited_pages:
                break
            visited_pages.add(normalized_page)
            pages_scanned += 1

            remaining = max_companies - len(listings) if max_companies else None
            if remaining is not None and remaining <= 0:
                break
            html_text = fetch_live_html(page_url, limiter)
            check_cancel()
            category_name = category_name or extract_title(html_text)
            active_category = LiveCategory(id=category.id, name=category_name, url=category.url)

            for listing in extract_live_listings(active_category, html_text, remaining):
                if listing.url in seen:
                    continue
                seen.add(listing.url)
                listings.append(
                    LiveListing(
                        category=listing.category,
                        position=len(listings) + 1,
                        name=listing.name,
                        url=listing.url,
                    )
                )
                if max_companies and len(listings) >= max_companies:
                    break

            if max_companies and len(listings) >= max_companies:
                break
            next_page_url = find_next_listing_page_url(page_url, html_text, visited_pages)
            if not next_page_url:
                break
            page_url = next_page_url
        if max_companies and len(listings) >= max_companies:
            break
    return listings


def fetch_live_company(listing: LiveListing, limiter: RequestRateLimiter) -> LiveCompany:
    html_text = fetch_live_html(listing.url, limiter)
    return parse_live_company(listing, html_text)


def preview_trangvang_live_source(
    conn: sqlite3.Connection,
    source: sqlite3.Row,
    limit: int,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    live_options = source_live_options(source, options)
    live_options["max_categories"] = live_options["max_categories"] or 5
    live_options["max_companies"] = limit
    limiter = RequestRateLimiter(float(live_options["delay_seconds"]))
    categories = live_category_seeds(conn, source, live_options)
    listings = collect_live_listings(categories, limiter, limit)
    workers = min(resolve_worker_count(live_options["workers"]), max(len(listings), 1))
    rows: list[dict[str, Any]] = []
    sample_counts = {"new": 0, "updated": 0, "unchanged": 0}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(fetch_live_company, listing, limiter) for listing in listings]
        for future in as_completed(futures):
            company = future.result()
            status = live_source_status(conn, int(source["id"]), company)
            sample_counts[status] = sample_counts.get(status, 0) + 1
            rows.append(live_company_to_preview_row(company, status, len(rows) + 1))
    rows.sort(key=lambda row: row["stt"])
    return {
        "source_id": int(source["id"]),
        "limit": limit,
        "live": True,
        "workers": workers,
        "category_total": len(categories),
        "listing_url_total": len(listings),
        "company_total": len(rows),
        "new_count": sample_counts["new"],
        "tracked_count": sample_counts["updated"] + sample_counts["unchanged"],
        "missing_count": 0,
        "sample_new_count": sample_counts["new"],
        "sample_updated_count": sample_counts["updated"],
        "sample_unchanged_count": sample_counts["unchanged"],
        "rows": rows,
    }


def run_trangvang_live_crawl(
    conn: sqlite3.Connection,
    job_id: int,
    source_id: int,
    options: dict[str, Any] | None = None,
) -> None:
    source = get_source_row(conn, source_id)
    live_options = source_live_options(source, options)

    workers = resolve_worker_count(live_options["workers"])
    limiter = RequestRateLimiter(float(live_options["delay_seconds"]))
    timestamp = now_text()

    raise_if_job_cancelled(conn, job_id, "live_categories")
    update_job(conn, job_id, phase="live_categories")
    categories = live_category_seeds(conn, source, live_options)
    raise_if_job_cancelled(conn, job_id, "live_categories")
    update_job(conn, job_id, total_categories=len(categories))
    add_job_log(
        conn,
        job_id,
        (
            f"Crawl live: {len(categories):,} ngành, tối đa "
            f"{live_options['max_companies'] or 'tất cả'} công ty, {workers} luồng, "
            f"delay {float(live_options['delay_seconds']):g}s."
        ),
        "live_categories",
    )
    conn.commit()

    raise_if_job_cancelled(conn, job_id, "live_listings")
    update_job(conn, job_id, phase="live_listings")
    conn.commit()
    listings = collect_live_listings(
        categories,
        limiter,
        live_options["max_companies"],
        lambda: raise_if_job_cancelled(conn, job_id, "live_listings"),
    )
    raise_if_job_cancelled(conn, job_id, "live_listings")
    update_job(conn, job_id, total_companies=len(listings))
    add_job_log(conn, job_id, f"Đã lấy live {len(listings):,} URL công ty từ trang ngành.", "live_listings")
    conn.commit()
    if not listings:
        add_job_log(conn, job_id, "Không tìm thấy URL công ty live nào.", "live_listings", "error")
        update_job(conn, job_id, error_count=1)
        conn.commit()
        return

    raise_if_job_cancelled(conn, job_id, "live_details")
    update_job(conn, job_id, phase="live_details")
    conn.commit()
    counters = {"new": 0, "updated": 0, "unchanged": 0, "errors": 0, "processed": 0}
    max_workers = min(workers, len(listings))
    batch_size = max(max_workers * DETAIL_BATCH_FACTOR, 1)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for start in range(0, len(listings), batch_size):
            raise_if_job_cancelled(conn, job_id, "live_details")
            batch = listings[start:start + batch_size]
            future_map = {executor.submit(fetch_live_company, listing, limiter): listing for listing in batch}
            for future in as_completed(future_map):
                raise_if_job_cancelled(conn, job_id, "live_details")
                listing = future_map[future]
                try:
                    company = future.result()
                    status = upsert_live_company(conn, source_id, company, timestamp)
                    counters[status] = counters.get(status, 0) + 1
                except Exception as exc:
                    counters["errors"] += 1
                    add_job_log(conn, job_id, f"{listing.url}: {exc}", "live_details", "error")
                counters["processed"] += 1
                update_job(
                    conn,
                    job_id,
                    phase="live_details",
                    processed_companies=counters["processed"],
                    new_count=counters["new"],
                    updated_count=counters["updated"],
                    unchanged_count=counters["unchanged"],
                    error_count=counters["errors"],
                )
                if counters["processed"] % 5 == 0 or counters["processed"] == len(listings):
                    add_job_log(
                        conn,
                        job_id,
                        (
                            f"Live detail {counters['processed']:,}/{len(listings):,}: "
                            f"mới {counters['new']:,}, cập nhật {counters['updated']:,}, "
                            f"không đổi {counters['unchanged']:,}, lỗi {counters['errors']:,}."
                        ),
                        "live_details",
                    )
                conn.commit()
    raise_if_job_cancelled(conn, job_id, "live_details")
    sync_source_categories(conn, source_id)
    conn.commit()


def preview_trangvang_existing_source(
    conn: sqlite3.Connection,
    source_id: int,
    limit: int,
) -> dict[str, Any]:
    category_row = conn.execute(
        """
        SELECT COUNT(DISTINCT COALESCE(NULLIF(TRIM(url), ''), 'category:' || id)) AS total
        FROM categories
        """
    ).fetchone()
    listing_row = conn.execute(
        """
        SELECT COUNT(DISTINCT url) AS total
        FROM listings
        WHERE COALESCE(url, '') != ''
        """
    ).fetchone()

    company_row = conn.execute(
        """
        SELECT COUNT(DISTINCT url) AS total
        FROM companies
        WHERE COALESCE(url, '') != ''
        """
    ).fetchone()
    new_row = conn.execute(
        """
        WITH canonical AS (
            SELECT url AS source_company_key
            FROM companies
            WHERE COALESCE(url, '') != ''
            GROUP BY url
        )
        SELECT COUNT(*) AS total
        FROM canonical
        LEFT JOIN company_sources cs
          ON cs.source_id = ?
         AND cs.source_company_key = canonical.source_company_key
        WHERE cs.id IS NULL
        """,
        (source_id,),
    ).fetchone()
    missing_row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM company_sources cs
        LEFT JOIN companies c ON c.url = cs.source_company_key
        WHERE cs.source_id = ?
          AND cs.status != 'missing'
          AND c.id IS NULL
        """,
        (source_id,),
    ).fetchone()

    company_total = int(company_row["total"] or 0)
    new_count = int(new_row["total"] or 0)
    rows: list[sqlite3.Row] = []
    if new_count > 0:
        rows = list(
            conn.execute(
                """
                WITH canonical AS (
                    SELECT
                        url AS source_company_key,
                        MIN(id) AS company_id,
                        MAX(COALESCE(scraped_at, '')) AS last_seen_at
                    FROM companies
                    WHERE COALESCE(url, '') != ''
                    GROUP BY url
                )
                SELECT
                    canonical.company_id,
                    canonical.source_company_key AS source_url,
                    canonical.source_company_key AS source_company_key,
                    COALESCE(NULLIF(canonical.last_seen_at, ''), ?) AS last_seen_at,
                    COALESCE(c.name, '') AS name,
                    COALESCE(c.headquarters_address, '') AS address,
                    COALESCE(c.main_website, '') AS website,
                    COALESCE(ct.phone, '') AS phone,
                    COALESCE(ct.email, '') AS email,
                    (
                        SELECT GROUP_CONCAT(cat.name, ', ')
                        FROM company_category_mapping m
                        JOIN categories cat ON cat.id = m.category_id
                        WHERE m.company_id = canonical.company_id
                    ) AS categories,
                    'new' AS preview_status
                FROM canonical
                JOIN companies c ON c.id = canonical.company_id
                LEFT JOIN company_contacts ct ON ct.company_id = c.id
                LEFT JOIN company_sources cs
                  ON cs.source_id = ?
                 AND cs.source_company_key = canonical.source_company_key
                WHERE cs.id IS NULL
                ORDER BY canonical.source_company_key
                LIMIT ?
                """,
                (now_text(), source_id, limit),
            ).fetchall()
        )

    remaining = limit - len(rows)
    if remaining > 0:
        rows.extend(
            conn.execute(
                """
                SELECT
                    c.id AS company_id,
                    COALESCE(NULLIF(cs.source_url, ''), cs.source_company_key) AS source_url,
                    cs.source_company_key,
                    COALESCE(NULLIF(c.scraped_at, ''), NULLIF(cs.last_seen_at, ''), ?) AS last_seen_at,
                    COALESCE(c.name, '') AS name,
                    COALESCE(c.headquarters_address, '') AS address,
                    COALESCE(c.main_website, '') AS website,
                    COALESCE(ct.phone, '') AS phone,
                    COALESCE(ct.email, '') AS email,
                    (
                        SELECT GROUP_CONCAT(cat.name, ', ')
                        FROM company_category_mapping m
                        JOIN categories cat ON cat.id = m.category_id
                        WHERE m.company_id = c.id
                    ) AS categories,
                    CASE
                        WHEN COALESCE(cs.last_hash, '') != sha256_text(
                            COALESCE(c.name, '') || char(31) ||
                            COALESCE(c.tax_code, '') || char(31) ||
                            COALESCE(c.headquarters_address, '') || char(31) ||
                            COALESCE(c.main_website, '') || char(31) ||
                            COALESCE(c.business_type, '') || char(31) ||
                            COALESCE(c.legal_representative, '') || char(31) ||
                            COALESCE(c.trang_thai_hoat_dong, '') || char(31) ||
                            COALESCE(ct.phone, '') || char(31) ||
                            COALESCE(ct.fax, '') || char(31) ||
                            COALESCE(ct.email, '')
                        ) THEN 'updated'
                        ELSE 'unchanged'
                    END AS preview_status
                FROM company_sources cs
                JOIN companies c ON c.url = cs.source_company_key
                LEFT JOIN company_contacts ct ON ct.company_id = c.id
                WHERE cs.source_id = ?
                  AND cs.status != 'missing'
                ORDER BY cs.id
                LIMIT ?
                """,
                (now_text(), source_id, remaining),
            ).fetchall()
        )

    sample_counts = {"new": 0, "updated": 0, "unchanged": 0}
    for row in rows:
        status = clean_text(row["preview_status"])
        if status in sample_counts:
            sample_counts[status] += 1

    return {
        "source_id": source_id,
        "limit": limit,
        "category_total": int(category_row["total"] or 0),
        "listing_url_total": int(listing_row["total"] or 0),
        "company_total": company_total,
        "new_count": new_count,
        "tracked_count": max(company_total - new_count, 0),
        "missing_count": int(missing_row["total"] or 0),
        "sample_new_count": sample_counts["new"],
        "sample_updated_count": sample_counts["updated"],
        "sample_unchanged_count": sample_counts["unchanged"],
        "rows": [
            {
                "stt": index,
                "company_id": int(row["company_id"]),
                "status": clean_text(row["preview_status"]),
                "name": preview_cell_text(row["name"], first_fragment=True),
                "address": preview_cell_text(row["address"]),
                "phone": preview_cell_text(row["phone"]),
                "email": preview_cell_text(row["email"]),
                "website": preview_cell_text(row["website"]),
                "categories": preview_cell_text(row["categories"]),
                "link": clean_text(row["source_url"]),
                "source_company_key": clean_text(row["source_company_key"]),
                "last_seen_at": clean_text(row["last_seen_at"]),
            }
            for index, row in enumerate(rows, start=1)
        ],
    }


def run_trangvang_existing_sync(conn: sqlite3.Connection, job_id: int, source_id: int) -> None:
    timestamp = now_text()

    raise_if_job_cancelled(conn, job_id, "categories")
    update_job(conn, job_id, phase="categories")
    category_total = sync_source_categories(conn, source_id)
    raise_if_job_cancelled(conn, job_id, "categories")
    update_job(conn, job_id, total_categories=category_total)
    add_job_log(conn, job_id, f"Đã đồng bộ {category_total:,} URL ngành.", "categories")
    conn.commit()

    raise_if_job_cancelled(conn, job_id, "listings")
    update_job(conn, job_id, phase="listings")
    listing_row = conn.execute(
        """
        SELECT COUNT(DISTINCT TRIM(url)) AS total
        FROM listings
        WHERE COALESCE(TRIM(url), '') != ''
        """
    ).fetchone()
    listing_total = int(listing_row["total"] or 0)
    raise_if_job_cancelled(conn, job_id, "listings")
    add_job_log(conn, job_id, f"Đã nhận diện {listing_total:,} URL công ty từ danh sách ngành.", "listings")
    conn.commit()

    raise_if_job_cancelled(conn, job_id, "details")
    update_job(conn, job_id, phase="details", total_companies=listing_total)
    conn.execute("DROP TABLE IF EXISTS temp_source_snapshot")
    conn.execute(
        """
        CREATE TEMP TABLE temp_source_snapshot AS
        WITH canonical AS (
            SELECT
                TRIM(url) AS source_company_key,
                MIN(id) AS company_id,
                MAX(COALESCE(scraped_at, '')) AS last_seen_at
            FROM companies
            WHERE COALESCE(TRIM(url), '') != ''
            GROUP BY TRIM(url)
        )
        SELECT
            canonical.company_id,
            ? AS source_id,
            canonical.source_company_key AS source_url,
            canonical.source_company_key AS source_company_key,
            COALESCE(NULLIF(canonical.last_seen_at, ''), ?) AS last_seen_at,
            sha256_text(
                COALESCE(c.name, '') || char(31) ||
                COALESCE(c.tax_code, '') || char(31) ||
                COALESCE(c.headquarters_address, '') || char(31) ||
                COALESCE(c.main_website, '') || char(31) ||
                COALESCE(c.business_type, '') || char(31) ||
                COALESCE(c.legal_representative, '') || char(31) ||
                COALESCE(c.trang_thai_hoat_dong, '') || char(31) ||
                COALESCE(ct.phone, '') || char(31) ||
                COALESCE(ct.fax, '') || char(31) ||
                COALESCE(ct.email, '')
            ) AS detail_hash,
            COALESCE(c.name, '') AS raw_name,
            json_object(
                'name', COALESCE(c.name, ''),
                'tax_code', COALESCE(c.tax_code, ''),
                'address', COALESCE(c.headquarters_address, ''),
                'website', COALESCE(c.main_website, ''),
                'phone', COALESCE(ct.phone, ''),
                'email', COALESCE(ct.email, '')
            ) AS raw_payload_json
        FROM canonical
        JOIN companies c ON c.id = canonical.company_id
        LEFT JOIN company_contacts ct ON ct.company_id = c.id
        """,
        (source_id, timestamp),
    )
    conn.execute("CREATE INDEX IF NOT EXISTS temp_source_snapshot_key ON temp_source_snapshot(source_company_key)")
    raise_if_job_cancelled(conn, job_id, "details")

    detail_total = int(conn.execute("SELECT COUNT(*) AS total FROM temp_source_snapshot").fetchone()["total"] or 0)
    new_count = int(
        conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM temp_source_snapshot s
            LEFT JOIN company_sources cs
              ON cs.source_id = s.source_id
             AND cs.source_company_key = s.source_company_key
            WHERE cs.id IS NULL
            """
        ).fetchone()["total"]
        or 0
    )
    updated_count = int(
        conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM temp_source_snapshot s
            JOIN company_sources cs
              ON cs.source_id = s.source_id
             AND cs.source_company_key = s.source_company_key
            WHERE COALESCE(cs.last_hash, '') != COALESCE(s.detail_hash, '')
            """
        ).fetchone()["total"]
        or 0
    )
    unchanged_count = int(
        conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM temp_source_snapshot s
            JOIN company_sources cs
              ON cs.source_id = s.source_id
             AND cs.source_company_key = s.source_company_key
            WHERE COALESCE(cs.last_hash, '') = COALESCE(s.detail_hash, '')
            """
        ).fetchone()["total"]
        or 0
    )

    conn.execute(
        """
        INSERT INTO company_change_logs (
            company_id,
            source_id,
            job_id,
            field_name,
            old_value,
            new_value,
            changed_at
        )
        SELECT
            s.company_id,
            s.source_id,
            ?,
            'name',
            COALESCE(cs.raw_name, ''),
            COALESCE(s.raw_name, ''),
            ?
        FROM temp_source_snapshot s
        JOIN company_sources cs
          ON cs.source_id = s.source_id
         AND cs.source_company_key = s.source_company_key
        WHERE COALESCE(cs.raw_name, '') != COALESCE(s.raw_name, '')
        """,
        (job_id, timestamp),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO company_sources (
            company_id,
            source_id,
            source_url,
            source_company_key,
            first_seen_at,
            last_seen_at,
            last_crawled_at,
            last_hash,
            status,
            raw_name,
            raw_payload_json
        )
        SELECT
            company_id,
            source_id,
            source_url,
            source_company_key,
            ?,
            last_seen_at,
            ?,
            detail_hash,
            'active',
            raw_name,
            raw_payload_json
        FROM temp_source_snapshot
        """,
        (timestamp, timestamp),
    )
    conn.execute(
        """
        UPDATE company_sources
        SET
            company_id = (
                SELECT s.company_id
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            ),
            source_url = (
                SELECT s.source_url
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            ),
            last_seen_at = (
                SELECT s.last_seen_at
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            ),
            last_crawled_at = ?,
            last_hash = (
                SELECT s.detail_hash
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            ),
            status = 'active',
            last_error = '',
            raw_name = (
                SELECT s.raw_name
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            ),
            raw_payload_json = (
                SELECT s.raw_payload_json
                FROM temp_source_snapshot s
                WHERE s.source_id = company_sources.source_id
                  AND s.source_company_key = company_sources.source_company_key
            )
        WHERE source_id = ?
          AND EXISTS (
              SELECT 1
              FROM temp_source_snapshot s
              WHERE s.source_id = company_sources.source_id
                AND s.source_company_key = company_sources.source_company_key
          )
        """,
        (timestamp, source_id),
    )
    missing_cursor = conn.execute(
        """
        UPDATE company_sources
        SET
            status = 'missing',
            last_crawled_at = ?,
            last_error = 'Không thấy trong lần đồng bộ gần nhất'
        WHERE source_id = ?
          AND status != 'missing'
          AND NOT EXISTS (
              SELECT 1
              FROM temp_source_snapshot s
              WHERE s.source_id = company_sources.source_id
                AND s.source_company_key = company_sources.source_company_key
          )
        """,
        (timestamp, source_id),
    )
    missing_count = max(missing_cursor.rowcount, 0)
    raise_if_job_cancelled(conn, job_id, "details")
    update_job(
        conn,
        job_id,
        phase="details",
        total_companies=detail_total,
        processed_companies=detail_total,
        new_count=new_count,
        updated_count=updated_count,
        unchanged_count=unchanged_count,
        missing_count=missing_count,
    )
    add_job_log(
        conn,
        job_id,
        (
            f"Chi tiết: {detail_total:,} URL, mới {new_count:,}, "
            f"cập nhật {updated_count:,}, không đổi {unchanged_count:,}, mất {missing_count:,}."
        ),
        "details",
    )
    conn.commit()


def run_crawl_job(job_id: int, options: dict[str, Any] | None = None) -> None:
    try:
        with connect_db(read_only=False) as conn:
            row = conn.execute(
                """
                SELECT j.id AS job_id, j.source_id, j.mode, j.status, s.name, s.domain, s.adapter_key
                FROM crawl_jobs j
                JOIN sources s ON s.id = j.source_id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return

            source_id = int(row["source_id"])
            adapter_key = clean_text(row["adapter_key"]).casefold()
            mode = clean_text(row["mode"]).casefold()
            if is_cancel_requested_status(row["status"]):
                update_job(conn, job_id, status="cancelled", phase="cancelled", finished_at=now_text())
                add_job_log(conn, job_id, "Job đã được dừng trước khi bắt đầu.", "cancelled", "warn")
                conn.commit()
                return
            update_job(conn, job_id, status="running", phase="start", started_at=now_text())
            add_job_log(conn, job_id, f"Bắt đầu xử lý nguồn {clean_text(row['name'])}.", "start")
            conn.commit()
            raise_if_job_cancelled(conn, job_id, "start")

            if adapter_key not in ("trangvang", "smart"):
                message = f"Chưa có adapter crawl cho nguồn '{adapter_key}'."
                update_job(
                    conn,
                    job_id,
                    status="failed",
                    phase="adapter",
                    error_count=1,
                    error_message=message,
                    finished_at=now_text(),
                )
                add_job_log(conn, job_id, message, "adapter", "error")
                conn.commit()
                return

            if adapter_key == "smart":
                run_smart_live_crawl(conn, job_id, source_id, options)
            elif mode == "live":
                run_trangvang_live_crawl(conn, job_id, source_id, options)
            else:
                run_trangvang_existing_sync(conn, job_id, source_id)
            raise_if_job_cancelled(conn, job_id, "completed")
            update_job(conn, job_id, status="completed", phase="completed", finished_at=now_text())
            add_job_log(conn, job_id, "Hoàn tất job thu thập dữ liệu.", "completed")
            conn.commit()
    except CrawlCancelled:
        return
    except Exception as exc:
        with connect_db(read_only=False) as conn:
            row = conn.execute("SELECT status FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is not None and (is_cancel_requested_status(row["status"]) or clean_text(row["status"]) == "cancelled"):
                update_job(conn, job_id, status="cancelled", phase="cancelled", finished_at=now_text())
                add_job_log(conn, job_id, "Đã dừng job theo yêu cầu.", "cancelled", "warn")
                conn.commit()
                return
            update_job(
                conn,
                job_id,
                status="failed",
                phase="error",
                error_count=1,
                error_message=str(exc),
                finished_at=now_text(),
            )
            add_job_log(conn, job_id, str(exc), "error", "error")
            conn.commit()


@app.get("/")
def index(request: Request) -> Response:
    if request_session(request) is None:
        return RedirectResponse(url="/login?next=/", status_code=303)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/crawler")
def crawler() -> FileResponse:
    return FileResponse(STATIC_DIR / "crawler.html")


@app.get("/login")
def login_page(request: Request, next: str = "/") -> Response:
    if request_session(request) is not None:
        return RedirectResponse(url=safe_next_path(next), status_code=303)
    return FileResponse(STATIC_DIR / "login.html")


@app.post("/api/auth/login")
def login(payload: LoginPayload, response: Response) -> dict[str, Any]:
    if not auth_is_configured():
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình tài khoản nội bộ. Thiết lập IMM_BDA_LOGIN_PASSWORD hoặc IMM_BDA_PASSWORD_HASH.",
        )

    username = clean_text(payload.username)
    if not hmac.compare_digest(username, auth_username()) or not verify_login_password(payload.password):
        time.sleep(0.35)
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")

    max_age = AUTH_REMEMBER_MAX_AGE if payload.remember else AUTH_DEFAULT_MAX_AGE
    token = make_session_token(username, max_age)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=auth_cookie_secure(),
        samesite="strict",
        path="/",
    )
    return {"ok": True, "username": username, "expires_in": max_age}


@app.get("/api/auth/me")
def current_login(request: Request) -> dict[str, Any]:
    session = request_session(request)
    if not session:
        raise HTTPException(status_code=401, detail="Chưa đăng nhập")
    return {"ok": True, **session}


@app.post("/api/auth/logout")
def logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(AUTH_COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    source_count = 0
    if DB_PATH.exists():
        with connect_db() as conn:
            try:
                source_count = int(conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] or 0)
            except sqlite3.OperationalError:
                source_count = 0
    return {
        "ok": True,
        "database": str(DB_PATH),
        "database_exists": DB_PATH.exists(),
        "categories": len(load_categories()),
        "sources": source_count,
    }


@app.get("/api/crawler-summary")
def crawler_summary() -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM sources) AS source_total,
                (SELECT COUNT(*) FROM source_categories) AS category_total,
                (SELECT COUNT(*) FROM company_sources) AS company_total,
                (SELECT COUNT(DISTINCT company_id) FROM company_sources) AS unique_company_total,
                (SELECT COUNT(*) FROM companies) AS database_company_total,
                (SELECT COUNT(*) FROM crawl_jobs) AS job_total,
                (
                    SELECT COUNT(*)
                    FROM crawl_jobs
                    WHERE status IN ('queued', 'running', 'cancel_requested', 'cancelling')
                ) AS running_job_total
            """
        ).fetchone()
    return {
        "source_total": int(row["source_total"] or 0),
        "category_total": int(row["category_total"] or 0),
        "company_total": int(row["company_total"] or 0),
        "unique_company_total": int(row["unique_company_total"] or 0),
        "database_company_total": int(row["database_company_total"] or 0),
        "job_total": int(row["job_total"] or 0),
        "running_job_total": int(row["running_job_total"] or 0),
    }


@app.get("/api/sources")
def sources() -> dict[str, Any]:
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT
                s.*,
                (SELECT COUNT(*) FROM source_categories sc WHERE sc.source_id = s.id) AS category_count,
                (SELECT COUNT(*) FROM company_sources cs WHERE cs.source_id = s.id) AS company_count,
                (SELECT COUNT(*) FROM crawl_jobs j WHERE j.source_id = s.id) AS job_count,
                (SELECT j.status FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_status,
                (SELECT j.phase FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_phase,
                (SELECT j.updated_at FROM crawl_jobs j WHERE j.source_id = s.id ORDER BY j.id DESC LIMIT 1) AS last_job_at
            FROM sources s
            ORDER BY s.enabled DESC, s.name
            """
        ).fetchall()
    return {"sources": [source_to_dict(row) for row in rows]}


@app.get("/api/sources/{source_id}")
def source_detail(source_id: int) -> dict[str, Any]:
    return get_source_response(source_id)


@app.post("/api/sources", status_code=201)
def create_source(payload: SourcePayload) -> dict[str, Any]:
    name = clean_text(payload.name)
    domain = normalize_domain(payload.domain)
    start_url = clean_text(payload.start_url)
    adapter_key = detect_source_adapter(domain, start_url)
    if not name:
        raise HTTPException(status_code=400, detail="Tên nguồn không được để trống")
    if not domain:
        raise HTTPException(status_code=400, detail="Domain nguồn không được để trống")

    timestamp = now_text()
    try:
        with connect_db(read_only=False) as conn:
            cursor = conn.execute(
                """
                INSERT INTO sources (
                    name,
                    domain,
                    start_url,
                    adapter_key,
                    enabled,
                    crawl_delay_seconds,
                    config_json,
                    notes,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    domain,
                    start_url,
                    adapter_key,
                    1 if payload.enabled else 0,
                    float(payload.crawl_delay_seconds),
                    json.dumps(payload.config, ensure_ascii=False, sort_keys=True),
                    clean_text(payload.notes),
                    timestamp,
                    timestamp,
                ),
            )
            source_id = int(cursor.lastrowid)
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Domain nguồn đã tồn tại") from exc

    return get_source_response(source_id)


@app.put("/api/sources/{source_id}")
def update_source(source_id: int, payload: SourcePayload) -> dict[str, Any]:
    name = clean_text(payload.name)
    domain = normalize_domain(payload.domain)
    start_url = clean_text(payload.start_url)
    adapter_key = detect_source_adapter(domain, start_url)
    if not name:
        raise HTTPException(status_code=400, detail="Tên nguồn không được để trống")
    if not domain:
        raise HTTPException(status_code=400, detail="Domain nguồn không được để trống")

    try:
        with connect_db(read_only=False) as conn:
            get_source_row(conn, source_id)
            conn.execute(
                """
                UPDATE sources
                SET
                    name = ?,
                    domain = ?,
                    start_url = ?,
                    adapter_key = ?,
                    enabled = ?,
                    crawl_delay_seconds = ?,
                    config_json = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    name,
                    domain,
                    start_url,
                    adapter_key,
                    1 if payload.enabled else 0,
                    float(payload.crawl_delay_seconds),
                    json.dumps(payload.config, ensure_ascii=False, sort_keys=True),
                    clean_text(payload.notes),
                    now_text(),
                    source_id,
                ),
            )
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Domain nguồn đã tồn tại") from exc

    return get_source_response(source_id)


@app.delete("/api/sources/{source_id}")
def delete_source(source_id: int) -> dict[str, Any]:
    with connect_db(read_only=False) as conn:
        row = conn.execute("SELECT id, name FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy nguồn dữ liệu")
        conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        conn.commit()
    return {"ok": True, "deleted_id": source_id, "name": clean_text(row["name"])}


@app.get("/api/sources/{source_id}/preview")
def source_preview(
    source_id: int,
    limit: int = Query(10, ge=1, le=1000),
    live: bool = Query(False),
    workers: int = Query(0, ge=0, le=32),
    max_categories: int | None = Query(None, ge=1, le=100000),
    start_url: str = "",
) -> dict[str, Any]:
    with connect_db() as conn:
        source = get_source_row(conn, source_id)
        adapter_key = clean_text(source["adapter_key"]).casefold()
        if adapter_key not in ("trangvang", "smart"):
            raise HTTPException(status_code=400, detail="Nguồn này chưa có adapter review")
        preview_options = {
            "workers": workers,
            "max_categories": max_categories,
            "max_companies": limit,
            "start_url": start_url,
        }
        if adapter_key == "smart":
            return preview_smart_live_source(conn, source, limit, preview_options)
        if live:
            return preview_trangvang_live_source(
                conn,
                source,
                limit,
                preview_options,
            )
        return preview_trangvang_existing_source(conn, source_id, limit)


@app.get("/api/sources/{source_id}/estimate")
def source_estimate(
    source_id: int,
    mode: str = "full",
    workers: int = Query(0, ge=0, le=32),
    max_categories: int | None = Query(None, ge=1, le=100000),
    max_companies: int | None = Query(None, ge=1, le=1000000),
    start_url: str = "",
) -> dict[str, Any]:
    options = {
        "workers": workers,
        "max_categories": max_categories,
        "max_companies": max_companies,
        "start_url": start_url,
    }
    with connect_db() as conn:
        source = get_source_row(conn, source_id)
        return estimate_source_crawl(conn, source, mode, options)


@app.post("/api/smart-adapter/preview")
def smart_adapter_preview(payload: SmartPreviewPayload) -> dict[str, Any]:
    return preview_smart_adapter(payload)


@app.post("/api/sources/{source_id}/crawl")
def start_source_crawl(
    source_id: int,
    background_tasks: BackgroundTasks,
    mode: str = "full",
    workers: int = Query(0, ge=0, le=32),
    max_categories: int | None = Query(None, ge=1, le=100000),
    max_companies: int | None = Query(None, ge=1, le=1000000),
    start_url: str = "",
) -> dict[str, Any]:
    with connect_db() as conn:
        source = get_source_row(conn, source_id)
        if not bool(source["enabled"]):
            raise HTTPException(status_code=400, detail="Nguồn đang tắt, không thể chạy crawl")

    job_id = create_crawl_job(source_id, mode)
    options = {
        "workers": workers,
        "max_categories": max_categories,
        "max_companies": max_companies,
        "start_url": start_url,
    }
    background_tasks.add_task(run_crawl_job, job_id, options)
    return get_job_response(job_id)


@app.get("/api/crawl-jobs")
def crawl_jobs(
    source_id: int | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    params: list[Any] = []
    where = ""
    if source_id is not None:
        where = "WHERE j.source_id = ?"
        params.append(source_id)
    params.append(limit)

    with connect_db() as conn:
        rows = conn.execute(
            f"""
            SELECT j.*, s.name AS source_name
            FROM crawl_jobs j
            JOIN sources s ON s.id = j.source_id
            {where}
            ORDER BY j.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return {"jobs": [job_to_dict(row) for row in rows]}


@app.get("/api/crawl-jobs/{job_id}")
def crawl_job_detail(job_id: int) -> dict[str, Any]:
    return get_job_response(job_id)


@app.post("/api/crawl-jobs/{job_id}/cancel")
def cancel_crawl_job(job_id: int) -> dict[str, Any]:
    last_error = ""
    for attempt in range(5):
        try:
            with connect_db(read_only=False) as conn:
                row = conn.execute("SELECT id, status, phase FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Không tìm thấy job")
                status = clean_text(row["status"]).casefold()
                if is_final_job_status(status):
                    return get_job_response(job_id)
                if not is_cancel_requested_status(status):
                    update_job(conn, job_id, status="cancel_requested")
                    add_job_log(conn, job_id, "Đã nhận yêu cầu dừng job.", clean_text(row["phase"]) or "cancel", "warn")
                    conn.commit()
            return get_job_response(job_id)
        except sqlite3.OperationalError as exc:
            last_error = str(exc)
            if "locked" not in last_error.casefold():
                raise
            time.sleep(0.4 * (attempt + 1))
    raise HTTPException(status_code=503, detail=f"Database đang bận, chưa gửi được yêu cầu dừng job: {last_error}")


@app.get("/api/crawl-jobs/{job_id}/logs")
def crawl_job_logs(job_id: int) -> dict[str, Any]:
    with connect_db() as conn:
        if conn.execute("SELECT 1 FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy job")
        rows = conn.execute(
            """
            SELECT id, job_id, level, phase, message, created_at
            FROM crawl_job_logs
            WHERE job_id = ?
            ORDER BY id
            """,
            (job_id,),
        ).fetchall()
    return {
        "logs": [
            {
                "id": int(row["id"]),
                "job_id": int(row["job_id"]),
                "level": clean_text(row["level"]),
                "phase": clean_text(row["phase"]),
                "message": clean_text(row["message"]),
                "created_at": clean_text(row["created_at"]),
            }
            for row in rows
        ]
    }


@app.get("/api/categories")
def categories(
    q: str = Query("", min_length=0),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    groups = search_category_groups(q, limit)
    return {
        "query": clean_text(q),
        "total": len(groups),
        "categories": groups,
    }


@app.get("/api/companies")
def companies(
    category_ids: str = Query(...),
    q: str = Query(""),
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    ids = parse_category_ids(category_ids)
    rows = fetch_companies(ids, q)
    page = rows[offset : offset + limit]
    for index, row in enumerate(page, start=offset + 1):
        row["stt"] = index
    return {
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "rows": page,
    }


@app.get("/api/export")
def export_excel(
    category_ids: str = Query(...),
    q: str = Query(""),
) -> FileResponse:
    ids = parse_category_ids(category_ids)
    rows = fetch_companies(ids, q)
    if not rows:
        raise HTTPException(status_code=404, detail="Không có công ty đủ điều kiện để xuất Excel")

    output_path = make_excel(rows, q)
    return FileResponse(
        output_path,
        filename=output_path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.get("/api/export/contacts")
def export_all_contacts() -> FileResponse:
    rows = fetch_unique_contacts()
    if not rows:
        raise HTTPException(status_code=404, detail="Không có dòng có số điện thoại để xuất Excel")

    output_path = make_contacts_excel(rows)
    return FileResponse(
        output_path,
        filename=output_path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
