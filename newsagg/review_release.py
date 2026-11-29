"""Stage a release from an explicitly reviewed, decrypted nightly bundle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from .digests import project_digests
from .llm_digest import approve
from .models import ValidationError, load_registry
from .publish import _coverage, _load_rows, catalog_revision, publish
from .scheduled import seed_archive


def _read_report(path: Path, sources: dict, zone: str, item_count: int) -> dict:
    _coverage(path, sources, zone, item_count)
    return json.loads(path.read_text(encoding="utf-8"))


def stage_release(bundle: Path, base: Path, registry: Path, output: Path,
                  drafts: list[Path]) -> dict:
    """Assemble reviewed data and a preview without modifying either input."""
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
            candidate = json.loads(draft.read_text(encoding="utf-8"))
            project_digests(candidate, candidate_rows)
            if len(candidate["digests"]) != 1 or candidate["digests"][0]["input_revision"] != revision:
                raise ValidationError("reviewed draft does not belong to this bundle revision")
            approve(draft, digests, rows, replace=False)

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
    parser.add_argument("--base", type=Path, default=Path("data/public"))
    parser.add_argument("--registry", type=Path, default=Path("config/sources.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = stage_release(args.bundle, args.base, args.registry, args.output, args.draft)
    except (ValidationError, OSError, ValueError, TypeError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, ValidationError) else "check the bundle and destination"
        parser.exit(1, f"review release rejected ({type(exc).__name__}): {reason}\n")
    print(json.dumps({"output": str(args.output), "items": manifest["total_items"],
                      "coverage": manifest["coverage_status"], "revision": manifest["revision"]}))


if __name__ == "__main__":
    main()
