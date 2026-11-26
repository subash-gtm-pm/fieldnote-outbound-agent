"""Load the fictional prospect catalog and operator CSV files."""

import csv
import json
import re
from pathlib import Path

from fieldnote.config import Settings
from fieldnote.models import ProspectInput

BOOL_TRUE = {"1", "true", "yes", "y"}


def load_manifest(settings: Settings) -> list[ProspectInput]:
    manifest = json.loads((settings.fixtures_dir / "manifest.json").read_text(encoding="utf-8"))
    prospects: list[ProspectInput] = []
    for prospect_id in manifest:
        path = settings.fixtures_dir / "prospects" / f"{prospect_id}.json"
        prospects.append(ProspectInput.model_validate_json(path.read_text(encoding="utf-8")))
    return prospects


def load_prospect(settings: Settings, prospect_id: str) -> ProspectInput:
    for prospect in load_manifest(settings):
        if prospect.prospect_id == prospect_id:
            return prospect
    raise KeyError(prospect_id)


def load_csv(path: Path) -> list[ProspectInput]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return [_row_to_prospect(row) for row in reader]


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "prospect_id",
        "synthetic",
        "full_name",
        "company",
        "email_subject",
        "email_body",
        "thin_evidence",
        "fallback_used",
        "flags",
        "citation_urls",
        "overall_score",
        "brief_markdown",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _row_to_prospect(row: dict[str, str | None]) -> ProspectInput:
    def cell(name: str) -> str:
        return (row.get(name) or "").strip()

    full_name = cell("full_name")
    if not full_name:
        raise ValueError("CSV row is missing full_name")
    prospect_id = cell("prospect_id") or _slug(full_name)
    synthetic_cell = cell("synthetic").casefold()
    return ProspectInput(
        prospect_id=prospect_id,
        full_name=full_name,
        email=cell("email") or None,
        title=cell("title") or None,
        company=cell("company") or None,
        company_domain=cell("company_domain") or None,
        github_login=cell("github_login") or None,
        podcast_rss_urls=_split_multi(cell("podcast_rss_urls")),
        youtube_video_ids=_split_multi(cell("youtube_video_ids")),
        synthetic=synthetic_cell in BOOL_TRUE,
        consent_basis=cell("consent_basis") or "customer_supplied_public_identifiers",
        clay_record_id=cell("clay_record_id") or None,
    )


def _split_multi(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[|,]", value) if part.strip()]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return slug or "prospect"
