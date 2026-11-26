"""End-to-end checks against the fictional fixture set."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldnote.api import create_app
from fieldnote.catalog import load_prospect
from fieldnote.config import Settings
from fieldnote.http import make_fetcher
from fieldnote.llm import LLMError
from fieldnote.pipeline import Pipeline
from fieldnote.present import to_public_dict
from fieldnote.service import research_prospect, run_scorecard


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        data_mode="mock",
        llm_provider="mock",
        cache_dir=tmp_path / "cache",
    )


def _check(result, name: str):
    return next(item for item in result.evaluation.checks if item.name == name)


def test_rich_fixtures_are_specific_and_cited(settings: Settings) -> None:
    avery = research_prospect(load_prospect(settings, "avery-chen"), settings)
    priya = research_prospect(load_prospect(settings, "priya-nair"), settings)
    sam = research_prospect(load_prospect(settings, "sam-okonkwo"), settings)
    remy = research_prospect(load_prospect(settings, "remy-cho"), settings)

    assert avery.evaluation.passed, avery.evaluation.model_dump()
    assert "tracewindow keeps the one trace" in avery.draft.body
    assert "incident review still starts" in avery.draft.body
    assert "shiftnote" not in avery.draft.body.casefold()
    assert "https://fixtures.fieldnote.invalid/transcripts/ship-notes-42.txt" in avery.draft.body
    assert "CANARY_OTHER_EPISODE_DO_NOT_CITE" not in avery.draft.body
    assert "fix typo" not in " ".join(claim.supporting_excerpt for claim in avery.claims)
    assert any(claim.source_type == "github_commit" for claim in avery.claims)

    assert priya.evaluation.passed, priya.evaluation.model_dump()
    assert "ledger-replay" in priya.draft.body
    assert "oncall-handoff" in priya.draft.body or "handoff note" in priya.draft.body
    assert priya.draft.fallback_used is False

    assert sam.evaluation.passed, sam.evaluation.model_dump()
    assert "Write the error first" in sam.draft.body
    assert "docs page that ranks" in sam.draft.body

    assert remy.evaluation.passed, remy.evaluation.model_dump()
    assert len(remy.draft.cited_claim_ids) == 2
    assert "quiet-retries" in remy.draft.body
    assert "retry that finally worked" in remy.draft.body
    assert "clay_fields_applied" in remy.flags
    assert remy.clay_record_id == "clay-fixture-remy"

    for result in (avery, priya, sam, remy):
        assert result.draft.fallback_used is False
        assert "unsubscribe" in result.draft.body
        assert result.draft.body.startswith("Fixture notice:")
        assert result.prospect.email not in result.draft.body
        assert result.prospect.email not in result.brief_markdown
        assert [stage.stage for stage in result.stages] == [
            "enrich",
            "gather",
            "extract",
            "draft",
            "critique",
            "output",
        ]


def test_thin_evidence_refuses_to_invent(settings: Settings) -> None:
    jordan = research_prospect(load_prospect(settings, "jordan-hale"), settings)
    assert jordan.draft.fallback_used
    assert jordan.draft.thin_evidence
    assert "enough public sources to personalize" in jordan.draft.body
    assert "Hale Commercial" in jordan.draft.body
    assert "tracewindow" not in jordan.draft.body
    assert jordan.evaluation.passed, jordan.evaluation.model_dump()
    assert _check(jordan, "hallucination").passed


def test_robots_block_keeps_the_private_transcript_out(settings: Settings) -> None:
    seen: list[str] = []
    fetcher = make_fetcher(settings)
    original = fetcher.get

    def spy(url: str, **kwargs):
        seen.append(url)
        return original(url, **kwargs)

    fetcher.get = spy  # type: ignore[method-assign]
    result = Pipeline(settings, fetcher).run(load_prospect(settings, "casey-liu"))
    blob = json.dumps(to_public_dict(result))
    assert "CANARY_PRIVATE_TRANSCRIPT_DO_NOT_LEAK" not in blob
    assert "swordfish" not in blob
    assert "transcript_blocked_by_robots" in result.flags
    assert result.draft.fallback_used
    assert result.evaluation.passed, result.evaluation.model_dump()
    assert not any("private-transcript" in url for url in seen)


def test_apollo_email_is_not_evidence(settings: Settings) -> None:
    result = research_prospect(load_prospect(settings, "avery-chen"), settings)
    blob = json.dumps(to_public_dict(result))
    assert "should-be-stripped@example.com" not in blob
    assert "+1-555-0100" not in blob
    assert "avery.chen@example.com" not in blob
    apollo = next(item for item in result.evidence if item.source_type == "apollo_enrichment")
    assert apollo.usable_for_personalization is False
    assert "Staff Engineer" in apollo.excerpt
    assert "apollo_mocked" in result.flags
    assert "clay_mocked" in result.flags


def test_unknown_login_falls_back_without_inventing(settings: Settings) -> None:
    from fieldnote.models import ProspectInput

    prospect = ProspectInput(
        prospect_id="nobody",
        full_name="Nobody Here",
        company="Blank Co",
        github_login="not-in-the-fixture-set",
        synthetic=True,
        consent_basis="fictional_fixture",
    )
    result = research_prospect(prospect, settings)
    assert "github_not_found" in result.flags
    assert result.draft.fallback_used
    assert "not-in-the-fixture-set" not in result.draft.body


def test_blocked_social_host_is_not_fetched(settings: Settings) -> None:
    prospect = load_prospect(settings, "jordan-hale").model_copy(update={"podcast_rss_urls": ["https://www.linkedin.com/in/jordan"]})
    result = research_prospect(prospect, settings)
    assert "blocked_host" in result.flags
    assert "linkedin.com" not in result.draft.body


class _BadModel:
    def complete(self, *, stage: str, system: str, user: str) -> str:
        del system, user
        if stage == "extract":
            return json.dumps(
                {
                    "claims": [
                        {
                            "text": "They promised to buy the product",
                            "evidence_id": "missing",
                            "source_url": "https://evil.example/nope",
                            "supporting_excerpt": "we will roll Harborline out to every cluster next month",
                            "confidence": 0.1,
                            "source_type": "github_readme",
                        }
                    ]
                }
            )
        if stage == "draft":
            return json.dumps(
                {
                    "subject": "You won a prize",
                    "body": (
                        "Avery — You promised "
                        '"we will roll Harborline out to every cluster next month" [1].\n\n'
                        "Sources:\n[1] https://evil.example/nope\n"
                    ),
                    "cited_claim_ids": [],
                    "fallback_used": False,
                    "thin_evidence": False,
                }
            )
        raise LLMError("unexpected stage")


def test_critique_replaces_an_ungrounded_model_draft(settings: Settings) -> None:
    prospect = load_prospect(settings, "avery-chen")
    result = Pipeline(settings, make_fetcher(settings), llm=_BadModel()).run(prospect)
    assert "revised_by_critique" in result.flags
    assert "llm_claims_unusable" in result.flags
    assert result.evaluation.passed, result.evaluation.model_dump()
    assert "every cluster" not in result.draft.body
    assert "evil.example" not in result.draft.body
    assert "tracewindow keeps the one trace" in result.draft.body


def test_scorecard_gate(settings: Settings) -> None:
    card, _results = run_scorecard(settings)
    assert card.planted_hallucination_caught
    assert card.gate_passed, card.failures
    assert card.mean_overall >= 0.85
    assert card.mean_measured_cost_usd == 0
    assert card.mean_estimated_input_tokens > 0


def test_clay_http_contract_omits_email(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["data_mode"] == "mock"
    fixtures = client.get("/v1/fixtures")
    assert fixtures.status_code == 200
    assert all(row["synthetic"] for row in fixtures.json()["fixtures"])
    assert "example.com" not in fixtures.text

    response = client.post(
        "/v1/research",
        json={
            "prospect_id": "avery-chen",
            "full_name": "Avery Chen",
            "email": "avery.chen@example.com",
            "title": "Staff Engineer",
            "company": "Northwind Platform",
            "company_domain": "northwind-platform.example",
            "github_login": "averychen-labs",
            "podcast_rss_urls": ["https://fixtures.fieldnote.invalid/feeds/ship-notes.xml"],
            "synthetic": True,
            "consent_basis": "fictional_fixture",
            "unexpected_clay_column": "ignored",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True
    assert body["email_subject"]
    assert body["email_body"]
    assert body["brief_markdown"]
    assert body["citations"]
    assert body["eval"]["passed"] is True
    assert "avery.chen@example.com" not in response.text
    assert "unsubscribe" in body["email_body"]

    webhook = client.post(
        "/v1/clay/webhook",
        json=json.loads(Path("examples/clay_webhook.json").read_text(encoding="utf-8")),
    )
    assert webhook.status_code == 200
    assert webhook.json()["prospect_id"] == "avery-chen"
    assert webhook.json()["clay_record_id"] == "clay-webhook-fixture-avery"
    missing = client.post("/v1/clay/webhook", json={"data": {"Company": "Nope"}})
    assert missing.status_code == 422
