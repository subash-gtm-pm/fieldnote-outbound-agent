"""Public response shape for the API, the CSV, and the demo report.

The prospect email is not copied into this payload. The operator already has it.
"""

from fieldnote.models import PipelineResult


def to_public_dict(result: PipelineResult) -> dict[str, object]:
    citations = []
    claims_by_id = {claim.claim_id: claim for claim in result.claims}
    for index, claim_id in enumerate(result.draft.cited_claim_ids, start=1):
        claim = claims_by_id.get(claim_id)
        if claim is None:
            continue
        citations.append(
            {
                "marker": f"[{index}]",
                "claim_id": claim.claim_id,
                "url": claim.source_url,
                "excerpt": claim.supporting_excerpt,
                "source_type": claim.source_type,
            }
        )
    return {
        "prospect_id": result.prospect.prospect_id,
        "full_name": result.prospect.full_name,
        "company": result.prospect.company,
        "title": result.prospect.title,
        "synthetic": result.prospect.synthetic,
        "consent_basis": result.prospect.consent_basis,
        "clay_record_id": result.clay_record_id,
        "thin_evidence": result.draft.thin_evidence,
        "fallback_used": result.draft.fallback_used,
        "flags": result.flags,
        "email_subject": result.draft.subject,
        "email_body": result.draft.body,
        "brief_markdown": result.brief_markdown,
        "citations": citations,
        "claims": [claim.model_dump() for claim in result.claims],
        "evidence": [item.model_dump() for item in result.evidence],
        "eval": result.evaluation.model_dump(),
        "usage": result.usage.model_dump(),
        "latency_ms": round(result.latency_ms, 3),
        "stages": [stage.model_dump() for stage in result.stages],
        "disclaimer": result.disclaimer,
    }


def to_csv_row(result: PipelineResult) -> dict[str, object]:
    public = to_public_dict(result)
    citations = public["citations"]
    urls = [row["url"] for row in citations] if isinstance(citations, list) else []
    flags = public["flags"] if isinstance(public["flags"], list) else []
    evaluation = result.evaluation.overall
    return {
        "prospect_id": public["prospect_id"],
        "synthetic": public["synthetic"],
        "full_name": public["full_name"],
        "company": public["company"] or "",
        "email_subject": public["email_subject"],
        "email_body": public["email_body"],
        "thin_evidence": public["thin_evidence"],
        "fallback_used": public["fallback_used"],
        "flags": "|".join(str(flag) for flag in flags),
        "citation_urls": " ".join(urls),
        "overall_score": evaluation,
        "brief_markdown": public["brief_markdown"],
    }
