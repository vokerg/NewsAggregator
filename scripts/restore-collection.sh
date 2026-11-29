#!/usr/bin/env bash
set -euo pipefail

runs=$(gh run list --workflow news-cycle.yml --branch main --status completed --limit 30 \
  --json databaseId --jq '.[].databaseId')
for run in $runs; do
  artifacts=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run/artifacts?name=collection-checkpoint" \
    --jq '.artifacts[] | .expired')
  if [[ "$artifacts" == false ]]; then
    download=$(mktemp -d "$RUNNER_TEMP/checkpoint.XXXXXX")
    gh run download "$run" --name collection-checkpoint --dir "$download"
    gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 0 \
      --output "$download/checkpoint.tar.gz" --decrypt "$download/checkpoint.gpg" \
      <<< "$COLLECTION_CHECKPOINT_KEY"
    tar -xzf "$download/checkpoint.tar.gz" -C "$RUNNER_TEMP"
    echo "Restored collection checkpoint from run $run."
    exit 0
  fi
  uploaded=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run/jobs" --jq '
    any(.jobs[].steps[]; .name == "Upload collection checkpoint" and .conclusion == "success")')
  if [[ "$artifacts" == true || "$uploaded" == true ]]; then
    echo "::error::Collection checkpoint from run $run is unavailable. Recover it before resuming."
    exit 1
  fi
done

echo 'Starting from the reviewed archive.'
