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

## Run on GitHub Actions

The **Luna news digest** workflow is manually dispatched. It reads the
committed catalog, freezes one day and perspective, and defaults to a plan
with zero model requests. For a paid run, select `main` and enable `live`.
The job uses the `OPENAI_API_KEY` Actions secret and rejects estimates above
$0.02. The optional `verify` input adds one request within that ceiling.
[GitHub Actions secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets).

The public repository stores the reviewer's public RSA certificate in the
`DIGEST_REVIEW_CERTIFICATE` Actions variable. Keep the corresponding
private key with the reviewer. A setup example using OpenSSL 3 or later:

```sh
mkdir -m 700 -p .local/luna-actions-review
openssl req -x509 -newkey rsa:3072 -nodes -days 365 \
  -subj '/CN=NewsAggregator digest review' \
  -keyout .local/luna-actions-review/key.pem \
  -out .local/luna-actions-review/certificate.pem
gh variable set DIGEST_REVIEW_CERTIFICATE < .local/luna-actions-review/certificate.pem
```

The runner encrypts the draft, frozen input IDs, usage journal, and any
verification findings before uploading the seven-day review artifact. A
failed run with a journal also uploads the encrypted journal and any completed
draft. Use the matching private key to decrypt a run into an ignored directory.

```sh
gh run download RUN_ID --name luna-review --dir .local/luna-actions-RUN_ID
openssl cms -decrypt -binary -inform DER \
  -in .local/luna-actions-RUN_ID/luna-review.cms \
  -inkey .local/luna-actions-review/key.pem \
  -out .local/luna-actions-RUN_ID/luna-review.tar.gz
tar -xzf .local/luna-actions-RUN_ID/luna-review.tar.gz -C .local/luna-actions-RUN_ID
```

Review the extracted `luna-run/draft.json`, then use the approval command
above. The runner has read-only repository permissions. Publication uses the
reviewed digest commit and regular Pages release.

### First GitHub-hosted digest

On 2026-11-29 the runner completed selection, synthesis, and verification
for the 2026-11-28 Danish perspective. It used the same 39 frozen input IDs
and effective timestamps as the earlier two-pass local run. The runner
fetched usable excerpts for all eight shortlisted articles. The third pass
returned no findings and added $0.0006651 at standard rates. The total
estimate from 12,771 input tokens and 1,470 output tokens was $0.0020121.
[Actions run](https://github.com/vokerg/NewsAggregator/actions/runs/46295693751).

Editorial review matched all eight publisher excerpt hashes to excerpts
retrieved through the collector. The published wording and order were
edited, with the eight citations preserved. TV 2 supplied 26 of the 39
frozen inputs and six of the eight citations. DR supplied the other two
citations. The newer Danish digest revises the earlier manual 38-item
freeze with one later-observed article that was eligible for the same
closed window. The original freeze remains in the repository history.

## Automatic publication

The collection workflow runs at 00:17, 05:05, 09:53, 14:41 and 19:29
Europe/Copenhagen time. Each scheduled run commits changed validated article
metadata and looks for missing editions across the three most recent closed
local calendar days. It gives the newest day priority and attempts up to five
editions per run. Each draft has a $0.02 estimated spend ceiling, with a
$0.10 combined ceiling per run. A flagged draft can use two extra requests
within that ceiling, one revision using the original shortlist and one
recheck. Verification allows up to 1,000 output tokens, including model
reasoning. If an edition still has no verified story, it uses the validated
shortlist for a labeled headline edition, or rotates through eligible
publishers if no valid shortlist is available. Days with fewer than two
eligible records remain unpublished. Previously published editions stay frozen.

A dedicated bot job commits the validated projection to `main` and starts
the Pages workflow. The Pages release verifies the live revisions.
Serialized collection runs resolve `main` when collection begins, not at
trigger time. Publication checks out that exact collection revision. It can
rebase over unrelated code changes, but refuses to combine a staged release
with newer changes under `data/public/`. If that happens, dispatch a fresh
collection run to restore the checkpoint and stage against current `main`;
do not force-push or rerun the old attempt. GitHub can
delay or drop scheduled runs. The next available slot can recover earlier
eligible editions within the three-day window. To backfill an earlier day, dispatch **Scheduled
news collection** with `review=true` and the explicit closed date.
The separate Luna workflow still produces a private draft for one perspective.
[GitHub Actions scheduling](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

## Review a scheduled edition

For diagnostics or an explicit editorial correction, use the encrypted
bundle from the run. This optional process is separate from the normal bot
publication.

Use the same review key and download procedure above. The nightly bundle's
`collection/public/` directory contains the exact candidate metadata and
coverage used for the drafts. Read `digest-plan.json` for disposition by
perspective. Review the prose, verification findings and cited publishers
in each available `luna-runs/DAY/PERSPECTIVE/` folder. Older bundles omit the
day directory. If synthesis output fails
validation, the encrypted bundle may include `unvalidated-draft.json`.
Treat that file as a private candidate. Repair the prose, labels or source
lists in a separate copy alongside its original journal and frozen snapshot.

Stage the explicitly reviewed draft or drafts against the current checked-out
catalog. Use one `--draft` per approved edition. Omit `--draft` for a
metadata-only release.

```sh
python -m newsagg.review_release --bundle REVIEW_DIR \
  --draft REVIEW_DIR/luna-runs/PERSPECTIVE/reviewed.json \
  --output .local/reviewed-release
node scripts/validate-catalog.cjs .local/reviewed-release/catalog
```

The command checks that each draft belongs to the bundle’s input revision.
It preserves separately reviewed items and ABOUT annotations, keeps the
latest actual collection report when a later run only reports idle, and
validates the merged publication. The new output directory contains
`data-public/` and a static `catalog/` preview. The command leaves the
checkout and bundle untouched and makes no model or network requests.

Review the staged metadata and digest diff before copying the three approved
files from `data-public/` into `data/public/`. If a newer reviewed commit
arrives, stage again against the updated checkout in a fresh output directory.
Commit the approved files through the normal Pages release. The reader shows
the story before expandable sources and provenance.

### Confirm the operating state

```sh
gh run list --workflow news-cycle.yml --event schedule --limit 5
gh run list --workflow news-cycle.yml --event workflow_dispatch --limit 5
gh run list --workflow pages.yml --branch main --event push --limit 5
```

Check the collector run for the per-perspective release outcomes and the data
commit SHA. Match that SHA to the Pages run and check the final deployed
revision. Collection and deployment are recorded as separate workflow runs.
The public site uses a 2,000-edition digest index.
