"""Clay is an input, not a source we scrape.

In the HTTP API column, Clay calls Fieldnote. In the webhook, Clay posts a row.
Mock mode can also overlay a recorded Clay payload onto a fixture prospect when
the operator's row is missing a public identifier. Live mode does not invent a
Clay pull API; the row arrives from Clay.
"""

import json
import re

from fieldnote.config import Settings
from fieldnote.models import ProspectInput

TEXT_FIELDS = {
    "full_name": "full_name",
    "Full Name": "full_name",
    "Name": "full_name",
    "name": "full_name",
    "email": "email",
    "Email": "email",
    "title": "title",
    "Title": "title",
    "company": "company",
    "Company": "company",
    "company_domain": "company_domain",
    "Domain": "company_domain",
    "github_login": "github_login",
    "GitHub": "github_login",
    "Github": "github_login",
    "prospect_id": "prospect_id",
    "Prospect ID": "prospect_id",
    "clay_record_id": "clay_record_id",
    "Record ID": "clay_record_id",
}

LIST_FIELDS = {
    "podcast_rss_urls": "podcast_rss_urls",
    "Podcast RSS": "podcast_rss_urls",
    "youtube_video_ids": "youtube_video_ids",
    "YouTube IDs": "youtube_video_ids",
}


def apply_clay_overlay(
    prospect: ProspectInput,
    settings: Settings,
) -> tuple[ProspectInput, list[str]]:
    flags = ["clay_mocked"] if settings.data_mode == "mock" else []
    if settings.data_mode != "mock":
        return prospect, flags
    path = settings.fixtures_dir / "clay" / f"{prospect.prospect_id}.json"
    if not path.exists():
        return prospect, flags
    payload = json.loads(path.read_text(encoding="utf-8"))
    fields = payload.get("fields") if isinstance(payload, dict) else None
    if not isinstance(fields, dict):
        return prospect, flags
    updates, applied = _updates_from_fields(prospect, fields)
    if isinstance(payload.get("record_id"), str) and not prospect.clay_record_id:
        updates["clay_record_id"] = payload["record_id"]
        applied = True
    if applied:
        flags.append("clay_fields_applied")
        prospect = prospect.model_copy(update=updates)
    return prospect, flags


def prospect_from_clay(payload: dict[str, object]) -> ProspectInput:
    """Accept either a flat research body or a Clay webhook envelope."""
    if isinstance(payload.get("data"), dict):
        fields = dict(payload["data"])
        record_id = payload.get("record_id") or payload.get("id")
        if isinstance(record_id, str) and "clay_record_id" not in fields:
            fields["clay_record_id"] = record_id
    else:
        fields = dict(payload)
    data: dict[str, object] = {
        "prospect_id": "prospect",
        "full_name": "",
    }
    for key, value in fields.items():
        if key in TEXT_FIELDS and isinstance(value, str) and value.strip():
            data[TEXT_FIELDS[key]] = value.strip()
        elif key in LIST_FIELDS:
            data[LIST_FIELDS[key]] = _as_list(value)
        elif key == "synthetic" and isinstance(value, bool):
            data["synthetic"] = value
        elif key == "consent_basis" and isinstance(value, str):
            data["consent_basis"] = value
    if not str(data.get("full_name") or "").strip():
        raise ValueError("full_name is required")
    if data.get("prospect_id") in (None, "", "prospect"):
        data["prospect_id"] = _slug(str(data["full_name"]))
    return ProspectInput.model_validate(data)


def _updates_from_fields(
    prospect: ProspectInput,
    fields: dict[str, object],
) -> tuple[dict[str, object], bool]:
    updates: dict[str, object] = {}
    for key, value in fields.items():
        if key in TEXT_FIELDS:
            dest = TEXT_FIELDS[key]
            if dest in {"prospect_id", "full_name", "email"}:
                continue
            current = getattr(prospect, dest)
            if isinstance(value, str) and value.strip() and not current:
                updates[dest] = value.strip()
        elif key in LIST_FIELDS:
            dest = LIST_FIELDS[key]
            current = getattr(prospect, dest)
            values = _as_list(value)
            if values and not current:
                updates[dest] = values
    return updates, bool(updates)


def _as_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[|,]", value) if part.strip()]
    return []


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return slug or "prospect"
