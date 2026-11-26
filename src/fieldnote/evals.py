"""Deterministic checks.

These are not an LLM judge. Citation coverage, verbatim quotes, length, a spam
list, and a specificity ratio either hold on the text or they do not. That is
what makes the offline gate stable in CI.
"""

import re

from fieldnote.copy import SPAM_PHRASES, THIN_PHRASE
from fieldnote.grounding import anchors, is_verbatim
from fieldnote.models import CheckResult, Claim, DraftEvaluation, EmailDraft, EvidenceItem

WEIGHTS = {
    "citation_coverage": 0.25,
    "hallucination": 0.30,
    "length": 0.10,
    "spam": 0.15,
    "specificity": 0.20,
}

QUOTE_RE = re.compile(r'"([^"]{20,})"')
CITE_RE = re.compile(r"\[(\d+)\]")
SOURCE_LINE_RE = re.compile(r"^\[(\d+)\]\s+(https?://\S+)\s*$", re.MULTILINE)
MIN_WORDS = 60
MAX_WORDS = 160


def evaluate_draft(
    draft: EmailDraft,
    claims: list[Claim],
    evidence: list[EvidenceItem],
) -> DraftEvaluation:
    checks = [
        check_citation_coverage(draft, evidence),
        check_hallucination(draft, claims, evidence),
        check_length(draft),
        check_spam(draft),
        check_specificity(draft, evidence),
    ]
    overall = round(sum(WEIGHTS[item.name] * item.score for item in checks), 4)
    return DraftEvaluation(checks=checks, overall=overall, passed=all(item.passed for item in checks))


def check_citation_coverage(draft: EmailDraft, evidence: list[EvidenceItem]) -> CheckResult:
    pitch = pitch_text(draft.body, draft.unsubscribe_line)
    anchor_list = anchors(evidence)
    if draft.fallback_used:
        leaked = [anchor for anchor in anchor_list if anchor.casefold() in pitch.casefold()]
        quoted = QUOTE_RE.findall(pitch)
        if leaked or quoted or THIN_PHRASE not in draft.body.casefold():
            return _check(
                "citation_coverage",
                0.0,
                "fallback email must say evidence is thin and must not quote a source",
            )
        return _check("citation_coverage", 1.0, "fallback has no personalization claim to cite")
    missing: list[str] = []
    for sentence in split_sentences(pitch):
        needs = bool(QUOTE_RE.search(sentence)) or any(anchor.casefold() in sentence.casefold() for anchor in anchor_list)
        if needs and not CITE_RE.search(sentence):
            missing.append(sentence[:90])
    if missing or not CITE_RE.search(pitch):
        return _check("citation_coverage", 0.0, "uncited personalization: " + " | ".join(missing))
    return _check("citation_coverage", 1.0, "every specific sentence has a marker")


def check_hallucination(
    draft: EmailDraft,
    claims: list[Claim],
    evidence: list[EvidenceItem],
) -> CheckResult:
    by_id = {item.evidence_id: item for item in evidence}
    for claim in claims:
        item = by_id.get(claim.evidence_id)
        if item is None or claim.source_url != item.url or not is_verbatim(claim.supporting_excerpt, item):
            return _check("hallucination", 0.0, f"ungrounded claim {claim.claim_id}")
    sources = {number: url for number, url in SOURCE_LINE_RE.findall(draft.body)}
    evidence_urls = {item.url for item in evidence}
    for url in sources.values():
        if url not in evidence_urls:
            return _check("hallucination", 0.0, f"citation URL is not in evidence: {url}")
    pitch = pitch_text(draft.body, draft.unsubscribe_line)
    for sentence in split_sentences(pitch):
        numbers = CITE_RE.findall(sentence)
        for quote in QUOTE_RE.findall(sentence):
            if not any(_quote_backed(quote, number, sources, evidence) for number in numbers):
                return _check("hallucination", 0.0, "quote is not in the cited source")
        for number in numbers:
            if number not in sources:
                return _check("hallucination", 0.0, f"missing source line [{number}]")
    return _check("hallucination", 1.0, "quotes and claim excerpts match evidence verbatim")


def check_length(draft: EmailDraft) -> CheckResult:
    count = pitch_word_count(draft.body, draft.unsubscribe_line)
    subject_ok = 8 <= len(draft.subject.strip()) <= 80 and "\n" not in draft.subject
    unsubscribe_ok = draft.unsubscribe_line in draft.body
    words_ok = MIN_WORDS <= count <= MAX_WORDS
    if subject_ok and unsubscribe_ok and words_ok:
        return _check("length", 1.0, f"pitch_words={count} subject_chars={len(draft.subject)}")
    return _check(
        "length",
        0.0,
        f"pitch_words={count} subject_ok={subject_ok} unsubscribe_ok={unsubscribe_ok}",
    )


def check_spam(draft: EmailDraft) -> CheckResult:
    found = spam_hit(f"{draft.subject}\n{draft.body}")
    if found:
        return _check("spam", 0.0, f"spam phrase: {found}")
    return _check("spam", 1.0, "no blocked phrase")


def check_specificity(draft: EmailDraft, evidence: list[EvidenceItem]) -> CheckResult:
    anchor_list = anchors(evidence)
    pitch = pitch_text(draft.body, draft.unsubscribe_line)
    if draft.fallback_used:
        leaked = [anchor for anchor in anchor_list if anchor.casefold() in pitch.casefold()]
        if leaked or QUOTE_RE.findall(pitch) or THIN_PHRASE not in draft.body.casefold():
            return _check("specificity", 0.0, "fallback leaked a specific anchor or quote")
        return _check("specificity", 1.0, "fallback stayed general")
    if not anchor_list:
        return _check("specificity", 0.0, "no evidence anchor to personalize from")
    hits = [anchor for anchor in anchor_list if anchor.casefold() in pitch.casefold()]
    needed = min(2, len(anchor_list))
    score = min(1.0, len(hits) / needed)
    detail = f"hits={len(hits)}/{needed} of {anchor_list}"
    return CheckResult(
        name="specificity",
        score=round(score, 4),
        passed=score >= 0.999,
        detail=detail,
    )


def pitch_text(body: str, unsubscribe: str) -> str:
    lines = [line for line in body.splitlines() if not line.startswith("Fixture notice:")]
    text = "\n".join(lines)
    text = text.split("\nSources:", 1)[0]
    if unsubscribe and unsubscribe in text:
        text = text.split(unsubscribe, 1)[0]
    return text.strip()


def pitch_word_count(body: str, unsubscribe: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", pitch_text(body, unsubscribe)))


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def spam_hit(text: str) -> str | None:
    hay = text.casefold()
    for phrase in SPAM_PHRASES:
        if " " in phrase:
            if phrase in hay:
                return phrase
            continue
        if re.search(rf"\b{re.escape(phrase)}\b", hay):
            return phrase
    return None


def _quote_backed(
    quote: str,
    number: str,
    sources: dict[str, str],
    evidence: list[EvidenceItem],
) -> bool:
    url = sources.get(number)
    if not url:
        return False
    needle = re.sub(r"\s+", " ", quote).strip()
    for item in evidence:
        if item.url != url:
            continue
        if needle in re.sub(r"\s+", " ", item.excerpt):
            return True
    return False


def _check(name: str, score: float, detail: str) -> CheckResult:
    return CheckResult(name=name, score=score, passed=score >= 0.999, detail=detail)
