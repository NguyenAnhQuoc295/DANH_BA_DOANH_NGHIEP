# PRODUCT.md

## 1. Product Overview
- Product name: DanhBa Internal Directory
- Business goal: Chuyen bo script scrape du lieu doanh nghiep thanh ung dung noi bo co API + dashboard de van hanh on dinh va cap nhat du lieu theo quy trinh.
- Primary users: admin, operator, editor, viewer.
- Core problems being solved:
  - Quan ly du lieu cong ty canonical (mot cong ty mot ban ghi).
  - Quan ly contacts theo tung dong du lieu de de tim kiem/sua/xoa/dedupe.
  - Dieu khien scrape job trong app (bat/tat, tao job, pause/resume/stop, retry).
  - Theo doi data quality va review thay doi do scrape de xuat.
- Current project phase: MVP foundation + non-scrape operational features implemented tren SQLite, scrape adapter duoc de lai cho phase sau.

## 2. Feature Map
- Existing features:
  - Backend FastAPI module hoa (auth, companies, contacts, categories, scrape control, data quality, data review, export).
  - User management APIs (list/create/update/reset password/change password).
  - Legacy to canonical migration APIs trong cung `trangvang.db` (da chay migrate that tren DB chinh).
  - SQLite maintenance APIs + script (backup, list backups, integrity check, restore backup, prune backups, download backup file).
  - Data quality detail APIs (missing contacts list, duplicate tax-code groups).
  - SQLAlchemy canonical schema + Alembic initial migration.
  - Frontend React/Vite dashboard voi cac page van hanh: login, dashboard, companies detail/edit + contacts + branches + products/services + category picker theo ten, scrape control, scrape jobs/logs, data quality, data review, users, exports, admin ops.
  - Scrape job processing APIs (process one job/process pending batch) de van hanh tien do trong app.
  - Export APIs gom tao CSV va list lich su exports.
  - Docker Compose local stack (sqlite file + redis + backend + frontend).
  - Backend tests cho health/auth/company-contact flow va admin features.
- Planned features:
  - Worker scrape that su (queue + retry policy + progress update).
  - Backend adapter scrape that su de cap nhat du lieu tu target URL (khong chi process status).
  - Audit log + observability nang cao.
  - Scheduler backup cho SQLite + retention policy tu dong theo lich.
- Deprecated features:
  - Van hanh du lieu chi bang script scrape + sqlite thu cong (se duoc thay bang app noi bo).

## 3. Architecture Snapshot (2026-05-29)
- Backend: FastAPI + SQLAlchemy + Alembic.
- Frontend: React + Vite.
- Database: SQLite (`trangvang.db`) la nguon du lieu chinh.
- Worker/Queue: scaffold worker loop, Redis san sang de tich hop queue.
- Deploy noi bo: Docker Compose.

## 4. Canonical Data Principles
- `m_companies`: moi cong ty mot dong canonical.
- `c_company_categories`: quan he nhieu-nhieu cong ty-nganh.
- `c_company_contacts`: moi contact la mot dong (`type`, `value`, `label`, `is_primary`).
- Scraper mac dinh an toan du lieu: `scope=missing_only`, `update_mode=fill_blank`.
- Neu du lieu scrape khac du lieu hien tai, uu tien dua vao `t_data_update_suggestions` de review.

## 5. Runtime Data Snapshot (2026-05-29)
- Legacy source tables van duoc giu nguyen trong `trangvang.db`.
- Canonical tables da duoc nap:
  - `m_categories`: 3,253
  - `m_companies`: 155,184
  - `c_company_categories`: 336,575
  - `c_company_contacts`: 2,934
  - `c_company_branches`: 12
  - `c_company_products_services`: 2,104
