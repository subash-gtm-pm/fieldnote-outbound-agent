"""Run the pipeline, the scorecard, and the mock Clay outbox."""

import json
import math
from pathlib import Path

from pydantic import BaseModel, Field

from fieldnote.catalog import load_manifest
from fieldnote.config import Settings
from fieldnote.copy import UNSUBSCRIBE_LINE
from fieldnote.evals import evaluate_draft
from fieldnote.http import make_fetcher
from fieldnote.models import CheckResult, EmailDraft, PipelineResult, ProspectInput
from fieldnote.pipeline import Pipeline
from fieldnote.present import to_csv_row, to_public_dict


class ProspectScore(BaseModel):
    prospect_id: str
    full_name: str
    synthetic: bool
    overall: float
    passed: bool
    fallback_used: bool
    thin_evidence: bool
    checks: list[CheckResult]
    latency_ms: float
    estimated_input_tokens: int
    measured_cost_usd: float


class Scorecard(BaseModel):
    prospects: list[ProspectScore]
    mean_overall: float
    threshold: float
    gate_passed: bool
    planted_hallucination_caught: bool
    latency_p50_ms: float
    latency_max_ms: float
    mean_estimated_input_tokens: float
    mean_measured_cost_usd: float
    failures: list[str] = Field(default_factory=list)


def research_prospect(prospect: ProspectInput, settings: Settings) -> PipelineResult:
    return Pipeline(settings, make_fetcher(settings)).run(prospect)


def run_scorecard(settings: Settings) -> tuple[Scorecard, list[PipelineResult]]:
    results = [research_prospect(prospect, settings) for prospect in load_manifest(settings)]
    scores = [_score(result) for result in results]
    caught = _planted_hallucination_caught(results, settings)
    mean_overall = _mean([score.overall for score in scores])
    failures: list[str] = []
    for score in scores:
        if not score.passed:
            failures.append(f"{score.prospect_id} failed eval {score.overall}")
        if not score.synthetic:
            failures.append(f"{score.prospect_id} is in the fixture manifest but is not marked synthetic")
    if not caught:
        failures.append("planted hallucination was not caught")
    if mean_overall + 1e-9 < settings.eval_fail_under:
        failures.append(f"mean {mean_overall} is below {settings.eval_fail_under}")
    latencies = [score.latency_ms for score in scores]
    card = Scorecard(
        prospects=scores,
        mean_overall=round(mean_overall, 4),
        threshold=settings.eval_fail_under,
        gate_passed=not failures,
        planted_hallucination_caught=caught,
        latency_p50_ms=round(_percentile(latencies, 0.5), 3),
        latency_max_ms=round(max(latencies) if latencies else 0.0, 3),
        mean_estimated_input_tokens=round(_mean([s.estimated_input_tokens for s in scores]), 2),
        mean_measured_cost_usd=round(_mean([s.measured_cost_usd for s in scores]), 6),
        failures=failures,
    )
    return card, results


def append_clay_outbox(result: PipelineResult, path: Path) -> dict[str, object]:
    public = to_public_dict(result)
    citations = public["citations"]
    record = {
        "mocked": True,
        "prospect_id": public["prospect_id"],
        "clay_record_id": public["clay_record_id"],
        "email_subject": public["email_subject"],
        "flags": public["flags"],
        "citation_urls": [row["url"] for row in citations] if isinstance(citations, list) else [],
        "fallback_used": public["fallback_used"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    return record


def planted_draft(unsubscribe: str = UNSUBSCRIBE_LINE) -> EmailDraft:
    """A deliberate lie. The eval must score hallucination at zero on this text."""
    body = "\n".join(
        [
            "Avery —",
            "",
            'You promised "we will roll Harborline out to every cluster next month" [1].',
            "",
            unsubscribe,
            "",
            "Sources:",
            "[1] https://fixtures.fieldnote.invalid/github/averychen-labs/tracewindow#readme",
        ]
    )
    return EmailDraft(
        subject="A fabricated note",
        body=body + "\n",
        cited_claim_ids=["c1"],
        thin_evidence=False,
        fallback_used=False,
        unsubscribe_line=unsubscribe,
    )


def format_scorecard(card: Scorecard) -> str:
    header = "prospect          fallback  overall  coverage  hallucination  length  spam  specificity"
    lines = [
        "Fieldnote eval scorecard",
        "Offline mock. Every prospect below is a fictional fixture.",
        "",
        header,
    ]
    for score in card.prospects:
        checks = {item.name: item.score for item in score.checks}
        lines.append(
            f"{score.prospect_id:<16}  "
            f"{'yes' if score.fallback_used else 'no':<8}  "
            f"{score.overall:<7.2f}  "
            f"{checks.get('citation_coverage', 0):<8.2f}  "
            f"{checks.get('hallucination', 0):<13.2f}  "
            f"{checks.get('length', 0):<6.2f}  "
            f"{checks.get('spam', 0):<4.2f}  "
            f"{checks.get('specificity', 0):.2f}"
        )
    lines.extend(
        [
            "",
            f"mean_overall: {card.mean_overall:.4f}",
            f"threshold: {card.threshold:.2f}",
            f"gate: {'PASS' if card.gate_passed else 'FAIL'}",
            f"planted_hallucination_caught: {card.planted_hallucination_caught}",
            f"latency_p50_ms: {card.latency_p50_ms:.3f}",
            f"latency_max_ms: {card.latency_max_ms:.3f}",
            f"mean_estimated_input_tokens: {card.mean_estimated_input_tokens:.2f}",
            f"mean_measured_cost_usd: {card.mean_measured_cost_usd:.2f}",
        ]
    )
    if card.failures:
        lines.append("failures:")
        lines.extend(f"- {failure}" for failure in card.failures)
    return "\n".join(lines) + "\n"


def _score(result: PipelineResult) -> ProspectScore:
    return ProspectScore(
        prospect_id=result.prospect.prospect_id,
        full_name=result.prospect.full_name,
        synthetic=result.prospect.synthetic,
        overall=result.evaluation.overall,
        passed=result.evaluation.passed,
        fallback_used=result.draft.fallback_used,
        thin_evidence=result.draft.thin_evidence,
        checks=result.evaluation.checks,
        latency_ms=result.latency_ms,
        estimated_input_tokens=result.usage.estimated_input_tokens,
        measured_cost_usd=result.usage.measured_cost_usd,
    )


def _planted_hallucination_caught(results: list[PipelineResult], settings: Settings) -> bool:
    anchor = next((result for result in results if result.prospect.prospect_id == "avery-chen"), None)
    if anchor is None:
        return False
    evaluation = evaluate_draft(planted_draft(settings.unsubscribe_line), anchor.claims, anchor.evidence)
    hallucination = next(check for check in evaluation.checks if check.name == "hallucination")
    return hallucination.score == 0.0 and not evaluation.passed


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def csv_rows(results: list[PipelineResult]) -> list[dict[str, object]]:
    return [to_csv_row(result) for result in results]
