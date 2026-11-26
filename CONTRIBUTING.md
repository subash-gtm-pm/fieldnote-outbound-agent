# Contributing

Fieldnote is a portfolio project. Contributions should keep the offline demo and the eval gate working without API keys.

## Setup

```bash
python3 -m pip install -e ".[dev,ui]"
make ci
```

`make ci` is the bar: Ruff, pytest, and `fieldnote eval --fail-under 0.85`. The eval command forces mock mode unless you pass `--allow-live`. Do not point CI at a paid model.

## Fixtures

People, companies, repositories, shows, and captions under `fixtures/` are fictional. Do not add a real person. New fixtures need:

- `synthetic: true` and `consent_basis: "fictional_fixture"`
- URLs on `fixtures.fieldnote.invalid` or the official API host mapped in `fixtures/routes.json`
- a robots.txt decision for any non-API URL
- an eval result that still clears the gate, including the planted-hallucination control

## Secrets

Do not commit `.env`, tokens, or a cache directory. Apollo keys go in the `X-Api-Key` header. YouTube keys are redacted from logs and cache keys. See `SECURITY.md`.

## Pull requests

Describe what changed, how you ran `make ci`, and whether any fixture is still labeled fictional. The template in `.github/PULL_REQUEST_TEMPLATE.md` is the checklist.
