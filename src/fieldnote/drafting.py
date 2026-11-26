"""Render the email from grounded claims.

The template is the offline model and the repair path for a live model. It can
quote an excerpt, name the source that contained it, and describe Harborline.
It cannot add a fact about the prospect that is not one of those quotes.
"""

from fieldnote.config import Settings
from fieldnote.copy import ASK, FIXTURE_NOTICE, THIN_PHRASE
from fieldnote.grounding import quotable, select_pair, source_label
from fieldnote.models import Claim, EmailDraft, EvidenceItem, ProspectInput


def render_email(
    prospect: ProspectInput,
    evidence: list[EvidenceItem],
    claims: list[Claim],
    settings: Settings,
) -> EmailDraft:
    pair = select_pair(evidence)
    if not pair:
        return fallback_email(prospect, settings)
    return personal_email(prospect, pair, claims, settings)


def fallback_email(prospect: ProspectInput, settings: Settings) -> EmailDraft:
    company = prospect.company or "the company you named"
    first = first_name(prospect.full_name)
    notice = f"{FIXTURE_NOTICE}\n\n" if prospect.synthetic else ""
    body = (
        f"{notice}{first} —\n\n"
        f"I do not have {THIN_PHRASE} this note, so it stays general. "
        "Nothing in this email describes your work. The public sources that were "
        "checked did not support a specific claim I could cite.\n\n"
        f"{settings.sender_generic} If a one-page overview would be useful at {company}, "
        "reply and I will send it. If it would not be useful, you can ignore this note.\n\n"
        f"{settings.unsubscribe_line}\n\n"
        f"{settings.sender_name}\n"
        f"{settings.sender_title}, {settings.sender_company}\n"
    )
    subject = f"{company}: a general note from {settings.sender_company}"
    return EmailDraft(
        subject=subject[:80],
        body=body,
        cited_claim_ids=[],
        thin_evidence=True,
        fallback_used=True,
        unsubscribe_line=settings.unsubscribe_line,
    )


def personal_email(
    prospect: ProspectInput,
    pair: list[EvidenceItem],
    claims: list[Claim],
    settings: Settings,
) -> EmailDraft:
    cited: list[Claim] = []
    paragraphs: list[str] = []
    for item in pair:
        quote = quotable(item.excerpt)
        if quote is None:
            continue
        claim = next((row for row in claims if row.evidence_id == item.evidence_id), None)
        if claim is None:
            continue
        cited.append(claim)
        verb = _verb(item, prospect)
        paragraphs.append(f'The {source_label(item)} {verb}: "{quote}" [{len(cited)}].')
    if not cited:
        return fallback_email(prospect, settings)
    notice = f"{FIXTURE_NOTICE}\n\n" if prospect.synthetic else ""
    sources = "\n".join(f"[{index}] {claim.source_url}" for index, claim in enumerate(cited, start=1))
    body = (
        f"{notice}{first_name(prospect.full_name)} —\n\n"
        + "\n\n".join(paragraphs)
        + "\n\n"
        + f"{settings.sender_bridge}\n\n{ASK}\n\n"
        + f"{settings.unsubscribe_line}\n\n"
        + f"{settings.sender_name}\n{settings.sender_title}, {settings.sender_company}\n\n"
        + f"Sources:\n{sources}\n"
    )
    anchor = pair[0].metadata.get("repo") or pair[0].metadata.get("show") or pair[0].metadata.get("talk") or "your public work"
    return EmailDraft(
        subject=f"{anchor}: a note from {settings.sender_company}"[:80],
        body=body,
        cited_claim_ids=[claim.claim_id for claim in cited],
        thin_evidence=False,
        fallback_used=False,
        unsubscribe_line=settings.unsubscribe_line,
    )


def first_name(full_name: str) -> str:
    parts = full_name.strip().split()
    return parts[0] if parts else "there"


def _verb(evidence: EvidenceItem, prospect: ProspectInput) -> str:
    if evidence.source_type.startswith("github"):
        return "says"
    hay = f"{evidence.title}\n{evidence.excerpt}"
    if prospect.full_name.casefold() in hay.casefold():
        return "says"
    return "includes"
