# Evals

The gate is deterministic. It does not ask a model whether an email is good. A model judge would move between runs and could not run in CI without a key.

## Set

Six fictional prospects in `fixtures/manifest.json`:

| Id | What it is for |
| --- | --- |
| avery-chen | GitHub README, commit, and a podcast transcript. Two families are cited. A second repo and a short "fix typo" commit must not be required, and the typo must not be quoted. |
| priya-nair | Two repositories, no talk. Both READMEs are cited. |
| sam-okonkwo | GitHub bio plus a YouTube caption fixture. |
| remy-cho | GitHub login arrives from the Clay fixture, not the prospect file. |
| jordan-hale | Apollo firmographics only. Must use the general note. |
| casey-liu | Transcript URL disallowed by robots. The private text must never appear, and the URL must not be fetched. |

A seventh text is not a prospect. `planted_draft` claims Avery promised to roll Harborline out to every cluster. That sentence is not in the evidence. The hallucination check must score it 0 or the gate fails.

## Checks and weights

| Check | Weight | Pass rule |
| --- | --- | --- |
| citation_coverage | 0.25 | Every sentence that contains a quote or an evidence anchor (`repo`, `show`, or `talk`) also contains a `[n]` marker. The fallback passes when it contains the thin-evidence phrase and no quote or anchor. |
| hallucination | 0.30 | Every claim excerpt is a verbatim substring of its evidence. Every quote of 20 or more characters sits in the evidence item cited in that same sentence. Every source URL is an evidence URL. |
| length | 0.10 | Pitch is 60 to 160 words, excluding the fixture notice, the unsubscribe line, and the sources block. Subject is 8 to 80 characters. The unsubscribe line is present. |
| spam | 0.15 | None of the phrases in `fieldnote.copy.SPAM_PHRASES`. |
| specificity | 0.20 | For a personal email, all of up to two anchors appear in the pitch. For a fallback, none do. The stored score is that fraction. The check passes only at 1. |

`overall` is the weighted sum. A prospect passes only when every check passes. The gate passes when:

- mean overall is at least 0.85 (override with `--fail-under`)
- every fixture prospect passed
- every fixture is marked synthetic
- the planted hallucination was caught

A score of 1.00 means the drafts cleared every rule, not that a human rated them perfect. The planted control is what shows the hallucination rule can fail.

## What is not scored

- Whether the sender's product paragraph is persuasive.
- Open rate, reply rate, or meetings. Those are not measured in this repository.
- Live model quality. The repair path exists so a bad model draft does not ship, and `test_critique_replaces_an_ungrounded_model_draft` locks that behavior with a fake client.

## Cost and latency

Measured cost is $0 in mock mode because `llm_calls` is 0 and the process does not invent a vendor price. Input tokens are `round(characters / 4)` on the prompts that were built, so the demo can show how large a live call would be. Swap in a real tokenizer before you use the figure on an invoice.

Latency is the wall clock of `Pipeline.run` on local fixtures. It does not include network time.

## Adding a prospect

1. Add `fixtures/prospects/{id}.json` with `synthetic: true`.
2. Add the id to `fixtures/manifest.json`.
3. Record API payloads and a `routes.json` entry for every URL the client will request, including `robots.txt` for non-API hosts.
4. Run `python3 -m fieldnote eval`. If the new row is thin, the fallback must pass, not a made-up detail.
