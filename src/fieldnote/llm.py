"""LLM providers.

Mock mode does not call a provider. The pipeline still builds the same prompts so
token counts in the demo are counts of the text that would have been sent. Live
providers are thin HTTP clients: OpenAI, Anthropic, and an OpenAI-compatible local
server such as Ollama. Keys stay in headers.
"""

import json
import re
from typing import Protocol

import httpx

from fieldnote.config import Settings
from fieldnote.models import Claim, EmailDraft, EvidenceItem, ProspectInput

EXTRACT_SYSTEM = """You extract factual claims about a prospect for a sales research brief.
Rules:
- Use only the evidence objects in the user message.
- supporting_excerpt must be a verbatim substring of that evidence excerpt, at least 40 characters.
- source_url and evidence_id must be copied from the same evidence object.
- Do not infer intent, feelings, budget, or private facts.
- If nothing in the evidence supports a specific claim, return {"claims": []}.
Return a JSON object with a claims array. Each claim has text, evidence_id, source_url, supporting_excerpt, confidence, and source_type.
"""

DRAFT_SYSTEM = """You write one cold email from the sender to the prospect.
Rules:
- Every sentence that states a fact about the prospect must end with a citation marker like [1].
- The quote you mark must be a verbatim supporting_excerpt from the claims.
- Do not state any prospect fact that is not in the claims.
- If the claims list is empty, set fallback_used and thin_evidence to true and do not mention a project, repo, talk, or quote.
- Include the unsubscribe line exactly as given.
- Keep the pitch between 60 and 160 words before the sources block.
- Do not use spam phrases.
Return a JSON object with subject, body, cited_claim_ids, fallback_used, and thin_evidence.
The body must end with a Sources block of lines like [1] https://example.com/source when it cites claims.
"""


class LLMError(Exception):
    pass


class LLMClient(Protocol):
    def complete(self, *, stage: str, system: str, user: str) -> str: ...


def extract_messages(
    prospect: ProspectInput,
    evidence: list[EvidenceItem],
) -> tuple[str, str]:
    payload = {
        "prospect": _public_prospect(prospect),
        "evidence": [item.model_dump() for item in evidence if item.usable_for_personalization],
    }
    return EXTRACT_SYSTEM, json.dumps(payload, indent=2)


def draft_messages(
    prospect: ProspectInput,
    claims: list[Claim],
    settings: Settings,
) -> tuple[str, str]:
    payload = {
        "prospect": _public_prospect(prospect),
        "sender": {
            "name": settings.sender_name,
            "title": settings.sender_title,
            "company": settings.sender_company,
            "bridge": settings.sender_bridge,
        },
        "unsubscribe_line": settings.unsubscribe_line,
        "claims": [claim.model_dump() for claim in claims],
        "thin_evidence": len(claims) == 0,
    }
    return DRAFT_SYSTEM, json.dumps(payload, indent=2)


def claims_from_payload(payload: dict[str, object]) -> list[Claim]:
    raw_claims = payload.get("claims")
    if not isinstance(raw_claims, list):
        raise ValueError("claims must be a list")
    claims: list[Claim] = []
    for raw in raw_claims:
        if not isinstance(raw, dict):
            continue
        claims.append(
            Claim(
                claim_id="pending",
                text=str(raw.get("text") or ""),
                evidence_id=str(raw.get("evidence_id") or ""),
                source_url=str(raw.get("source_url") or ""),
                supporting_excerpt=str(raw.get("supporting_excerpt") or ""),
                confidence=float(raw.get("confidence") or 0),
                source_type=str(raw.get("source_type") or "github_readme"),
            )
        )
    return claims


def email_from_payload(payload: dict[str, object], settings: Settings) -> EmailDraft:
    subject = str(payload.get("subject") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not subject or not body:
        raise ValueError("draft is missing subject or body")
    if settings.unsubscribe_line not in body:
        body = f"{body.rstrip()}\n\n{settings.unsubscribe_line}\n"
    elif not body.endswith("\n"):
        body = body + "\n"
    cited = payload.get("cited_claim_ids")
    if not isinstance(cited, list):
        cited = []
    fallback = bool(payload.get("fallback_used"))
    thin = bool(payload.get("thin_evidence")) or fallback
    return EmailDraft(
        subject=subject[:80],
        body=body,
        cited_claim_ids=[str(item) for item in cited],
        thin_evidence=thin,
        fallback_used=fallback,
        unsubscribe_line=settings.unsubscribe_line,
    )


def parse_json_object(text: str) -> dict[str, object]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("model JSON must be an object")
    return data


def build_llm(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "mock":
        return None
    if settings.llm_provider == "openai":
        if not settings.openai_api_key:
            return None
        return OpenAIProvider(settings)
    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            return None
        return AnthropicProvider(settings)
    if settings.llm_provider == "ollama":
        return OllamaProvider(settings)
    raise LLMError(f"unknown FIELDNOTE_LLM_PROVIDER {settings.llm_provider}")


class OpenAIProvider:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        if not settings.openai_api_key:
            raise LLMError("missing OpenAI API key")
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.http_timeout_seconds)

    def complete(self, *, stage: str, system: str, user: str) -> str:
        del stage
        try:
            response = self.client.post(
                f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.settings.openai_model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
        except httpx.HTTPError as exc:
            raise LLMError("openai request failed") from exc
        if response.status_code != 200:
            raise LLMError(f"openai status {response.status_code}")
        try:
            return str(response.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("openai response missing content") from exc


class AnthropicProvider:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        if not settings.anthropic_api_key:
            raise LLMError("missing Anthropic API key")
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.http_timeout_seconds)

    def complete(self, *, stage: str, system: str, user: str) -> str:
        del stage
        try:
            response = self.client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.settings.anthropic_api_key or "",
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.settings.anthropic_model,
                    "max_tokens": 1500,
                    "temperature": 0,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
        except httpx.HTTPError as exc:
            raise LLMError("anthropic request failed") from exc
        if response.status_code != 200:
            raise LLMError(f"anthropic status {response.status_code}")
        try:
            return str(response.json()["content"][0]["text"])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("anthropic response missing content") from exc


class OllamaProvider:
    """Local OpenAI-compatible chat endpoint. Ollama also accepts /api/chat."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.http_timeout_seconds)

    def complete(self, *, stage: str, system: str, user: str) -> str:
        del stage
        try:
            response = self.client.post(
                f"{self.settings.ollama_base_url.rstrip('/')}/api/chat",
                json={
                    "model": self.settings.ollama_model,
                    "stream": False,
                    "format": "json",
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
        except httpx.HTTPError as exc:
            raise LLMError("ollama request failed") from exc
        if response.status_code != 200:
            raise LLMError(f"ollama status {response.status_code}")
        try:
            return str(response.json()["message"]["content"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("ollama response missing content") from exc


def _public_prospect(prospect: ProspectInput) -> dict[str, object]:
    data = prospect.model_dump()
    data.pop("email", None)
    return data
