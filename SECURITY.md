# Security

## Reporting

Please report a vulnerability to the repository owner, Subash S, through the host where this repository is published. Do not open a public issue that contains customer data, API keys, or a working exploit against a third-party service.

## What this project stores

- Default mode does not call the network and does not send prospect data to a model.
- The research response omits the prospect's email address. The operator already has it.
- Prompts sent to a live model also omit the email address.
- Apollo evidence keeps title, company, industry, and employee count. Email, phone, and street fields on a raw payload are not copied into evidence.
- The disk cache stores public HTTP bodies. It does not store POST bodies. Cache keys strip `key`, `api_key`, `access_token`, and `token` query parameters.
- Logs pass through an email and secret-query redactor when the CLI or API configures logging. `FIELDNOTE_LOG_PII` defaults to false. Delete `build/cache/` to purge cached public responses.

## Network controls

Live fetches allow HTTPS on port 443 only. LinkedIn, Facebook, Instagram, X, and TikTok hosts are refused. Literal private, loopback, and link-local addresses are refused. Live mode also refuses a hostname that resolves to a non-public address. This is not a complete SSRF defense against DNS rebinding; do not point the process at untrusted internal networks.

Non-API URLs are fetched only when `robots.txt` allows the Fieldnote user agent. A missing robots file fails closed in mock mode and is treated as allow in live mode, which is ordinary robots behavior. Official API hosts (`api.github.com`, `api.apollo.io`, `www.googleapis.com`) skip robots because their terms are the API terms, not an HTML crawl.

YouTube transcript text is not downloaded without an OAuth token. The unofficial timedtext endpoint is not used.

## Keys

Keep keys in the environment or a local `.env` that is gitignored. Never put an Apollo or YouTube key in a URL you log. The YouTube Data API requires `key` in the query string; Fieldnote redacts that parameter before it is written to a log line or a cache key.

## Fixture data

Committed fixtures are fictional. Do not "test with a real prospect" by committing their GitHub data or an email address.
