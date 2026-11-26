"""Hand-rolled pipeline.

The graph is fixed: enrich, gather, extract, draft, critique, and, if critique
fails once, draft and critique again, then output. LangGraph fits a loop where
the model picks tools. This job does not. The value is an audit trail of typed
artifacts and a hard stop when a sentence is not in the evidence. A library that
can cycle until a model is satisfied would make the offline gate harder to trust.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from fieldnote.brief import render_brief
from fieldnote.compliance import ComplianceError
from fieldnote.config import Settings
from fieldnote.copy import DISCLAIMER
from fieldnote.drafting import render_email
from fieldnote.evals import evaluate_draft
from fieldnote.grounding import build_claims, filter_claims, quotable, select_pair
from fieldnote.http import Fetcher, FetchError
from fieldnote.llm import (
    LLMClient,
    LLMError,
    build_llm,
    claims_from_payload,
    draft_messages,
    email_from_payload,
    extract_messages,
    parse_json_object,
)
from fieldnote.models import (
    Claim,
    DraftEvaluation,
    EmailDraft,
    EvidenceItem,
    PipelineResult,
    ProspectInput,
    StageRecord,
    UsageRecord,
)
from fieldnote.sources.apollo import gather_apollo
from fieldnote.sources.clay import apply_clay_overlay
from fieldnote.sources.github import gather_github
from fieldnote.sources.podcasts import gather_podcasts
from fieldnote.sources.youtube import gather_youtube


def estimate_tokens(chars: int) -> int:
    if chars <= 0:
        return 0
    return max(1, round(chars / 4))


@dataclass
class State:
    prospect: ProspectInput
    evidence: list[EvidenceItem] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    draft: EmailDraft | None = None
    evaluation: DraftEvaluation | None = None
    flags: list[str] = field(default_factory=list)
    stages: list[StageRecord] = field(default_factory=list)
    prompt_chars: int = 0
    completion_chars: int = 0
    llm_calls: int = 0
    needs_revision: bool = False
    force_template: bool = False
    repaired: bool = False
    result: PipelineResult | None = None
    started: float = field(default_factory=time.perf_counter)


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        fetcher: Fetcher,
        llm: LLMClient | None = None,
    ) -> None:
        self.settings = settings
        self.fetcher = fetcher
        self.llm = llm if llm is not None else build_llm(settings)

    def run(self, prospect: ProspectInput) -> PipelineResult:
        state = State(prospect=prospect)
        if self.settings.llm_provider != "mock" and self.llm is None:
            _flag(state, "llm_unavailable")
        self._stage(state, "enrich", self.enrich)
        self._stage(state, "gather", self.gather)
        self._stage(state, "extract", self.extract)
        self._stage(state, "draft", self.draft)
        self._stage(state, "critique", self.critique)
        if state.needs_revision:
            self._stage(state, "draft", self.draft)
            self._stage(state, "critique", self.critique)
        self._stage(state, "output", self.output)
        if state.result is None:
            raise RuntimeError("pipeline finished without a result")
        state.result = state.result.model_copy(update={"stages": list(state.stages)})
        return state.result

    def enrich(self, state: State) -> None:
        if state.prospect.synthetic:
            _flag(state, "synthetic_fixture")
        prospect, flags = apply_clay_overlay(state.prospect, self.settings)
        state.prospect = prospect
        for flag in flags:
            _flag(state, flag)

    def gather(self, state: State) -> None:
        items: list[EvidenceItem] = []
        collectors = (
            lambda: gather_github(state.prospect.github_login, self.fetcher, self.settings),
            lambda: gather_podcasts(
                state.prospect.podcast_rss_urls,
                state.prospect.full_name,
                self.fetcher,
                self.settings,
            ),
            lambda: gather_youtube(state.prospect.youtube_video_ids, self.fetcher, self.settings),
            lambda: gather_apollo(state.prospect, self.fetcher, self.settings),
        )
        for collect in collectors:
            try:
                found, flags = collect()
            except (FetchError, ComplianceError) as exc:
                _flag(state, f"gather_error:{type(exc).__name__}")
                continue
            items.extend(found)
            for flag in flags:
                _flag(state, flag)
        state.evidence = [
            item.model_copy(update={"evidence_id": f"ev-{state.prospect.prospect_id}-{index:02d}"})
            for index, item in enumerate(items, start=1)
        ]

    def extract(self, state: State) -> None:
        system, user = extract_messages(state.prospect, state.evidence)
        state.prompt_chars += len(system) + len(user)
        deterministic = build_claims(state.evidence)
        proposed: list[Claim] | None = None
        usable = any(quotable(item.excerpt) for item in state.evidence if item.usable_for_personalization)
        if self.llm is not None and usable and not state.force_template:
            raw = self._complete("extract", system, user, state)
            if raw:
                try:
                    proposed = filter_claims(claims_from_payload(parse_json_object(raw)), state.evidence)
                except ValueError:
                    proposed = []
                if not proposed:
                    _flag(state, "llm_claims_unusable")
                elif len(proposed) < len(deterministic):
                    _flag(state, "llm_claims_filtered")
        state.claims = _merge_claims(deterministic, proposed or [])
        if proposed is None:
            state.completion_chars += len(json.dumps([claim.model_dump() for claim in state.claims]))

    def draft(self, state: State) -> None:
        system, user = draft_messages(state.prospect, state.claims, self.settings)
        state.prompt_chars += len(system) + len(user)
        thin = not select_pair(state.evidence)
        if thin or self.llm is None or state.force_template:
            state.draft = render_email(state.prospect, state.evidence, state.claims, self.settings)
            state.completion_chars += len(state.draft.body)
            return
        raw = self._complete("draft", system, user, state)
        if not raw:
            _flag(state, "llm_draft_unusable")
            state.draft = render_email(state.prospect, state.evidence, state.claims, self.settings)
            return
        try:
            state.draft = email_from_payload(parse_json_object(raw), self.settings)
        except ValueError:
            _flag(state, "llm_draft_unusable")
            state.draft = render_email(state.prospect, state.evidence, state.claims, self.settings)

    def critique(self, state: State) -> None:
        if state.draft is None:
            raise RuntimeError("critique ran before draft")
        state.evaluation = evaluate_draft(state.draft, state.claims, state.evidence)
        if state.evaluation.passed:
            state.needs_revision = False
            return
        if not state.repaired:
            state.repaired = True
            state.force_template = True
            state.needs_revision = True
            _flag(state, "revised_by_critique")
            return
        state.needs_revision = False
        _flag(state, "critique_failed")

    def output(self, state: State) -> None:
        if state.draft is None or state.evaluation is None:
            raise RuntimeError("output ran before critique")
        if state.draft.fallback_used:
            _flag(state, "thin_evidence")
            _flag(state, "fallback_angle")
        provider = self.settings.llm_provider if state.llm_calls else "mock"
        state.result = PipelineResult(
            prospect=state.prospect,
            evidence=state.evidence,
            claims=state.claims,
            draft=state.draft,
            evaluation=state.evaluation,
            brief_markdown=render_brief(
                state.prospect,
                state.evidence,
                state.claims,
                state.draft,
                state.flags,
            ),
            flags=list(state.flags),
            stages=list(state.stages),
            usage=UsageRecord(
                provider=provider,
                llm_calls=state.llm_calls,
                prompt_chars=state.prompt_chars,
                completion_chars=state.completion_chars,
                estimated_input_tokens=estimate_tokens(state.prompt_chars),
                estimated_output_tokens=estimate_tokens(state.completion_chars),
                measured_cost_usd=0.0,
            ),
            latency_ms=(time.perf_counter() - state.started) * 1000,
            disclaimer=DISCLAIMER,
            clay_record_id=state.prospect.clay_record_id,
        )

    def _complete(self, stage: str, system: str, user: str, state: State) -> str | None:
        if self.llm is None:
            return None
        try:
            raw = self.llm.complete(stage=stage, system=system, user=user)
        except LLMError:
            _flag(state, "llm_unavailable")
            return None
        state.llm_calls += 1
        state.completion_chars += len(raw)
        return raw

    def _stage(self, state: State, name: str, fn: Callable[[State], None]) -> None:
        started = time.perf_counter()
        fn(state)
        elapsed = (time.perf_counter() - started) * 1000
        note = ""
        if name == "gather":
            note = f"{len(state.evidence)} evidence items"
        elif name == "extract":
            note = f"{len(state.claims)} grounded claims"
        elif name == "critique" and state.evaluation is not None:
            note = f"overall={state.evaluation.overall}"
        state.stages.append(StageRecord(stage=name, elapsed_ms=round(elapsed, 3), note=note))


def _merge_claims(deterministic: list[Claim], proposed: list[Claim]) -> list[Claim]:
    by_evidence = {claim.evidence_id: claim for claim in proposed if claim.supporting_excerpt and claim.supporting_excerpt in claim.text}
    merged: list[Claim] = []
    for index, claim in enumerate(deterministic, start=1):
        replacement = by_evidence.get(claim.evidence_id)
        if replacement is None:
            merged.append(claim.model_copy(update={"claim_id": f"c{index}"}))
            continue
        merged.append(
            claim.model_copy(
                update={
                    "claim_id": f"c{index}",
                    "text": replacement.text,
                    "confidence": replacement.confidence,
                }
            )
        )
    return merged


def _flag(state: State, flag: str) -> None:
    if flag not in state.flags:
        state.flags.append(flag)
