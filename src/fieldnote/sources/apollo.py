"""Apollo people and organization enrichment.

The adapter is mocked unless `FIELDNOTE_DATA_MODE=live` and `FIELDNOTE_APOLLO_API_KEY`
is set. The API key is sent in a header, never in the query string. Email, phone,
and street fields are dropped before an evidence item is built. Apollo records are
firmographics: they may appear in the brief, and they are not allowed to become
personalization claims.
"""

import json
import re
from urllib.parse import quote

from fieldnote.config import Settings
from fieldnote.http import Fetcher, FetchError
from fieldnote.models import EvidenceItem, ProspectInput
from fieldnote.sources.common import assign_timestamp, loads_json

DOMAIN_RE = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")
PEOPLE_URL = "https://api.apollo.io/api/v1/people/match"
ORG_URL = "https://api.apollo.io/api/v1/organizations/enrich"


def gather_apollo(
    prospect: ProspectInput,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[list[EvidenceItem], list[str]]:
    if settings.data_mode == "mock":
        path = settings.fixtures_dir / "apollo" / f"{prospect.prospect_id}.json"
        if not path.exists():
            return [], ["apollo_mocked"]
        payload = json.loads(path.read_text(encoding="utf-8"))
        item = evidence_from_apollo(
            payload.get("person_match") or {},
            payload.get("organization_enrich") or {},
            prospect,
            mocked=True,
        )
        return ([item] if item else []), ["apollo_mocked"]
    if not settings.apollo_api_key:
        return [], ["apollo_skipped_no_key"]
    headers = {
        "Content-Type": "application/json",
        "User-Agent": settings.user_agent,
        "X-Api-Key": settings.apollo_api_key,
    }
    body: dict[str, object] = {"name": prospect.full_name}
    domain = _domain(prospect.company_domain)
    if domain:
        body["domain"] = domain
    if prospect.email:
        body["email"] = prospect.email
    try:
        person_result = fetcher.post(PEOPLE_URL, json_body=body, headers=headers, bucket="apollo")
    except FetchError:
        return [], ["apollo_unavailable"]
    if person_result.status != 200:
        return [], [f"apollo_error_{person_result.status}"]
    person_payload = loads_json(person_result.body) or {}
    org_payload: dict[str, object] = {}
    if domain:
        org_url = f"{ORG_URL}?domain={quote(domain)}"
        try:
            org_result = fetcher.get(org_url, headers=headers, bucket="apollo")
        except FetchError:
            org_result = None
        if org_result is not None and org_result.status == 200:
            loaded = loads_json(org_result.body)
            if isinstance(loaded, dict):
                org_payload = loaded
    item = evidence_from_apollo(person_payload, org_payload, prospect, mocked=False)
    return ([item] if item else []), []


def evidence_from_apollo(
    person_payload: dict[str, object],
    org_payload: dict[str, object],
    prospect: ProspectInput,
    *,
    mocked: bool,
) -> EvidenceItem | None:
    person = person_payload.get("person") if isinstance(person_payload, dict) else None
    if not isinstance(person, dict):
        person = {}
    organization = person.get("organization") if isinstance(person.get("organization"), dict) else {}
    enriched = org_payload.get("organization") if isinstance(org_payload, dict) else None
    if not isinstance(enriched, dict):
        enriched = {}
    title = _text(person.get("title"))
    company = _text(organization.get("name")) or _text(enriched.get("name"))
    industry = _text(organization.get("industry")) or _text(enriched.get("industry"))
    employees = enriched.get("estimated_num_employees")
    parts: list[str] = []
    metadata: dict[str, str] = {"mocked": "true" if mocked else "false"}
    if title:
        parts.append(f"title={title}")
        metadata["title"] = title
    if company:
        parts.append(f"organization.name={company}")
        metadata["company"] = company
    if industry:
        parts.append(f"organization.industry={industry}")
        metadata["industry"] = industry
    if isinstance(employees, int):
        parts.append(f"organization.estimated_num_employees={employees}")
        metadata["estimated_num_employees"] = str(employees)
    if not parts:
        return None
    url = f"https://fixtures.fieldnote.invalid/apollo/{prospect.prospect_id}" if mocked else PEOPLE_URL
    return assign_timestamp(
        EvidenceItem(
            source_type="apollo_enrichment",
            url=url,
            title="Apollo people and organization enrichment",
            excerpt="; ".join(parts),
            retrieved_at="",
            usable_for_personalization=False,
            metadata=metadata,
        )
    )


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _domain(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip().casefold()
    if DOMAIN_RE.fullmatch(candidate):
        return candidate
    return None
