# Architecture

Fieldnote writes a research brief and a cold email from public work. A sentence about the prospect is allowed only when the pipeline can point at a URL and a verbatim excerpt. If it cannot, the email says so and stays general.

## Why a state machine, not LangGraph

The pipeline is one sequence with a single retry:

`enrich → gather → extract → draft → critique → (draft → critique once, if needed) → output`

LangGraph is the right tool when a model chooses tools, loops until it is satisfied, or branches on its own plan. That freedom is a liability here. The product promise is that critique uses the same deterministic checks as CI, and that a second draft is the grounded template rather than another guess. A small typed state machine makes that promise visible: each stage reads and writes a `State` object, and the only cycle is the one critique arms explicitly.

The live model, when configured, is a function inside extract and draft. It is not the scheduler.

## Components

```mermaid
flowchart LR
  csv[CSV CLI]
  clay[Clay HTTP column or webhook]
  ui[Streamlit]
  api[FastAPI]
  pipe[Pipeline]
  apollo[Apollo adapter]
  gh[GitHub REST adapter]
  rss[Podcast RSS adapter]
  yt[YouTube captions adapter]
  llm[LLM provider or grounded template]
  checks[Deterministic checks]

  csv --> pipe
  clay --> api --> pipe
  ui --> pipe
  pipe --> apollo
  pipe --> gh
  pipe --> rss
  pipe --> yt
  pipe --> llm
  pipe --> checks
```

Mock mode replaces the network with `fixtures/routes.json`. The GitHub, RSS, and caption parsers are the same objects the live clients use. Apollo and Clay are fixture files in mock mode and real HTTP only when `FIELDNOTE_DATA_MODE=live` and a key is present.

## Sequence

```mermaid
sequenceDiagram
  participant Caller
  participant API as FastAPI or CLI
  participant Pipe as Pipeline
  participant Sources as GitHub RSS YouTube Apollo
  participant Model as Template or LLM
  participant Eval as Checks

  Caller->>API: prospect identifiers
  API->>Pipe: enrich
  Pipe->>Sources: public fetches or fixtures
  Sources-->>Pipe: evidence items
  Pipe->>Model: extract claims inside evidence
  Model-->>Pipe: claims
  Pipe->>Pipe: drop any excerpt that is not verbatim
  Pipe->>Model: draft
  Model-->>Pipe: email
  Pipe->>Eval: citation, hallucination, length, spam, specificity
  alt checks fail and this is the first draft
    Pipe->>Model: grounded template repair
    Pipe->>Eval: checks again
  end
  Pipe-->>API: brief, email, flags, score
  API-->>Caller: public JSON, email omitted
```

## Stage notes

**Enrich.** Clay mock payloads fill blank identifiers. They do not overwrite a value the operator already supplied. The prospect email is kept on the input object and left out of prompts and API responses.

**Gather.** GitHub uses the REST API (`/users`, `/repos`, `/readme`, `/commits`), not HTML pages. Podcast items are kept only when the person's name is in the title or description, so a later episode on the same feed cannot be quoted by accident. Transcript URLs are fetched only after robots.txt allows them. YouTube in live mode lists caption tracks with the Data API and does not download text unless an OAuth token is set. Apollo records are firmographics and are marked `usable_for_personalization=false`.

**Extract.** Deterministic claims are built from quotable sentences. A live model may suggest claims; any suggestion whose excerpt is not a verbatim substring is discarded. A deterministic claim is never deleted to make room for a model claim.

**Draft.** The offline drafter quotes one or two evidence items, preferring two different source families (a repository and a talk, for example). Zero quotable items produces the thin-evidence email. The thin-evidence path does not call a model, so a model cannot invent a personal fact when the sources are empty.

**Critique.** The same functions as `fieldnote eval` score the draft. One failure sends the state back to draft with `force_template`. A second failure is flagged `critique_failed` and returned; CI then fails the gate. The pipeline does not keep rewriting.

**Output.** The brief is rendered from claims and evidence, not from a free-form model summary.

## Compliance boundary

| Source | How | Not allowed |
| --- | --- | --- |
| GitHub | Official REST API, token in a bearer header | Scraping github.com HTML, unauthenticated tight loops |
| Podcasts | Public RSS and transcript URLs | Hosts that robots.txt disallows, social networks |
| YouTube | Data API list, OAuth download | Unofficial timedtext endpoint |
| Apollo | People match and organization enrich | Putting the key in the query string, copying email or phone into evidence |
| Clay | Clay calls us | Fieldnote pulling a Clay table by itself |
| LinkedIn and similar | Refused | Logged-in social networks |

Rate limits are a token bucket per host family. Live GET responses are cached on disk for `FIELDNOTE_CACHE_TTL_SECONDS`. POST requests, including Apollo people match, are not cached.

## Failure behavior

A missing fixture URL is a 404, which the GitHub client treats as "not found" rather than an exception. A blocked host, a robots denial, or a rate-limit status becomes a flag. The pipeline still returns an email. That email is the general note when nothing quotable remains.
