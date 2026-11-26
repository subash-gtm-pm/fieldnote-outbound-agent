# Data dictionary

All models live in `src/fieldnote/models.py` unless noted. Times are ISO-8601 UTC. Fixture URLs use the reserved host `fixtures.fieldnote.invalid`.

## ProspectInput

| Field | Type | Meaning |
| --- | --- | --- |
| prospect_id | string | Stable id. Fixtures use ids such as `avery-chen`. |
| full_name | string | Name the operator supplied. Used to match podcast episodes. |
| email | string or null | Operator's copy of the address. Not copied into prompts, briefs, or API responses. |
| title | string or null | Title the operator supplied. Not treated as research. |
| company | string or null | Company the operator supplied. The thin-evidence email may name it as supplied context. |
| company_domain | string or null | Used only for Apollo organization enrich, and only if it matches a plain hostname. |
| github_login | string or null | Public GitHub login. Not a profile URL. |
| podcast_rss_urls | list of strings | Public feed URLs. |
| youtube_video_ids | list of strings | Ids the operator asserts belong to this person. 6 to 64 characters, `[A-Za-z0-9_-]`. |
| synthetic | bool | True for fictional fixtures. The email then starts with a do-not-send notice. |
| consent_basis | string | Why this row exists. Fixtures use `fictional_fixture`. Live rows default to `customer_supplied_public_identifiers`. |
| clay_record_id | string or null | Echoed so Clay can join the response to a row. |

## EvidenceItem

| Field | Type | Meaning |
| --- | --- | --- |
| evidence_id | string | `ev-{prospect_id}-{n}`, assigned after gather. |
| source_type | enum | `github_profile`, `github_repo`, `github_readme`, `github_commit`, `podcast_transcript`, `podcast_shownotes`, `youtube_caption`, `youtube_caption_unavailable`, `apollo_enrichment`. |
| url | string | Citation target. Fixture URLs are not live pages. |
| title | string | Short label. |
| excerpt | string | Text the quote must be cut from. README excerpts are capped at 4,000 characters. |
| retrieved_at | string | UTC timestamp of the parse, including in mock mode. |
| usable_for_personalization | bool | False for Apollo and for a YouTube track that was listed but not downloaded. |
| metadata | map of strings | `repo`, `show`, `talk`, `login`, `video_id`, `committed_at`, `title`, `company`, `industry`, `estimated_num_employees`, `mocked`. |

## Claim

| Field | Type | Meaning |
| --- | --- | --- |
| claim_id | string | `c1`, `c2`, … |
| text | string | Sentence that contains the verbatim excerpt. |
| evidence_id | string | Points at one evidence item. |
| source_url | string | Same URL as that evidence item. |
| supporting_excerpt | string | Verbatim substring, 40 to 140 characters, one sentence. |
| confidence | float | 0.95 for the deterministic extractor. A model value is kept only after the excerpt check. |
| source_type | string | Copied from the evidence item. |

## EmailDraft

| Field | Type | Meaning |
| --- | --- | --- |
| subject | string | 8 to 80 characters. |
| body | string | Pitch, unsubscribe line, signature, and `Sources:` block when there are citations. |
| cited_claim_ids | list | Claims actually marked in the email. Empty on the fallback. |
| thin_evidence | bool | No quotable public-work evidence. |
| fallback_used | bool | The general note was used. |
| unsubscribe_line | string | Exact line that must appear in the body. |

## CheckResult and DraftEvaluation

| Field | Meaning |
| --- | --- |
| name | `citation_coverage`, `hallucination`, `length`, `spam`, or `specificity`. |
| score | 0 or 1, except specificity which is the fraction of up to two anchors that appear, then the check passes only at 1. |
| passed | Score of at least 0.999. |
| detail | Short reason, including pitch word count for length. |
| overall | Weighted sum. Weights are in `docs/evals.md`. |
| passed (evaluation) | True only when every check passed. |

## UsageRecord

| Field | Meaning |
| --- | --- |
| provider | `mock` when no model HTTP call was made. Otherwise the configured provider. |
| llm_calls | Count of completed model HTTP calls. Zero in the demo. |
| prompt_chars | Characters in the extract and draft prompts that were built. |
| completion_chars | Characters in model output, or in the template email and claim JSON when no model was called. |
| estimated_input_tokens | `round(prompt_chars / 4)`, minimum 1 when the prompt is non-empty. This is not a vendor tokenizer. |
| estimated_output_tokens | Same rule for completion characters. |
| measured_cost_usd | 0. The process does not read a vendor invoice. |

## PipelineResult

Includes the prospect (with email, internally), evidence, claims, draft, evaluation, `brief_markdown`, flags, stages (`stage`, `elapsed_ms`, `note`), usage, `latency_ms`, disclaimer, and `clay_record_id`.

## Public API object

`to_public_dict` drops `prospect.email`. It adds `citations` for the markers in the email (`marker`, `claim_id`, `url`, `excerpt`, `source_type`) and repeats claims, evidence, eval, usage, stages, flags, and the disclaimer.

## Scorecard

Defined in `src/fieldnote/service.py`.

| Field | Meaning |
| --- | --- |
| prospects | One `ProspectScore` per fixture. |
| mean_overall | Unweighted mean of overall scores. |
| threshold | `FIELDNOTE_EVAL_FAIL_UNDER`, default 0.85. |
| gate_passed | Mean at or above the threshold, every fixture passed, every fixture is synthetic, and the planted hallucination was caught. |
| planted_hallucination_caught | A hand-written lie about Avery Chen scored 0 on hallucination. |
| latency_p50_ms / latency_max_ms | Wall time of `Pipeline.run` across the fixture set. |
| mean_estimated_input_tokens | Mean of the token estimate above. |
| mean_measured_cost_usd | Mean of measured cost. Zero offline. |
| failures | Human-readable reasons the gate failed. |

## Flags you will see

| Flag | Meaning |
| --- | --- |
| synthetic_fixture | Row is fictional. |
| clay_mocked | Clay was not called. A fixture file may have been read. |
| clay_fields_applied | A blank field was filled from a Clay fixture. |
| apollo_mocked | Apollo was not called. |
| apollo_skipped_no_key | Live mode, no key. |
| github_not_found | Login 404. |
| github_rate_limited | GitHub returned 403 or 429. No long sleep. |
| transcript_blocked_by_robots | A transcript URL was disallowed. The body was not fetched. |
| blocked_host | LinkedIn or another refused host, or a non-HTTPS URL. |
| youtube_skipped_no_key | Live mode, no YouTube key. No transcript was invented. |
| youtube_transcript_not_downloaded | A caption track exists. Text was not downloaded because OAuth is absent. |
| thin_evidence | Fallback email. |
| fallback_angle | Same path, called out for the UI. |
| llm_unavailable | Provider was requested and the call failed or the key was missing. |
| llm_claims_unusable | The model returned no grounded claim. Deterministic claims were kept. |
| llm_claims_filtered | Some model claims were dropped. |
| revised_by_critique | The first draft failed checks and was replaced by the template. |
| critique_failed | The template also failed. The eval gate fails. |

## CSV columns

Input: `prospect_id`, `full_name`, `email`, `title`, `company`, `company_domain`, `github_login`, `podcast_rss_urls`, `youtube_video_ids`, `synthetic`, `consent_basis`. List fields are separated by `|` or commas.

Output: `prospect_id`, `synthetic`, `full_name`, `company`, `email_subject`, `email_body`, `thin_evidence`, `fallback_used`, `flags`, `citation_urls`, `overall_score`, `brief_markdown`. The email address is not an output column.
