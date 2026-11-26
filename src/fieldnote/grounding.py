"""Grounding helpers.

A claim is usable only when its excerpt is a verbatim substring of a fetched
source. The email drafter and the hallucination check both call these functions
so they cannot disagree about what "verbatim" means.
"""

import re

from fieldnote.models import Claim, EvidenceItem

MIN_EXCERPT_CHARS = 40
MAX_QUOTE_CHARS = 140

PRIORITY = {
    "podcast_transcript": 30,
    "youtube_caption": 30,
    "github_readme": 30,
    "podcast_shownotes": 25,
    "github_commit": 20,
    "github_repo": 15,
    "github_profile": 10,
}


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def quotable(excerpt: str) -> str | None:
    """Pick one sentence that is long enough to be a real quote and short enough to mail."""
    parts = re.split(r"(?<=[.!?])\s+", excerpt.strip())
    for part in parts:
        cleaned = normalize_ws(part)
        if cleaned.startswith("#"):
            continue
        if MIN_EXCERPT_CHARS <= len(cleaned) <= MAX_QUOTE_CHARS:
            return cleaned
    return None


def is_verbatim(excerpt: str, evidence: EvidenceItem) -> bool:
    needle = normalize_ws(excerpt)
    if len(needle) < MIN_EXCERPT_CHARS:
        return False
    return needle in normalize_ws(evidence.excerpt)


def family(source_type: str) -> str:
    if source_type.startswith("github"):
        return "github"
    if source_type.startswith("podcast"):
        return "podcast"
    if source_type.startswith("youtube"):
        return "youtube"
    return source_type


def source_label(evidence: EvidenceItem) -> str:
    repo = evidence.metadata.get("repo", "")
    show = evidence.metadata.get("show", "")
    talk = evidence.metadata.get("talk", "")
    if evidence.source_type == "github_readme" and repo:
        return f"{repo} README"
    if evidence.source_type == "github_commit" and repo:
        return f"commit on {repo}"
    if evidence.source_type == "github_repo" and repo:
        return f"{repo} repository description"
    if evidence.source_type == "github_profile":
        return "GitHub bio"
    if evidence.source_type == "podcast_transcript" and show:
        return f"{show} episode"
    if evidence.source_type == "podcast_shownotes" and show:
        return f"{show} show notes"
    if evidence.source_type == "youtube_caption" and talk:
        return f"talk {talk}"
    return evidence.title


def select_pair(evidence: list[EvidenceItem]) -> list[EvidenceItem]:
    """Choose one or two items, preferring two different source families."""
    usable: list[tuple[int, EvidenceItem]] = []
    for index, item in enumerate(evidence):
        if not item.usable_for_personalization:
            continue
        if quotable(item.excerpt) is None:
            continue
        usable.append((index, item))
    usable.sort(key=lambda pair: (-PRIORITY.get(pair[1].source_type, 0), pair[0]))
    if not usable:
        return []
    first = usable[0][1]
    for _, item in usable[1:]:
        if family(item.source_type) != family(first.source_type):
            return [first, item]
    return [item for _, item in usable[:2]]


def anchors(evidence: list[EvidenceItem]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in evidence:
        if not item.usable_for_personalization:
            continue
        for key in ("repo", "show", "talk"):
            value = item.metadata.get(key, "").strip()
            if len(value) < 3:
                continue
            marker = value.casefold()
            if marker in seen:
                continue
            seen.add(marker)
            found.append(value)
    return found


def build_claims(evidence: list[EvidenceItem]) -> list[Claim]:
    claims: list[Claim] = []
    for item in evidence:
        if not item.usable_for_personalization:
            continue
        quote = quotable(item.excerpt)
        if quote is None:
            continue
        claims.append(
            Claim(
                claim_id=f"c{len(claims) + 1}",
                text=f'The {source_label(item)} says: "{quote}"',
                evidence_id=item.evidence_id,
                source_url=item.url,
                supporting_excerpt=quote,
                confidence=0.95,
                source_type=item.source_type,
            )
        )
    return claims


def filter_claims(claims: list[Claim], evidence: list[EvidenceItem]) -> list[Claim]:
    by_id = {item.evidence_id: item for item in evidence if item.evidence_id}
    kept: list[Claim] = []
    for claim in claims:
        item = by_id.get(claim.evidence_id)
        if item is None:
            item = next((row for row in evidence if row.url == claim.source_url), None)
        if item is None or not item.usable_for_personalization:
            continue
        if not is_verbatim(claim.supporting_excerpt, item):
            continue
        kept.append(
            claim.model_copy(
                update={
                    "evidence_id": item.evidence_id,
                    "source_url": item.url,
                    "source_type": item.source_type,
                }
            )
        )
    for index, claim in enumerate(kept, start=1):
        kept[index - 1] = claim.model_copy(update={"claim_id": f"c{index}"})
    return kept
