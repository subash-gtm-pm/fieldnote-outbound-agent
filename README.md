# Fieldnote

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)](https://www.python.org/)
[![CI](https://github.com/subash-gtm-pm/fieldnote-outbound-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/subash-gtm-pm/fieldnote-outbound-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-555555)](LICENSE)
[![Default mode](https://img.shields.io/badge/default%20mode-offline%20fixtures-8D6E63)](.env.example)

Fieldnote writes a research brief and a one-to-one cold email from a prospect's public GitHub work and public talks. Every personal sentence cites a URL. If the public record is too thin to quote, the draft says so and stays general.

This is the product a GTM engineer would put behind a Clay column: scale the research, not the guessing.

The prospects, companies, repositories, and shows in this repository are **fictional fixtures**. They are not real people and the sample emails must not be sent. Harborline, the sender in those emails, is fictional too.

## The business problem

Outbound teams lose the plot in one of two ways. A human researches five accounts well and misses the rest. A language model writes a hundred first lines and invents a conference talk. Fieldnote is the constraint in the middle. It reads sources a person could have opened, keeps the excerpt, and will not mail a claim that fails that test.

Clay calls `POST /v1/research` the way it calls any HTTP API enrichment. Apollo firmographics can ride along as context. They are not treated as something the prospect wrote.

## Results at a glance

These numbers are from one offline `make demo` on the machine that built this repository. They are not a live vendor invoice and not a reply rate.

| Measurement | Value |
| --- | --- |
| Fixture prospects | 6, all marked fictional |
| Mean eval score | 1.00 |
| Citation, hallucination, length, spam, specificity | 1.00 on every prospect |
| Gate | Pass. CI fails below 0.85 |
| Planted hallucination caught | Yes |
| Latency p50 | 0.70 ms on `make ci`, 0.74 ms on an earlier `make demo` |
| Latency max | 1.87 ms on `make ci`, 1.92 ms on that earlier run |
| Mean estimated input tokens | 1,561 (characters ÷ 4, not a vendor tokenizer) |
| Measured model cost per prospect | $0.00 (`llm_calls` is 0) |
| pytest | 24 passed |

Latency is local fixture time. It does not include GitHub, Apollo, or a model. A live run will be slower and, if you attach a model, will cost whatever your contract says. This repository does not invent that price.

## Architecture

```mermaid
flowchart LR
  clay[Clay column or webhook] --> api[FastAPI]
  csv[CSV CLI] --> pipe[State machine]
  ui[Streamlit] --> pipe
  api --> pipe
  pipe --> gather[GitHub RSS captions Apollo]
  pipe --> draft[Template or LLM]
  pipe --> check[Citation and hallucination checks]
```

The sequence is fixed: enrich, gather evidence, extract claims, draft, critique, output. Critique may replace one failing draft with the grounded template. It does not loop until a model is happy. That is deliberate. LangGraph fits an agent that picks its own tools. This job is an audit trail. The full argument, the sequence diagram, and the source rules are in [docs/architecture.md](docs/architecture.md).

## Quickstart

```bash
python3 -m pip install -e ".[dev,ui]"
make demo
make ui
```

`make demo` prints the scorecard and Avery Chen's email, and writes `build/demo_report.json`, `build/demo_out.csv`, and `build/clay_outbox.jsonl`. It forces mock mode.

The review UI is [Fieldnote](http://127.0.0.1:8742) after `make ui`. The API is `make api`, then [http://127.0.0.1:8741/docs](http://127.0.0.1:8741/docs).

Batch the sample file:

```bash
python3 -m fieldnote research --input examples/prospects.csv --output build/out.csv
```

## Clay HTTP API

Use a Clay HTTP API enrichment column.

- Method: `POST`
- URL: `https://<your-host>/v1/research`
- Header: `content-type: application/json`

Body, with Clay's column tokens:

```json
{
  "prospect_id": "{{Prospect ID}}",
  "full_name": "{{Full Name}}",
  "email": "{{Email}}",
  "title": "{{Title}}",
  "company": "{{Company}}",
  "company_domain": "{{Domain}}",
  "github_login": "{{GitHub}}",
  "podcast_rss_urls": ["{{Podcast RSS}}"],
  "youtube_video_ids": ["{{YouTube ID}}"],
  "clay_record_id": "{{Record ID}}"
}
```

Extra columns are ignored. Map these response fields back onto the row:

| Response field | What it is |
| --- | --- |
| email_subject | Subject line |
| email_body | Draft, including the unsubscribe line and the source list |
| brief_markdown | The research brief |
| thin_evidence | True when the draft refused to personalize |
| fallback_used | True when the general note was used |
| flags | Machine-readable reasons. See the [data dictionary](docs/data-dictionary.md) |
| citations | Marker, URL, and verbatim excerpt |
| eval.overall | Score for that row |
| synthetic | True when the row was a fixture |

`POST /v1/clay/webhook` accepts the same fields inside `{ "id": "...", "data": { ... } }`. A worked example is `examples/clay_webhook.json`. The prospect email is not echoed. Clay already has it.

Sample fictional output for Avery Chen, shortened:

> The tracewindow README says: "tracewindow keeps the one trace that explains the incident and drops the rest." [1]
>
> The Ship Notes episode says: "Avery Chen: incident review still starts by asking which traces we threw away." [2]

Sources in the full draft point at `fixtures.fieldnote.invalid`. That host is reserved. It is not a live profile.

## Mock and live

| | Mock (default) | Live |
| --- | --- | --- |
| How | `make demo`, or any command without `--live` | `fieldnote research --live` or `fieldnote serve --live` |
| GitHub, RSS, captions | Files in `fixtures/` | Official APIs. YouTube text needs OAuth |
| Apollo and Clay | Recorded JSON. Clay is not called | Apollo HTTP if `FIELDNOTE_APOLLO_API_KEY` is set. Clay still calls us |
| Model | Grounded template. Prompts are built and counted, not sent | `FIELDNOTE_LLM_PROVIDER=openai\|anthropic\|ollama` |
| Cost measured here | $0 | Not measured. No rate card is hardcoded |

`fieldnote eval` forces mock mode unless you pass `--allow-live`. CI does not pass that flag.

## Configuration

Copy `.env.example` to `.env`. Every variable is prefixed `FIELDNOTE_`.

| Variable | Default | Purpose |
| --- | --- | --- |
| DATA_MODE | mock | `mock` or `live` |
| LLM_PROVIDER | mock | `mock`, `openai`, `anthropic`, `ollama` |
| OPENAI_API_KEY / OPENAI_MODEL / OPENAI_BASE_URL | empty / gpt-4o-mini / api.openai.com | OpenAI chat completions, JSON mode, temperature 0 |
| ANTHROPIC_API_KEY / ANTHROPIC_MODEL | empty / claude-3-5-haiku-latest | Anthropic Messages API |
| OLLAMA_BASE_URL / OLLAMA_MODEL | 127.0.0.1:11434 / llama3.1 | Local `/api/chat` |
| GITHUB_TOKEN | empty | Bearer token. Raises the REST rate limit |
| APOLLO_API_KEY | empty | Sent as `X-Api-Key`, never in the URL |
| YOUTUBE_API_KEY / YOUTUBE_OAUTH_TOKEN | empty | List tracks / download captions |
| SENDER_NAME / SENDER_TITLE / SENDER_COMPANY | Samira Qureshi / Founder / Harborline | Signature. Harborline is fictional |
| CACHE_DIR / CACHE_TTL_SECONDS | build/cache / 86400 | Live GET cache |
| GITHUB_MIN_INTERVAL_SECONDS | 1 | Spacing between GitHub calls |
| EVAL_FAIL_UNDER | 0.85 | Scorecard gate |
| LOG_PII | false | Email redaction stays on |

## Project tree

```text
src/fieldnote/          pipeline, sources, evals, API, CLI
ui/streamlit_app.py     review UI
fixtures/               fictional GitHub, RSS, captions, Apollo, Clay
examples/prospects.csv  batch input
examples/clay_webhook.json
tests/                  pytest, offline
docs/                   architecture, data dictionary, runbook, evals, build guide
.github/workflows/ci.yml
Dockerfile              default command is the offline demo
docker-compose.yml      API on 8741, UI on 8742
```

## Tests

```bash
make ci
```

That is Ruff, pytest, and the eval gate. The suite covers the rich fixtures, the thin-evidence refusal, the robots canary, Apollo field stripping, an unknown GitHub login, a blocked LinkedIn URL, critique replacing a lying model, the Clay HTTP contract, cache redaction, and the scorecard gate.

Details: [docs/evals.md](docs/evals.md).

## Troubleshooting

**The email says it will not personalize.** The public sources did not contain a sentence long enough to quote, or robots.txt blocked the transcript. Read `flags` on the response. That is the product, not a crash.

**`github_rate_limited`.** Add `FIELDNOTE_GITHUB_TOKEN` or wait. The client does not sleep through a long ban.

**A model draft looks wrong.** Critique replaces one failing draft with the template. If you still see `critique_failed`, the template itself missed a check. Run `fieldnote eval` and read the detail string. Do not lower the gate to hide it.

**The UI and the API disagree.** They should not. Both call `research_prospect`. Restart the UI after a code change; Streamlit caches the fixture run.

**Docker demo exits.** The image CMD is `fieldnote demo`, which is supposed to exit. Use Compose for the long-running API and UI.

More: [docs/runbook.md](docs/runbook.md).

## Roadmap

- A real tokenizer, so token counts match the vendor you pay.
- OAuth caption download exercised against a video the operator has rights to, still without the unofficial timedtext endpoint.
- A human review rubric next to the deterministic gate, stored as labels, not as another model.
- Delivery into a sequencer remains out of scope until an unsubscribe and suppression list exists outside this process.

## Resume lines this repository supports

- Built an offline-first research pipeline that turns public GitHub, podcast, and caption evidence into a source-cited brief and cold email, and switches to a flagged general note when the evidence is too thin to quote.
- Exposed the same pipeline as a Clay HTTP enrichment endpoint, a CSV batch CLI, and a Streamlit review UI, with Apollo and Clay mocked unless live mode is requested.
- Gated the drafts with deterministic checks for citations, verbatim quotes, length, spam phrases, and specificity, including a planted hallucination that must fail, and wired that gate into CI at 0.85.

## License

MIT. See [LICENSE](LICENSE).

## Docs

- [Build guide](docs/BUILD_GUIDE.md) — the order it was built in
- [Architecture](docs/architecture.md)
- [Data dictionary](docs/data-dictionary.md)
- [Evals](docs/evals.md)
- [Runbook](docs/runbook.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)
- [Changelog](CHANGELOG.md)
