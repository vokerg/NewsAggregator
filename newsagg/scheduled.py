"""Prepare the collector checkpoint and choose a closed, unpublished digest day."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .digests import freeze_digest
from .models import ValidationError, load_registry, utc_iso
from .publish import _coverage, _load_rows, catalog_revision
from .runtime import _merge, _read_items, _write_items

RECOVERY_DAYS = 3
MAX_EDITIONS_PER_RUN = 5


def seed_archive(reviewed: Path, checkpoint: Path, *, preserve_review_order: bool = False) -> None:
    reviewed_items = _read_items(reviewed)
    collected_items = _read_items(checkpoint)
    for id_, item in reviewed_items.items():
        collected = collected_items.get(id_)
        collected_items[id_] = _merge(item, collected) if collected is not None else item
    if preserve_review_order:
        in_review_order = {id_: collected_items[id_] for id_ in reviewed_items}
        collected_items = {**in_review_order, **collected_items}
    _write_items(checkpoint, collected_items, sort_ids=not preserve_review_order)


def digest_plans(archive: Path, status: Path, registry: Path, published: Path,
                 dispatched_at: datetime, freeze_at: datetime, *,
                 day: str | None = None, recover: bool = False) -> list[dict]:
    if dispatched_at.utcoffset() is None:
        raise ValidationError("dispatch timestamp requires a timezone")
    zone, configured = load_registry(registry)
    sources = {source.source_id: source for source in configured}
    perspectives = sorted({p for source in configured if source.enabled
                           and source.rights_profile != "local_only" for p in source.perspective_ids})
    local_day = dispatched_at.astimezone(ZoneInfo(zone)).date()
    requested = date.fromisoformat(day) if day else local_day - timedelta(days=1)
    if requested >= local_day:
        raise ValidationError("requested digest day has not closed")
    days = [(requested - timedelta(days=offset)).isoformat()
            for offset in range(RECOVERY_DAYS if recover and day is None else 1)]
    rows = _load_rows(archive, sources)
    coverage = _coverage(status, sources, zone, len(rows))
    revision = catalog_revision(rows, coverage)
    existing = json.loads(published.read_text(encoding="utf-8"))["digests"]
    published_keys = {(entry["day"], entry["perspective_id"]) for entry in existing}
    plans = []
    remaining = MAX_EDITIONS_PER_RUN
    for selected_day, perspective in ((day, p) for day in days for p in perspectives):
        snapshot = freeze_digest(
            rows, day=selected_day, perspective=perspective, timezone_name=zone,
            frozen_at=utc_iso(freeze_at), revision=revision, coverage=coverage, groups=[],
        )
        count = len(snapshot["inputs"])
        reason = ""
        if (selected_day, perspective) in published_keys:
            reason = "already published"
        elif coverage == "failed":
            reason = "collection failed"
        elif count == 0:
            reason = "no eligible records"
        elif count == 1:
            reason = "only one eligible record"
        elif remaining == 0:
            reason = "deferred to the next run"
        else:
            remaining -= 1
        plans.append({"day": selected_day, "perspective": perspective, "input_count": count,
                      "coverage": coverage, "reason": reason})
    return plans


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
    plan.add_argument("--day", help="Explicit closed day for manual backfill")
    plan.add_argument("--recover", action="store_true", help="Look for missed editions across recent closed days")
    args = parser.parse_args()
    if args.command == "seed":
        seed_archive(args.reviewed, args.checkpoint)
    else:
        print(json.dumps(digest_plans(
            args.archive, args.status, args.registry, args.published,
            args.dispatched_at, datetime.now(tz=args.dispatched_at.tzinfo), day=args.day, recover=args.recover,
        )))


if __name__ == "__main__":
    main()
