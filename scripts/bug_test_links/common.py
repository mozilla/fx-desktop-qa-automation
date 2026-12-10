"""Settings and helpers shared by the bug-test-links loader."""

import os
from datetime import datetime, timezone

SINCE_DATE = os.environ.get("SINCE_DATE") or "2026-10-13"


def since_epoch() -> int:
    return int(
        datetime.fromisoformat(SINCE_DATE).replace(tzinfo=timezone.utc).timestamp()
    )


def epoch_to_iso(value: int | None) -> str | None:
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else None
