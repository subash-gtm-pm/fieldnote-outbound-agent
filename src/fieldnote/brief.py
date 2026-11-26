"""Render the research brief from grounded claims only."""

from fieldnote.copy import DISCLAIMER
from fieldnote.models import Claim, EmailDraft, EvidenceItem, ProspectInput


def render_brief(
    prospect: ProspectInput,
    evidence: list[EvidenceItem],
    claims: list[Claim],
    draft: EmailDraft,
    flags: list[str],
) -> str:
    banner = (
        "> **Fictional fixture. Not a real person, company, repository, or show.**"
        if prospect.synthetic
        else "> Operator-supplied identifiers. Claims below are limited to fetched public evidence."
    )
    lines = [
        f"# Research brief: {prospect.full_name}",
        "",
        banner,
        "",
        f"- Prospect id: `{prospect.prospect_id}`",
        f"- Consent basis: `{prospect.consent_basis}`",
        f"- Company supplied by the operator: {prospect.company or 'not provided'}",
        f"- Title supplied by the operator: {prospect.title or 'not provided'}",
        f"- Personalization: {'fallback, evidence was too thin' if draft.fallback_used else 'cited public work'}",
        "",
        "## Claims used for personalization",
        "",
    ]
    if not claims:
        lines.append("No quotable public evidence. The email must stay general.")
        lines.append("")
    for claim in claims:
        lines.extend(
            [
                f"### {claim.claim_id}",
                "",
                claim.text,
                "",
                f"- Source type: `{claim.source_type}`",
                f"- Source URL: {claim.source_url}",
                f"- Verbatim excerpt: {claim.supporting_excerpt}",
                "",
            ]
        )
    enrichment = [item for item in evidence if not item.usable_for_personalization]
    lines.extend(["## Enrichment not used in the email", ""])
    if not enrichment:
        lines.append("No Apollo or other firmographic record was attached.")
        lines.append("")
    for item in enrichment:
        lines.extend(
            [
                f"- {item.title}: {item.excerpt}",
                f"  Source: {item.url}",
                "",
            ]
        )
    unused = [item for item in evidence if item.usable_for_personalization and item.evidence_id not in {c.evidence_id for c in claims}]
    if unused:
        lines.extend(["## Fetched, not quoted", ""])
        for item in unused:
            lines.append(f"- {item.title} ({item.source_type}): {item.url}")
        lines.append("")
    lines.extend(
        [
            "## Flags",
            "",
            ", ".join(f"`{flag}`" for flag in flags) if flags else "none",
            "",
            "## Boundary",
            "",
            DISCLAIMER,
            "",
        ]
    )
    return "\n".join(lines)
