"""Stage a release from a collected bundle and validated digests."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import shutil
import tempfile

from .digests import PERSPECTIVE, _evidence_ids, freeze_digest, project_digests
from .llm_digest import MAX_SHORTLIST, MAX_STORY_PARAGRAPHS, approve
from .models import ValidationError, load_registry, utc_iso
from .publish import _coverage, _load_rows, catalog_revision, publish
from .scheduled import seed_archive


def _read_report(path: Path, sources: dict, zone: str, item_count: int) -> dict:
    _coverage(path, sources, zone, item_count)
    return json.loads(path.read_text(encoding="utf-8"))


def _approve_bundle_draft(draft: Path, digests: Path, candidate_rows: list[dict],
                          rows: list[dict], revision: str, *,
                          expected_key: tuple[str, str] | None = None) -> None:
    candidate = json.loads(draft.read_text(encoding="utf-8"))
    project_digests(candidate, candidate_rows)
    if len(candidate["digests"]) != 1 or candidate["digests"][0]["input_revision"] != revision:
        raise ValidationError("reviewed draft does not belong to this bundle revision")
    edition = candidate["digests"][0]
    if expected_key is not None:
        if (edition["day"], edition["perspective_id"]) != expected_key:
            raise ValidationError("draft does not match the planned edition")
        if sum(len(group["item_ids"]) for group in edition["groups"]) < 2:
            raise ValidationError("automatic synthesis requires multiple citations")
        if len(edition["groups"]) > MAX_STORY_PARAGRAPHS:
            raise ValidationError("automatic synthesis exceeds the paragraph limit")
    approve(draft, digests, rows, replace=False)


def _fallback_headlines(root: Path, snapshot: dict, rows: list[dict]) -> list[str]:
    eligible = {entry["id"] for entry in snapshot["inputs"]}
    try:
        journal = json.loads((root / "run.json").read_text(encoding="utf-8"))
        keys = ("day", "perspective_id", "input_revision", "window_start", "window_end")
        if all(journal[key] == snapshot[key] for key in keys):
            ids = journal["shortlist"]
            _evidence_ids(ids, eligible, required=True)
            if 2 <= len(ids) <= MAX_SHORTLIST:
                return ids
    except (ValidationError, OSError, ValueError, TypeError, KeyError):
        pass
    by_source: dict[str, list[str]] = {}
    for row in rows:
        if row["id"] in eligible:
            by_source.setdefault(row["source_id"], []).append(row["id"])
    return [ids[rank] for rank in range(MAX_SHORTLIST) for ids in by_source.values()
            if rank < len(ids)][:MAX_SHORTLIST]


def _stage_automatic_editions(bundle: Path, digests: Path, candidate_rows: list[dict],
                              rows: list[dict], zone: str, coverage: str, revision: str) -> None:
    plan = bundle / "digest-plan.json"
    if not plan.exists():
        return
    existing = json.loads(digests.read_text(encoding="utf-8"))
    published = {(entry["day"], entry["perspective_id"]) for entry in existing["digests"]}
    for entry in json.loads(plan.read_text(encoding="utf-8")):
        day, perspective = entry["day"], entry["perspective"]
        key = day, perspective
        if not PERSPECTIVE.fullmatch(perspective) or date.fromisoformat(day).isoformat() != day:
            raise ValidationError("invalid planned edition")
        if entry["reason"] or key in published:
            print(f"{day} {perspective}: {'already published' if key in published else entry['reason']}")
            continue
        root = bundle / "luna-runs" / day / perspective
        if not root.is_dir():
            root = bundle / "luna-runs" / perspective  # Earlier single-day bundles.
        draft, verification = root / "draft.json", root / "verification.json"
        # The model's verifier is one gate. Provenance and citation checks
        # run again in the same approval path used by the manual tool.
        if draft.is_file() and verification.is_file():
            try:
                if json.loads(verification.read_text(encoding="utf-8")) == {"issues": []}:
                    _approve_bundle_draft(draft, digests, candidate_rows, rows, revision,
                                          expected_key=key)
                    published.add(key)
                    print(f"{day} {perspective}: model digest")
                    continue
            except (ValidationError, OSError, ValueError, TypeError, KeyError):
                print(f"{day} {perspective}: model draft failed publication checks")
        snapshot = freeze_digest(
            candidate_rows, day=day, perspective=perspective, timezone_name=zone,
            frozen_at=utc_iso(datetime.now(timezone.utc)), revision=revision,
            coverage=coverage, groups=[],
        )
        if len(snapshot["inputs"]) < 2:
            print(f"{day} {perspective}: fewer than two eligible articles")
            continue
        headline_ids = _fallback_headlines(root, snapshot, candidate_rows)
        snapshot["groups"] = [{"label": "Publisher headlines", "item_ids": headline_ids}]
        archive = json.loads(digests.read_text(encoding="utf-8"))
        archive["digests"].append(snapshot)
        project_digests(archive, rows)
        digests.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        published.add(key)
        print(f"{day} {perspective}: headline edition")


def stage_release(bundle: Path, base: Path, registry: Path, output: Path,
                  drafts: list[Path], *, automatic: bool = False) -> dict:
    """Assemble public data and a preview without modifying either input."""
    if output.exists() or output.is_symlink():
        raise ValidationError("review release output already exists")
    zone, configured = load_registry(registry)
    sources = {source.source_id: source for source in configured}
    incoming = bundle / "collection" / "public"
    candidate_archive = incoming / "items.ndjson"
    candidate_rows = _load_rows(candidate_archive, sources)
    prior_rows = _load_rows(base / "items.ndjson", sources)
    report = _read_report(incoming / "status.json", sources, zone, len(candidate_rows))
    revision = catalog_revision(candidate_rows, report["status"])
    reports = [report]
    if (base / "status.json").exists():
        reports.append(_read_report(base / "status.json", sources, zone, len(prior_rows)))

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".review-release-", dir=output.parent) as temporary:
        stage = Path(temporary) / "release"
        data = stage / "data-public"
        data.mkdir(mode=0o700, parents=True)
        archive, status, digests = (data / name for name in ("items.ndjson", "status.json", "digests.json"))
        shutil.copyfile(candidate_archive, archive)
        shutil.copyfile(base / "digests.json", digests)
        seed_archive(base / "items.ndjson", archive, preserve_review_order=True)
        rows = _load_rows(archive, sources)
        # Idle means there was no source attempt. Keep the latest actual attempt when available.
        latest = max(reports, key=lambda entry: (entry["status"] != "idle", entry["run_at"]))
        status.write_text(json.dumps({**latest, "total_item_count": len(rows)}, indent=2) + "\n",
                          encoding="utf-8")

        for draft in drafts:
            _approve_bundle_draft(draft, digests, candidate_rows, rows, revision)
        if automatic:
            _stage_automatic_editions(bundle, digests, candidate_rows, rows, zone,
                                      report["status"], revision)

        manifest = publish(archive, registry, stage / "catalog", status=status, digests=digests)
        # Claim the destination after validation so concurrent staging cannot replace it.
        output.mkdir(mode=0o700)
        try:
            stage.rename(output)
        except OSError:
            output.rmdir()
            raise
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="root of the decrypted nightly bundle")
    parser.add_argument("--draft", type=Path, action="append", default=[],
                        help="explicitly reviewed draft, repeat once for each released edition")
    parser.add_argument("--automatic", action="store_true", help="stage verified drafts or headline editions")
    parser.add_argument("--base", type=Path, default=Path("data/public"))
    parser.add_argument("--registry", type=Path, default=Path("config/sources.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.automatic and args.draft:
        parser.error("--automatic and --draft are mutually exclusive")
    try:
        manifest = stage_release(args.bundle, args.base, args.registry, args.output, args.draft,
                                 automatic=args.automatic)
    except (ValidationError, OSError, ValueError, TypeError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, ValidationError) else "check the bundle and destination"
        parser.exit(1, f"review release rejected ({type(exc).__name__}): {reason}\n")
    print(json.dumps({"output": str(args.output), "items": manifest["total_items"],
                      "coverage": manifest["coverage_status"], "revision": manifest["revision"]}))


if __name__ == "__main__":
    main()
