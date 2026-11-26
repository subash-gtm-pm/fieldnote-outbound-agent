# Runbook

## Offline demo

```bash
python3 -m pip install -e ".[dev,ui]"
make demo
```

This forces mock mode even if a shell exports live keys. It writes:

- `build/demo_report.json` — scorecard plus the Avery Chen brief and email
- `build/demo_out.csv` — one row per fixture
- `build/clay_outbox.jsonl` — what a Clay webhook delivery would have contained, without email addresses

Exit code 0 means the eval gate passed.

## API and UI

```bash
make api    # http://127.0.0.1:8741/docs
make ui     # http://127.0.0.1:8742
```

The UI process calls the pipeline in-process. It does not need the API process. Both stay on fixtures.

## Batch CSV

```bash
python3 -m fieldnote research --input examples/prospects.csv --output build/out.csv
```

Add `--live` only when you intend real HTTP. `--live` sets `data_mode=live` and uses whatever `FIELDNOTE_LLM_PROVIDER` is in the environment. The default provider is still `mock`, so you can fetch live GitHub with the grounded template and no model bill.

## Eval

```bash
python3 -m fieldnote eval --fail-under 0.85
```

The command forces mock mode. `--allow-live` is an explicit override and should not be used in CI.

## Turn on live GitHub

```bash
export FIELDNOTE_GITHUB_TOKEN=github_pat_xxx
python3 -m fieldnote research --input prospects.csv --output build/out.csv --live
```

The token is sent as `Authorization: Bearer`. Unauthenticated calls use the public rate limit and may return `github_rate_limited`. The client does not sleep for a long `Retry-After`. Cache a successful response and retry later. Default spacing is one GitHub request per second (`FIELDNOTE_GITHUB_MIN_INTERVAL_SECONDS`).

## Turn on Apollo

```bash
export FIELDNOTE_APOLLO_API_KEY=xxx
export FIELDNOTE_DATA_MODE=live
```

People match is `POST https://api.apollo.io/api/v1/people/match` with the key in `X-Api-Key`. Organization enrich is `GET /api/v1/organizations/enrich?domain=`. The domain must look like a hostname. Email and phone fields on the response are not stored as evidence.

## Turn on YouTube

`FIELDNOTE_YOUTUBE_API_KEY` lists caption tracks. Without `FIELDNOTE_YOUTUBE_OAUTH_TOKEN`, Fieldnote records that a track exists and does not invent a transcript. The key is a query parameter because that is what the Data API requires; logs and cache keys redact it.

## Turn on a model

Set `FIELDNOTE_LLM_PROVIDER` to `openai`, `anthropic`, or `ollama`, and set the matching key or base URL. Run with `--live` on the research command, or pass `--live` to `serve`. Extract still drops ungrounded excerpts. Draft still has to pass critique. A failing draft is replaced once by the template.

Do not put these variables in CI.

## Cache and disk

Cache files live in `build/cache/` (or `FIELDNOTE_CACHE_DIR`). Delete that directory to force a refetch. `build/` is gitignored.

## When the gate fails

1. Run `python3 -m fieldnote eval` and read the `failures` lines.
2. Open the prospect's `detail` on the failing check. Length includes `pitch_words`. Hallucination names the claim or the quote.
3. If a new fixture quotes a sentence shorter than 40 characters or longer than 140, the extractor skips it. Adjust the fixture sentence or accept the fallback.
4. If the planted hallucination is not caught, the checker has a hole. Do not lower the threshold to hide that. Fix `check_hallucination`.

## Containers

```bash
docker compose up --build
```

The API listens on port 8741 and the UI on 8742. Both are mock mode. The image default command is `python -m fieldnote demo`, which exits after the scorecard. Compose replaces that command.

## Incident notes

- A 429 from GitHub is a flag, not a crash. The row falls through to whatever other evidence exists.
- A robots denial must not be "fixed" by fetching the URL anyway. Casey Liu's fixture is the regression test.
- If a real email address appears in `build/demo_report.json` or an API response, treat it as a bug in `to_public_dict` or the prompt builder.
