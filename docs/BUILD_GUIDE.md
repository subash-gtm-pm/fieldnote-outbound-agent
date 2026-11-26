# Build guide

This is the order Fieldnote was built in, and why. You can reproduce the checks with the commands in each step. You do not have to recreate every file by hand; the repository is the result of these decisions.

The reader I wrote this for is new to outbound tooling and has written some Python.

## 1. The job, before the code

A sales team can buy a tool that writes a first line from a job title. Those lines are interchangeable, and some of them are invented. The other extreme is a human reading a prospect's repositories and talks for half an hour. That does not scale.

Fieldnote is the middle. It reads public GitHub and public talks, writes a brief and an email, and refuses to say anything it cannot cite. The buyer is a GTM engineer who wants Clay to fill two columns, `email_body` and `brief_markdown`, from a row that already has a name, a company, and a GitHub login.

Harborline, the sender in the sample emails, is fictional. So is every prospect in `fixtures/`. The product behavior is real. The people are not.

## 2. Decisions made before any parser

**Python, typed, one package.** The user asked for FastAPI, a CLI, Streamlit, pytest, and Ruff. One `src/fieldnote` package serves all three interfaces so the citation rule cannot fork.

**Offline first.** The demo and CI must run with no keys. That means recorded HTTP payloads, not a notebook that happens to work on the author's laptop.

**No LangGraph.** See `docs/architecture.md`. The pipeline is a fixed sequence with one repair. A tool-calling loop would hide the repair and make the eval non-deterministic.

**The model is not the safety control.** A prompt that says "do not invent" is a request. The control is a function that drops any excerpt that is not a verbatim substring of a fetched source. The offline template and a live model both pass through it.

**Evals before prose polish.** The email was allowed to sound plain until the checks passed. A pretty sentence that is not in the evidence is a bug.

## 3. Package skeleton

```bash
python3 -m pip install -e ".[dev,ui]"
python3 -m fieldnote --version
```

`pyproject.toml` uses a `src/` layout so tests import the package rather than a loose folder. Defaults in `config.py` are `FIELDNOTE_DATA_MODE=mock` and `FIELDNOTE_LLM_PROVIDER=mock`. Forgetting to export a variable cannot spend money.

Settings use the prefix `FIELDNOTE_` so a global `OPENAI_API_KEY` in the shell is not picked up by accident. Copy `.env.example` to `.env` only when you mean to.

## 4. The contract, before the network

`src/fieldnote/models.py` is the product. A prospect, an evidence item, a claim, a draft, and an evaluation are separate types. Later stages are not allowed to depend on a field that is not on the type.

Two fields were argued about and then made explicit:

- `usable_for_personalization`. Apollo can tell you a title. That is not the same as a public artifact the person wrote. Apollo evidence is stored and shown in the brief, and the email drafter ignores it.
- `synthetic` and `consent_basis`. A fixture is not a real person. The email starts with "Fixture notice: fictional prospect, do not send." so a copied sample cannot be mistaken for a send.

Command: open `src/fieldnote/models.py` and `docs/data-dictionary.md`.

## 5. Fixtures before clients

I recorded what the official APIs return, under made-up logins, before writing the HTTP client. `fixtures/routes.json` maps a URL such as `https://api.github.com/users/averychen-labs` to a file. The README files keep readable markdown in `content_text`. The fixture transport base64-encodes that into GitHub's README response so the parser cannot tell mock from live.

The people:

- Avery Chen has a repository and a podcast, so the email should cite two kinds of sources.
- Priya Nair has two repositories and no talk.
- Sam Okonkwo has a bio and a caption file.
- Remy Cho's GitHub login is blank on the prospect and filled by a Clay fixture. That is the overlay test.
- Jordan Hale has only firmographics. The email must refuse.
- Casey Liu's transcript is disallowed by `robots.txt`. The file contains the string `CANARY_PRIVATE_TRANSCRIPT_DO_NOT_LEAK`. If that string shows up in a result, the robots check is broken.

Every URL is on `fixtures.fieldnote.invalid` or `api.github.com`. There is no real profile to stumble into.

```bash
python3 -m pytest tests/test_pipeline.py::test_robots_block_keeps_the_private_transcript_out -q
```

## 6. Fetching without hurting anyone

`src/fieldnote/http.py` has two fetchers behind one interface.

The fixture fetcher never opens a socket. A missing route is a 404, which is what GitHub returns for an unknown user.

The live fetcher:

- allows HTTPS on port 443 only
- refuses LinkedIn and other social hosts (`compliance.py`)
- refuses a hostname that resolves to a private address
- checks robots.txt for anything that is not an official API host
- waits on a per-bucket interval so a batch does not hammer GitHub
- caches GET responses and redacts `key=` before the cache key is hashed

Apollo is a POST, so it is not cached. The API key goes in a header. YouTube's API unfortunately wants the key in the query string; `safe_url` strips it before a log or a cache entry.

```bash
python3 -m pytest tests/test_support.py::test_live_fetcher_caches_and_strips_key tests/test_support.py::test_public_url_policy -q
```

## 7. Parsers

GitHub (`sources/github.py`) calls four endpoints: the user, the repos sorted by push, the README, and recent commits. A commit message of "fix typo" is stored only if you fetched it, and it is not a claim, because the quote picker wants 40 to 140 characters of a real sentence. That threshold is the difference between a personal email and a list of noise.

Podcasts (`sources/podcasts.py`) parse RSS with the standard library. An item is relevant only when the prospect's name is in the title or description. Avery's feed contains a second episode that must be ignored. The `podcast:transcript` URL is fetched only after robots allows it. The citation URL is the transcript when the quote came from the transcript.

