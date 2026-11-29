# Run a Luna digest experiment

The experiment works on one closed calendar day and one media perspective
using the configured collection timezone. It freezes the catalog revision,
effective timestamps and eligible article IDs before any model request.

## Estimate first

```sh
python3 -m newsagg.llm_digest run --day 2026-11-28 --perspective dk-media
```

The default plan does no network work. Use `--verify` in the plan to include
an optional third pass in the estimate. On the 198-record archive, this
example found 39 eligible articles and estimated $0.0066015 for two passes
or $0.0102063 for three. Estimates use the standard GPT-6 Luna input and
output rates checked on 2026-11-29, with serialized UTF-8 bytes and a
framing reserve as a conservative input estimate. These are spend
estimates. The separate technical limits are two or three model requests,
eight selected records, at most 2,800 bytes per body preview, per-request
byte ceilings, and provider output-token caps.
[GPT-6 Luna model and pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

## Generate a draft

Provide the existing key to the terminal process as `OPENAI_API_KEY` through
your secret manager or environment. Keep keys out of command arguments, Git
and browser configuration.

```sh
python3 -m newsagg.llm_digest run --day 2026-11-28 --perspective dk-media \
  --live --max-usd 0.01 --run-dir .local/luna-dk-2026-11-28
```

Pass one sees headlines and metadata. Pass two receives body previews for
the validated shortlist when retrieval succeeds. Missing bodies are
marked in the evidence and the reader's coverage count. The fetcher uses
the existing publisher host allowlists and robots checks. The requests use
structured output, no tools, low reasoning and `store: false`.
[Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

The output directory contains `snapshot.json`, `run.json` and a validated
`draft.json`. The journal records request status, token counts where
returned, estimates, and body availability and hashes. Publisher bodies
stay in memory. The third pass writes `verification.json` with issues for
review. A valid two-pass draft is kept if verification fails.

Each paid run requires a new directory. There are no automatic model
retries. If the journal shows a started request with unknown usage, check
provider usage before starting another paid attempt.

## Review and publish

Review the prose and attribution in `draft.json` against the cited source
records. Keep the frozen IDs and timestamps intact. To put a reviewed result
in the catalog:

```sh
python3 -m newsagg.llm_digest approve .local/luna-dk-2026-11-28/draft.json
```

The example day already has a manual Danish digest. Use `--replace` only
when you intend to revise that day and perspective. Approval validates the
citations and preserves other digests. It makes no model requests. Review
the resulting `data/public/digests.json` diff and commit it through the
normal Pages release workflow. The existing reader shows the reviewed
synthesis, sources, provenance and body coverage.
