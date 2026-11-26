"""Clay-shaped HTTP API.

Point a Clay HTTP API enrichment column at `POST /v1/research`. Point a Clay
webhook at `POST /v1/clay/webhook`. Both return the same public JSON object.
"""

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import ConfigDict

from fieldnote import __version__
from fieldnote.catalog import load_manifest
from fieldnote.config import Settings
from fieldnote.copy import DISCLAIMER
from fieldnote.models import ProspectInput
from fieldnote.present import to_public_dict
from fieldnote.service import research_prospect
from fieldnote.sources.clay import prospect_from_clay


class ResearchRequest(ProspectInput):
    model_config = ConfigDict(extra="ignore")


def create_app(settings: Settings | None = None) -> FastAPI:
    active = settings if settings is not None else Settings().force_offline()
    app = FastAPI(
        title="Fieldnote",
        version=__version__,
        summary="Source-cited outbound research for a Clay HTTP API column.",
        description=(
            "Returns a research brief and a cold email. Every personalization claim "
            "cites a source URL. Thin evidence produces a flagged general note instead "
            "of a guessed fact. The default process is the offline fixture mode.\n\n" + DISCLAIMER
        ),
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "data_mode": active.data_mode,
            "llm_provider": active.llm_provider,
            "version": __version__,
        }

    @app.get("/v1/fixtures")
    def fixtures() -> dict[str, object]:
        rows = [
            {
                "prospect_id": prospect.prospect_id,
                "full_name": prospect.full_name,
                "company": prospect.company,
                "title": prospect.title,
                "synthetic": prospect.synthetic,
                "consent_basis": prospect.consent_basis,
            }
            for prospect in load_manifest(active)
        ]
        return {
            "disclaimer": "Every row is a fictional fixture. Do not treat these people as real.",
            "fixtures": rows,
        }

    @app.post("/v1/research")
    def research(body: ResearchRequest) -> dict[str, object]:
        return to_public_dict(research_prospect(body, active))

    @app.post("/v1/clay/webhook")
    def clay_webhook(payload: dict[str, Any]) -> dict[str, object]:
        try:
            prospect = prospect_from_clay(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return to_public_dict(research_prospect(prospect, active))

    return app
