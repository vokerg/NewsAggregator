"""Prepare the collector checkpoint and choose a closed, unpublished digest day."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .digests import freeze_digest
from .models import ValidationError, load_registry, utc_iso
from .publish import _coverage, _load_rows, catalog_revision
from .runtime import _merge, _read_items, _write_items


def seed_archive(reviewed: Path, checkpoint: Path) -> None:
    reviewed_items = _read_items(reviewed)
    collected_items = _read_items(checkpoint)
    for id_, item in reviewed_items.items():
        collected = collected_items.get(id_)
        collected_items[id_] = _merge(item, collected) if collected is not None else item
    _write_items(checkpoint, collected_items)


def digest_plan(archive: Path, status: Path, registry: Path, published: Path,
                dispatched_at: datetime, freeze_at: datetime, perspective: str) -> dict:
    zone, configured = load_registry(registry)
    sources = {source.source_id: source for source in configured}
    day = (dispatched_at.astimezone(ZoneInfo(zone)).date() - timedelta(days=1)).isoformat()
    rows = _load_rows(archive, sources)
    coverage = _coverage(status, sources, zone, len(rows))
    existing = json.loads(published.read_text(encoding="utf-8"))["digests"]
    snapshot = freeze_digest(
        rows, day=day, perspective=perspective, timezone_name=zone,
        frozen_at=utc_iso(freeze_at), revision=catalog_revision(rows, coverage),
        coverage=coverage, groups=[],
    )
    count = len(snapshot["inputs"])
    if any(entry["day"] == day and entry["perspective_id"] == perspective for entry in existing):
        reason = "already published"
    elif coverage == "failed":
        reason = "collection failed"
    elif count == 0:
        reason = "no eligible records"
    else:
        reason = ""
    return {"day": day, "input_count": count, "coverage": coverage, "reason": reason}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    seed = commands.add_parser("seed")
    seed.add_argument("reviewed", type=Path)
    seed.add_argument("checkpoint", type=Path)
    plan = commands.add_parser("plan")
    plan.add_argument("--archive", type=Path, required=True)
    plan.add_argument("--status", type=Path, required=True)
    plan.add_argument("--registry", type=Path, default=Path("config/sources.json"))
    plan.add_argument("--published", type=Path, default=Path("data/public/digests.json"))
    plan.add_argument("--dispatched-at", required=True, type=datetime.fromisoformat)
    plan.add_argument("--perspective", required=True)
    args = parser.parse_args()
    if args.command == "seed":
        seed_archive(args.reviewed, args.checkpoint)
    else:
        if args.dispatched_at.utcoffset() is None:
            raise ValidationError("dispatch timestamp requires a timezone")
        print(json.dumps(digest_plan(
            args.archive, args.status, args.registry, args.published,
            args.dispatched_at, datetime.now(tz=args.dispatched_at.tzinfo), args.perspective,
        )))


if __name__ == "__main__":
    main()
