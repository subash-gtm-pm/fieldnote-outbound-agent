"""Shared source helpers."""

import json
from datetime import UTC, datetime
from typing import Any

from fieldnote.models import EvidenceItem


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def assign_timestamp(item: EvidenceItem) -> EvidenceItem:
    if item.retrieved_at:
        return item
    return item.model_copy(update={"retrieved_at": now_iso()})


def loads_json(body: bytes) -> Any:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return None
