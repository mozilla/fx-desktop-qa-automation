"""Settings and HTTP helpers shared by the bug-test-links loader."""

import os
from datetime import datetime, timezone
from time import sleep
from typing import Any

import requests

SINCE_DATE = os.environ.get("SINCE_DATE") or "2026-10-13"
HEADERS = {"User-Agent": "starfox-bug-test-links"}
# Gateway errors from an overloaded server, worth retrying after a wait.
RETRY_STATUSES = {502, 503, 504}


def since_epoch() -> int:
    return int(
        datetime.fromisoformat(SINCE_DATE).replace(tzinfo=timezone.utc).timestamp()
    )


def epoch_to_iso(value: int | None) -> str | None:
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else None


def get_json(url: str, params: dict, retries: int = 5) -> Any:
    """GET with a wait-and-retry on rate limiting and gateway errors."""
    for attempt in range(retries):
        response = requests.get(url, params=params, headers=HEADERS, timeout=120)
        if response.status_code == 429 and attempt < retries - 1:
            sleep(int(response.headers.get("Retry-After", 60)))
        elif response.status_code in RETRY_STATUSES and attempt < retries - 1:
            sleep(30 * (attempt + 1))
        else:
            response.raise_for_status()
            return response.json()