YouTube (`sources/youtube.py`) reads a WebVTT fixture in mock mode, including a `NOTE talk:` line for the title. Live mode lists tracks. It does not download text without OAuth, and it does not call the unofficial timedtext URL. A missing transcript is an empty source, not a guessed one.

Apollo (`sources/apollo.py`) reads `person.title`, organization name, industry, and employee count. The Avery fixture includes an email and a phone number on purpose. They must not survive into evidence.

```bash
python3 -m pytest tests/test_pipeline.py::test_apollo_email_is_not_evidence tests/test_pipeline.py::test_rich_fixtures_are_specific_and_cited -q
```

## 8. The pipeline

`src/fieldnote/pipeline.py` is a class with six methods and a `State` dataclass. `run` calls them in order. Critique sets `needs_revision` at most once.

I kept stages as methods instead of a plugin list so a reader can scroll one file and see the product. The stage log (`enrich`, `gather`, `extract`, `draft`, `critique`, `output`) is what the UI prints, and a test asserts the order.

Enrichment from Clay is a file read in mock mode: if the prospect is missing a GitHub login and the Clay fixture has one, the login is filled. Existing values win. Remy Cho is that case.

## 9. Grounding and the email

`grounding.py` picks a sentence, checks it is a substring, and chooses one or two evidence items. Two items of different families win over two READMEs when both exist, which is why Avery's email cites tracewindow and Ship Notes rather than two repositories.

`drafting.py` is the offline model. It may:

- quote the sentence
- name the repository, show, or talk that contained it
- describe Harborline, which is about the sender, not the prospect
- add the unsubscribe line

It may not add a metric, a feeling, or a roadmap item that was not in the quote. When there is nothing to quote, `fallback_email` says "enough public sources to personalize" and does not mention a project. Jordan Hale is that email. The company name in it is the name the operator typed, and the sentence says the note is general.

A live model is optional (`llm.py`). OpenAI, Anthropic, and Ollama are thin HTTP clients with temperature 0 and JSON output. The extract prompt includes evidence and excludes the email address. If the model returns a claim whose excerpt is not in the evidence, the claim is dropped. If the draft fails the checks, critique throws it away and the template runs. `tests/test_pipeline.py::test_critique_replaces_an_ungrounded_model_draft` uses a fake client that lies. The lie does not survive.

```bash
python3 -m pytest tests/test_pipeline.py::test_critique_replaces_an_ungrounded_model_draft tests/test_pipeline.py::test_thin_evidence_refuses_to_invent -q
```

## 10. The eval gate

`evals.py` is the product constraint. Five checks, weights in `docs/evals.md`, no model in the loop. The scorecard also runs a planted lie so a check that always returns 1 cannot hide.

The gate fails the process when the mean is below 0.85, any fixture fails, a fixture is not marked synthetic, or the planted lie is not caught. `make demo` and `make ci` both use that gate.

```bash
python3 -m fieldnote eval --fail-under 0.85
```

A score of 1.00 means every rule held on these fixtures. It does not mean a customer replied. This repository does not measure replies.

## 11. Clay, the CLI, and the API

Clay's HTTP API column is a POST that Clay builds from row values. `POST /v1/research` accepts the prospect fields and ignores extra columns, because Clay rows have columns we do not care about. `POST /v1/clay/webhook` accepts either that flat body or `{ "id": "...", "data": { ... } }`.

The response leaves the email address out. Clay already has it. The fields to map back are `email_subject`, `email_body`, `brief_markdown`, `thin_evidence`, `fallback_used`, `flags`, and the citation URLs.

```bash
python3 -m fieldnote serve --port 8741
```

In another shell:

```bash
curl -s http://127.0.0.1:8741/health
curl -s http://127.0.0.1:8741/v1/fixtures
curl -s -X POST http://127.0.0.1:8741/v1/clay/webhook \
  -H 'content-type: application/json' \
  --data @examples/clay_webhook.json
```

The CLI is the batch version of the same function.

```bash
python3 -m fieldnote research --input examples/prospects.csv --output build/out.csv
```

`make demo` also appends a mock Clay outbox at `build/clay_outbox.jsonl`. Nothing is posted.

## 12. The review UI

Streamlit is the review surface a rep uses before anything is sequenced. It is not a second implementation: `ui/streamlit_app.py` calls `research_prospect` and `run_scorecard`. A banner says the people are fictional. The scorecard tab shows the gate. The pipeline tab shows the stage timings from the run.

```bash
make ui
```

Open `http://127.0.0.1:8742`. Select Avery Chen, read the email, then open Scorecard.

## 13. CI and Docker

`.github/workflows/ci.yml` installs the package and runs `make ci` with mock environment variables. There is no secret and no network call in the tests. A live fetcher test uses `httpx.MockTransport`.

```bash
make ci
```

The image's default command is the demo, which exits. Compose runs the API and the UI instead.

```bash
docker compose up --build
```

## 14. What I would not add next without a reason

- A LinkedIn scraper. The compliance module refuses those hosts on purpose.
- An LLM-as-judge. It would make CI depend on a vendor and a mood.
- Sending mail. Fieldnote stops at a draft with an unsubscribe line. A sequencer is a different product and a different compliance problem.
- Real people in `fixtures/`. The canary strings and the `synthetic` flag are there so this line stays easy to audit.

If you change the email template, run `make ci` before you trust it. The checks are the spec.
