"""Typed contracts for the research pipeline.

The pipeline never passes bare dicts between stages. If a field is not on one of
these models, a later stage is not allowed to depend on it.
"""

from typing import Literal

from pydantic import BaseModel, Field

SourceType = Literal[
    "github_profile",
    "github_repo",
    "github_readme",
    "github_commit",
    "podcast_transcript",
    "podcast_shownotes",
    "youtube_caption",
    "youtube_caption_unavailable",
    "apollo_enrichment",
]


class ProspectInput(BaseModel):
    """A person the operator asked us to research.

    `synthetic` must be true for committed fixtures. Real runs supplied by an
    operator set it false and still cannot invent facts.
    """

    prospect_id: str
    full_name: str
    email: str | None = None
    title: str | None = None
    company: str | None = None
    company_domain: str | None = None
    github_login: str | None = None
    podcast_rss_urls: list[str] = Field(default_factory=list)
    youtube_video_ids: list[str] = Field(default_factory=list)
    synthetic: bool = False
    consent_basis: str = "customer_supplied_public_identifiers"
    clay_record_id: str | None = None


class EvidenceItem(BaseModel):
    evidence_id: str = ""
    source_type: SourceType
    url: str
    title: str
    excerpt: str
    retrieved_at: str
    usable_for_personalization: bool = True
    metadata: dict[str, str] = Field(default_factory=dict)


class Claim(BaseModel):
    claim_id: str
    text: str
    evidence_id: str
    source_url: str
    supporting_excerpt: str
    confidence: float = 0.0
    source_type: str


class EmailDraft(BaseModel):
    subject: str
    body: str
    cited_claim_ids: list[str] = Field(default_factory=list)
    thin_evidence: bool = False
    fallback_used: bool = False
    unsubscribe_line: str


class CheckResult(BaseModel):
    name: str
    score: float
    passed: bool
    detail: str


class DraftEvaluation(BaseModel):
    checks: list[CheckResult]
    overall: float
    passed: bool


class StageRecord(BaseModel):
    stage: str
    elapsed_ms: float
    note: str = ""


class UsageRecord(BaseModel):
    provider: str
    llm_calls: int
    prompt_chars: int
    completion_chars: int
    estimated_input_tokens: int
    estimated_output_tokens: int
    measured_cost_usd: float


class PipelineResult(BaseModel):
    prospect: ProspectInput
    evidence: list[EvidenceItem]
    claims: list[Claim]
    draft: EmailDraft
    evaluation: DraftEvaluation
    brief_markdown: str
    flags: list[str]
    stages: list[StageRecord]
    usage: UsageRecord
    latency_ms: float
    disclaimer: str
    clay_record_id: str | None = None
