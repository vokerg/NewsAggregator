from datetime import datetime
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from newsagg.__main__ import FixtureFetcher
from newsagg.models import ValidationError, load_registry
from newsagg.runtime import _read_items, _write_items, run
from newsagg.scheduled import digest_plans, seed_archive


class ScheduledNewsTest(unittest.TestCase):
    def test_collection_checkpoint_keeps_reviewed_items_and_source_cadence(self):
        fixtures = Path(__file__).parent / "fixtures"
        zone, registry = load_registry(fixtures / "registry.json")
        fetcher = FixtureFetcher(fixtures / "fixtures-map.json")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = datetime.fromisoformat("2026-11-18T08:00:00+00:00")
            run(registry, fetcher, root, now=first, timezone_name=zone)
            archive = root / "public/items.ndjson"
            observed = _read_items(archive)
            ids = sorted(observed)
            reviewed = root / "reviewed.ndjson"
            annotated = {**observed[ids[0]], "about_country_codes": ["UA"]}
            _write_items(reviewed, {ids[0]: annotated, ids[1]: observed[ids[1]]})
            _write_items(archive, {id_: observed[id_] for id_ in ids[1:]})
            seed_archive(reviewed, archive)
            second = run(registry, fetcher, root, now=first, timezone_name=zone)

            self.assertEqual(second["status"], "idle")
            self.assertEqual(_read_items(archive), {**observed, ids[0]: annotated})

    def test_dispatch_time_selects_the_closed_day_even_after_midnight_delay(self):
        fixtures = Path(__file__).parent / "fixtures"
        registry_path = fixtures / "registry.json"
        zone, registry = load_registry(registry_path)
        dispatched = datetime.fromisoformat("2026-11-17T23:17:00+00:00")
        freeze = datetime.fromisoformat("2026-11-19T08:00:00+00:00")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run(registry, FixtureFetcher(fixtures / "fixtures-map.json"),
                root, now=dispatched, timezone_name=zone)
            published = root / "digests.json"
            published.write_text('{"digests": []}', encoding="utf-8")
            configured = json.loads(registry_path.read_text())
            configured["sources"][1]["perspective_ids"].append("ua-media")
            review_registry = root / "registry.json"
            review_registry.write_text(json.dumps(configured), encoding="utf-8")
            paths = (root / "public/items.ndjson", root / "public/status.json",
                     review_registry, published)
            danish, ukrainian = digest_plans(*paths, dispatched, freeze)
            self.assertEqual(danish["day"], "2026-11-17")
            self.assertEqual(danish["perspective"], "dk-media")
            self.assertGreater(danish["input_count"], 0)
            self.assertEqual(danish["reason"], "")
            self.assertEqual(ukrainian["perspective"], "ua-media")
            self.assertEqual(ukrainian["reason"], "no eligible records")

            published.write_text(
                '{"digests": [{"day": "2026-11-17", "perspective_id": "dk-media"}]}',
                encoding="utf-8",
            )
            self.assertEqual(digest_plans(*paths, dispatched, freeze)[0]["reason"],
                             "already published")
            earlier = digest_plans(*paths, dispatched, freeze, day="2026-11-16")
            self.assertEqual(earlier[0]["day"], "2026-11-16")
            with self.assertRaises(ValidationError):
                digest_plans(*paths, dispatched, freeze, day="2026-11-18")

            cutoff = datetime.fromisoformat("2026-11-19T08:00:00+00:00")
            published.write_text('{"digests": []}', encoding="utf-8")
            with patch("newsagg.scheduled.MAX_EDITIONS_PER_RUN", 1):
                caught_up = digest_plans(*paths, cutoff, freeze, recover=True)
            self.assertEqual(list(dict.fromkeys(entry["day"] for entry in caught_up)),
                             ["2026-11-18", "2026-11-17", "2026-11-16"])
            old = next(entry for entry in caught_up if entry["day"] == "2026-11-17"
                       and entry["perspective"] == "dk-media")
            self.assertEqual(old["reason"], "deferred to the next run")
            self.assertEqual(sum(not entry["reason"] for entry in caught_up), 1)
            explicit = digest_plans(*paths, cutoff, freeze, day="2026-11-17", recover=True)
            self.assertEqual({entry["day"] for entry in explicit}, {"2026-11-17"})
