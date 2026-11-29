from datetime import datetime
import tempfile
from pathlib import Path
import unittest

from newsagg.__main__ import FixtureFetcher
from newsagg.models import load_registry
from newsagg.runtime import _read_items, _write_items, run
from newsagg.scheduled import digest_plan, seed_archive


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
            _write_items(reviewed, {id_: observed[id_] for id_ in ids[:2]})
            _write_items(archive, {id_: observed[id_] for id_ in ids[1:]})
            seed_archive(reviewed, archive)
            second = run(registry, fetcher, root, now=first, timezone_name=zone)

            self.assertEqual(second["status"], "idle")
            self.assertEqual(_read_items(archive), observed)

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
            paths = (root / "public/items.ndjson", root / "public/status.json",
                     registry_path, published)
            plan = digest_plan(*paths, dispatched, freeze, "dk-media")
            self.assertEqual(plan["day"], "2026-11-17")
            self.assertGreater(plan["input_count"], 0)
            self.assertEqual(plan["reason"], "")
            self.assertEqual(digest_plan(*paths, dispatched, freeze, "ua-media")["reason"],
                             "no eligible records")

            published.write_text(
                '{"digests": [{"day": "2026-11-17", "perspective_id": "dk-media"}]}',
                encoding="utf-8",
            )
            self.assertEqual(digest_plan(*paths, dispatched, freeze, "dk-media")["reason"],
                             "already published")
