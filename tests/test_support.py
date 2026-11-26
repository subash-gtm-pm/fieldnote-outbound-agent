import json
from pathlib import Path

import httpx
import pytest

from fieldnote.catalog import load_csv, load_manifest, load_prospect
from fieldnote.compliance import ComplianceError, validate_public_https_url
from fieldnote.config import Settings
from fieldnote.drafting import render_email
from fieldnote.evals import pitch_word_count
from fieldnote.grounding import build_claims
from fieldnote.http import FileCache, HttpResult, LiveFetcher, RateLimiter
from fieldnote.llm import OpenAIProvider, extract_messages
from fieldnote.models import EvidenceItem, ProspectInput
from fieldnote.redact import redact_text, safe_url
from fieldnote.service import planted_draft
from fieldnote.sources.clay import apply_clay_overlay, prospect_from_clay


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_mode="mock",
        llm_provider="mock",
        cache_dir=tmp_path / "cache",
    )


def test_manifest_is_entirely_fictional(settings: Settings) -> None:
    prospects = load_manifest(settings)
    assert len(prospects) >= 5
    assert {item.prospect_id for item in prospects} >= {
        "avery-chen",
        "priya-nair",
        "sam-okonkwo",
        "remy-cho",
        "jordan-hale",
        "casey-liu",
    }
    for prospect in prospects:
        assert prospect.synthetic
        assert prospect.consent_basis == "fictional_fixture"
        assert prospect.email is not None
        assert prospect.email.endswith("@example.com")


def test_csv_round_trip_matches_manifest(settings: Settings) -> None:
    from_csv = load_csv(Path("examples/prospects.csv"))
    from_manifest = {item.prospect_id: item for item in load_manifest(settings)}
    assert [item.prospect_id for item in from_csv] == list(from_manifest)
    assert from_csv[3].github_login is None  # Remy's login arrives from the Clay fixture.


def test_clay_overlay_fills_only_blank_fields(settings: Settings) -> None:
    prospect = load_prospect(settings, "remy-cho").model_copy(update={"prospect_id": "overlay-sample"})
    updated, flags = apply_clay_overlay(prospect, settings)
    assert updated.github_login == "overlay-login"
    assert "https://fixtures.fieldnote.invalid/feeds/ship-notes.xml" in updated.podcast_rss_urls
    assert "clay_fields_applied" in flags


def test_clay_webhook_envelope() -> None:
    payload = json.loads(Path("examples/clay_webhook.json").read_text(encoding="utf-8"))
    prospect = prospect_from_clay(payload)
    assert prospect.prospect_id == "avery-chen"
    assert prospect.github_login == "averychen-labs"
    assert prospect.clay_record_id == "clay-webhook-fixture-avery"
    assert prospect.synthetic


def test_clay_webhook_requires_a_name() -> None:
    with pytest.raises(ValueError, match="full_name"):
        prospect_from_clay({"data": {"Company": "Northwind Platform"}})


def test_public_url_policy() -> None:
    with pytest.raises(ComplianceError):
        validate_public_https_url("https://www.linkedin.com/in/someone")
    with pytest.raises(ComplianceError):
        validate_public_https_url("http://github.com/octocat")
    with pytest.raises(ComplianceError):
        validate_public_https_url("https://127.0.0.1/secret")
    with pytest.raises(ComplianceError):
        validate_public_https_url("https://user:pass@example.com/feed")
    with pytest.raises(ComplianceError):
        validate_public_https_url("https://example.com:8443/feed")
    validate_public_https_url("https://api.github.com/users/octocat")


def test_redaction() -> None:
    assert redact_text("write avery.chen@example.com now") == "write [redacted-email] now"
    hidden = safe_url("https://www.googleapis.com/youtube/v3/captions?videoId=abc&key=super-secret")
    assert "super-secret" not in hidden
    assert "key=[redacted]" in hidden


def test_rate_limiter_waits_only_when_needed() -> None:
    waits: list[float] = []
    limiter = RateLimiter({"github": 0.2}, sleeper=lambda seconds: waits.append(seconds))
    assert limiter.acquire("github") == 0
    waited = limiter.acquire("github")
    assert waited > 0
    assert waits


def test_cache_round_trip_and_ttl(tmp_path: Path) -> None:
    cache = FileCache(tmp_path, ttl_seconds=10)
    cache.set("GET https://example.com/a", HttpResult(200, "https://example.com/a", b"body"))
    found = cache.get("GET https://example.com/a")
    assert found is not None
    assert found.body == b"body"
    expired = FileCache(tmp_path, ttl_seconds=-1)
    assert expired.get("GET https://example.com/a") is None


def test_live_fetcher_caches_and_strips_key(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.params["key"] == "super-secret"
        return httpx.Response(200, content=b"ok")

    settings = Settings(
        _env_file=None,
        data_mode="live",
        cache_dir=tmp_path,
        github_min_interval_seconds=0,
    )
    fetcher = LiveFetcher(
        settings,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleeper=lambda _seconds: None,
        dns_check=lambda _host: None,
    )
    url = "https://www.googleapis.com/youtube/v3/captions?videoId=abc&key=super-secret"
    first = fetcher.get(url, bucket="youtube")
    second = fetcher.get(url, bucket="youtube")
    assert first.body == second.body == b"ok"
    assert calls["n"] == 1
    stored = list(tmp_path.glob("*.json"))
    assert stored
    assert "super-secret" not in stored[0].read_text(encoding="utf-8")


def test_openai_provider_parses_content_and_hides_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-key"
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"claims": []}'}}]})

    settings = Settings(_env_file=None, llm_provider="openai", openai_api_key="test-key")
    provider = OpenAIProvider(settings, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert provider.complete(stage="extract", system="sys", user="user") == '{"claims": []}'


def test_extract_prompt_omits_email(settings: Settings) -> None:
    prospect = load_prospect(settings, "avery-chen")
    _system, user = extract_messages(prospect, [])
    assert "avery.chen@example.com" not in user
    assert "Avery Chen" in user


def test_pitch_word_counter_ignores_the_fixture_banner() -> None:
    body = "Fixture notice: fictional prospect, do not send.\n\nHello there.\n"
    assert pitch_word_count(body, "unsubscribe line that is absent") == 2


def test_planted_draft_is_a_lie() -> None:
    draft = planted_draft()
    assert "every cluster" in draft.body
    assert draft.fallback_used is False


def test_one_public_source_produces_one_citation(settings: Settings) -> None:
    excerpt = "latch keeps the last successful webhook attempt and drops the retries that failed the same way."
    evidence = [
        EvidenceItem(
            evidence_id="ev-one-01",
            source_type="github_readme",
            url="https://fixtures.fieldnote.invalid/github/solo/latch#readme",
            title="latch README",
            excerpt=excerpt,
            retrieved_at="2026-11-26T00:00:00Z",
            usable_for_personalization=True,
            metadata={"repo": "latch"},
        )
    ]
    prospect = ProspectInput(
        prospect_id="solo",
        full_name="Solo Finch",
        company="Finch Lab",
        synthetic=True,
        consent_basis="fictional_fixture",
    )
    claims = build_claims(evidence)
    draft = render_email(prospect, evidence, claims, settings)
    assert draft.fallback_used is False
    assert draft.cited_claim_ids == ["c1"]
    assert excerpt in draft.body
    assert draft.body.count("[1]") == 2  # sentence marker and sources line
