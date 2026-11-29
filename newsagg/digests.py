"""Frozen, editor-selected daily digests of public article metadata."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .models import ValidationError, check_public_text, parse_timestamp, utc_iso

MAX_DIGESTS = 120
MAX_INPUTS = 500
MAX_GROUPS = 12
MAX_SELECTED = 48
PERSPECTIVE = re.compile(r"[a-z][a-z0-9-]{0,79}")
REVISION = re.compile(r"data-[0-9a-f]{24}")
COVERAGE = {"unknown", "partial", "ok", "failed", "idle"}
SNAPSHOT_KEYS = {
    "day", "perspective_id", "timezone", "window_start", "window_end",
    "frozen_at", "input_revision", "coverage_status", "inputs", "groups",
}


def _window(day: str, timezone_name: str) -> tuple[str, str]:
    local_day = date.fromisoformat(day)
    if local_day.isoformat() != day:
        raise ValidationError("invalid digest day")
    zone = ZoneInfo(timezone_name)
    return tuple(utc_iso(datetime.combine(d, time.min, zone)) for d in (
        local_day, local_day + timedelta(days=1)
    ))


def freeze_digest(items: list[dict], *, day: str, perspective: str,
                  timezone_name: str, frozen_at: str, revision: str,
                  coverage: str, groups: list[dict]) -> dict:
    """Capture eligible inputs once. Future releases reuse this record."""
    start, end = _window(day, timezone_name)
    inputs = []
    for item in items:
        timestamp = item["published_at"] or item["first_seen_at"]
        if (perspective in item["perspective_ids"] and start <= timestamp < end
                and item["first_seen_at"] <= frozen_at):
            inputs.append({"id": item["id"], "timestamp": timestamp})
    snapshot = {
        "day": day, "perspective_id": perspective, "timezone": timezone_name,
        "window_start": start, "window_end": end, "frozen_at": frozen_at,
        "input_revision": revision, "coverage_status": coverage,
        "inputs": sorted(inputs, key=lambda entry: entry["id"]), "groups": groups,
    }
    project_digests({"schema_version": 1, "digests": [snapshot]}, items)
    return snapshot


def _fields(value: object, fields: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == fields


def project_digests(document: dict, items: list[dict]) -> tuple[dict, list[dict]]:
    """Validate stored snapshots and resolve evidence through the public archive."""
    if (not _fields(document, {"schema_version", "digests"})
            or type(document["schema_version"]) is not int or document["schema_version"] != 1
            or not isinstance(document["digests"], list)
            or len(document["digests"]) > MAX_DIGESTS):
        raise ValidationError("invalid digest archive")
    by_id = {item["id"]: item for item in items}
    entries = []
    keys = set()
    for snapshot in document["digests"]:
        if not _fields(snapshot, SNAPSHOT_KEYS):
            raise ValidationError("invalid digest fields")
        day, perspective, zone = (
            snapshot["day"], snapshot["perspective_id"], snapshot["timezone"]
        )
        start, end = _window(day, zone)
        frozen = snapshot["frozen_at"]
        if ((day, perspective) in keys or not PERSPECTIVE.fullmatch(perspective)
                or (snapshot["window_start"], snapshot["window_end"]) != (start, end)
                or parse_timestamp(frozen) != frozen or frozen < end
                or not REVISION.fullmatch(snapshot["input_revision"])
                or snapshot["coverage_status"] not in COVERAGE):
            raise ValidationError("invalid digest window, coverage or provenance")
        keys.add((day, perspective))
        inputs = snapshot["inputs"]
        if not isinstance(inputs, list) or len(inputs) > MAX_INPUTS:
            raise ValidationError("invalid digest inputs")
        permitted = set()
        for entry in inputs:
            if not _fields(entry, {"id", "timestamp"}):
                raise ValidationError("invalid digest input fields")
            item = by_id.get(entry["id"])
            timestamp = entry["timestamp"]
            if (item is None or entry["id"] in permitted or perspective not in item["perspective_ids"]
                    or timestamp not in (item["published_at"], item["first_seen_at"])
                    or not start <= timestamp < end or item["first_seen_at"] > frozen):
                raise ValidationError("digest input is unavailable, duplicated or outside its snapshot")
            permitted.add(entry["id"])
        groups = snapshot["groups"]
        if not isinstance(groups, list) or len(groups) > MAX_GROUPS:
            raise ValidationError("invalid digest groups")
        selected = set()
        labels = set()
        for group in groups:
            if not _fields(group, {"label", "item_ids"}):
                raise ValidationError("invalid digest group fields")
            label, ids = group["label"], group["item_ids"]
            if (not isinstance(label, str) or check_public_text(label, 120) != label
                    or not label or label in labels or not isinstance(ids, list)
                    or not 1 <= len(ids) <= MAX_SELECTED or len(set(ids)) != len(ids)
                    or not set(ids) <= permitted or selected.intersection(ids)):
                raise ValidationError("invalid digest topic or evidence IDs")
            labels.add(label)
            selected.update(ids)
        if len(selected) > MAX_SELECTED:
            raise ValidationError("digest exceeds selected item bound")
        entries.append({**snapshot, "items": [by_id[id_] for id_ in sorted(selected)]})
    entries.sort(key=lambda entry: (entry["day"], entry["perspective_id"]), reverse=True)
    payload = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    revision = "digests-" + hashlib.sha256(payload.encode()).hexdigest()[:24]
    index = {
        "schema_version": 1, "revision": revision,
        "entries": [{key: entry[key] for key in ("day", "perspective_id")} for entry in entries],
    }
    return index, [{"schema_version": 1, "revision": revision, **entry} for entry in entries]


def main() -> None:
    # The freezer uses the same metadata and revision calculation as publishing.
    from .publish import _coverage, _load_rows, catalog_revision, load_registry

    parser = argparse.ArgumentParser(description="Freeze reviewed topic selections for one closed day")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("config/sources.json"))
    parser.add_argument("--status", type=Path)
    parser.add_argument("--day", required=True)
    parser.add_argument("--topics", type=Path, required=True, help="Map of perspective IDs to topic groups")
    args = parser.parse_args()
    zone, registry = load_registry(args.registry)
    sources = {source.source_id: source for source in registry}
    items = _load_rows(args.archive, sources)
    coverage = _coverage(args.status, sources, zone, len(items))
    revision = catalog_revision(items, coverage)
    topics = json.loads(args.topics.read_text(encoding="utf-8"))
    if not isinstance(topics, dict) or len(topics) > MAX_DIGESTS:
        raise ValidationError("invalid perspective selection")
    now = utc_iso(datetime.now(timezone.utc))
    snapshots = [
        freeze_digest(items, day=args.day, perspective=perspective, timezone_name=zone,
                      frozen_at=now, revision=revision, coverage=coverage, groups=groups)
        for perspective, groups in sorted(topics.items())
    ]
    print(json.dumps({"schema_version": 1, "digests": snapshots}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
