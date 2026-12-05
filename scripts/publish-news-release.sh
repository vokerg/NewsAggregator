#!/usr/bin/env bash
set -euo pipefail

release="$1"
base=$(git rev-parse HEAD)
files=(items.ndjson status.json digests.json)
(
  cd "$release"
  sha256sum --strict --check SHA256SUMS
)
for file in "${files[@]}"; do
  cp "$release/$file" "data/public/$file"
done

gh auth setup-git --hostname github.com
git add -- data/public/items.ndjson data/public/status.json data/public/digests.json
if ! git diff --cached --quiet; then
  git config user.name 'github-actions[bot]'
  git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
  git commit -m "data: publish news collection ($(date -u +%FT%TZ))"
  pushed=false
  for attempt in 1 2 3; do
    if ! git fetch origin main; then
      sleep "$((attempt * 3))"
      continue
    fi
    # The release is a complete validated projection, not a mergeable patch.
    # Never overwrite or combine a newer public dataset with this staged one.
    if ! git merge-base --is-ancestor "$base" origin/main ||
      ! git diff --quiet "$base" origin/main -- data/public; then
      echo '::error::Public release base changed. Dispatch a new run to stage against current main.'
      exit 1
    fi
    if git rebase origin/main; then
      python -m newsagg.publish --archive data/public/items.ndjson \
        --status data/public/status.json --digests data/public/digests.json \
        --output "$RUNNER_TEMP/publish-validation"
      if git push origin HEAD:main; then
        pushed=true
        echo "Published data commit $(git rev-parse HEAD)."
        break
      fi
    else
      git rebase --abort 2>/dev/null || true
    fi
    sleep "$((attempt * 3))"
  done
  if [[ "$pushed" != true ]]; then
    echo '::error::Could not publish the staged release to main.'
    exit 1
  fi
fi

# A bot push does not start push-triggered workflows. On a no-op, this also
# recovers a missed Pages dispatch for the current main commit.
git fetch origin main
sha=$(git rev-parse origin/main)
covered=$(gh run list --workflow pages.yml --branch main --commit "$sha" --limit 10 \
  --json status,conclusion,event \
  --jq 'any(.[]; (.event == "push" or .event == "workflow_dispatch") and
                 (.status != "completed" or .conclusion == "success"))')
if [[ "$covered" == true ]]; then
  echo "Pages already covers $sha."
else
  gh workflow run pages.yml --ref main
fi
