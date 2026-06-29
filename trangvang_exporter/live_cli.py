from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .main import create_crawl_job, ensure_management_schema, get_job_response, run_crawl_job


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a live Trang Vang crawl job.")
    parser.add_argument("--source-id", type=int, default=1)
    parser.add_argument("--workers", type=int, default=0, help="0 means auto")
    parser.add_argument("--max-categories", type=int, default=1)
    parser.add_argument("--max-companies", type=int, default=20)
    parser.add_argument("--start-url", default="")
    parser.add_argument("--full", action="store_true", help="No category/company limit")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    ensure_management_schema()
    options: dict[str, Any] = {
        "workers": args.workers,
        "start_url": args.start_url,
    }
    if not args.full:
        options["max_categories"] = args.max_categories
        options["max_companies"] = args.max_companies

    job_id = create_crawl_job(args.source_id, "live")
    print(f"Created live crawl job #{job_id}", flush=True)
    run_crawl_job(job_id, options)
    result = get_job_response(job_id)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0 if result.get("status") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
