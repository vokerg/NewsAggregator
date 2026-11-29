from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from newsagg.__main__ import FixtureFetcher
from newsagg.adapters import Candidate
from newsagg.digests import freeze_digest
from newsagg.models import ValidationError, load_registry
from newsagg.publish import _load_rows, catalog_revision
from newsagg.review_release import stage_release
from newsagg.runtime import _read_items, _write_items, make_item, run


FIXTURES = Path(__file__).parent / "fixtures"


class ReviewReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bundle = self.root / "bundle"
        self.base = self.root / "reviewed"
        self.base.mkdir()
        self.registry = FIXTURES / "registry.json"
        self.zone, configured = load_registry(self.registry)
        self.sources = {source.source_id: source for source in configured}
        candidate = self.bundle / "collection"
        observed_at = datetime(2026, 11, 18, 8, tzinfo=timezone.utc)
        run(configured, FixtureFetcher(FIXTURES / "fixtures-map.json"), candidate,
            now=observed_at, timezone_name=self.zone)
        self.incoming = candidate / "public"
        rows = _read_items(self.incoming / "items.ndjson")
        first = next(iter(rows.values()))
        self.annotated = {**first, "about_country_codes": ["UA"]}
        self.newer = make_item(configured[0], Candidate(
            "https://news.example.org/stories/operator-review", "Reviewed separately", None,
        ), datetime(2026, 11, 20, tzinfo=timezone.utc), "not_requested", None, None)
        _write_items(self.base / "items.ndjson", {
            self.annotated["item_id"]: self.annotated, self.newer["item_id"]: self.newer,
        })

        report = json.loads((self.incoming / "status.json").read_bytes())
        report.update(total_item_count=2)
        (self.base / "status.json").write_text(json.dumps(report), encoding="utf-8")
        report.update(status="idle", run_at="2026-11-19T08:00:00Z", total_item_count=len(rows))
        for row in report["sources"].values():
            row.update(status="idle", discovered=0, extracted=0, skipped=0, error_code=None)
        (self.incoming / "status.json").write_text(json.dumps(report), encoding="utf-8")
        (self.base / "digests.json").write_text('{"schema_version": 1, "digests": []}', encoding="utf-8")

        eligible = _load_rows(self.incoming / "items.ndjson", self.sources)
        self.snapshot = freeze_digest(
            eligible, day="2026-11-18", perspective="dk-media", timezone_name=self.zone,
            frozen_at="2026-11-19T08:00:00Z", revision=catalog_revision(eligible, "idle"),
            coverage="idle", groups=[],
        )
        self.draft = self.write_draft("valid")

    def write_draft(self, name, *, revision=None):
        root = self.bundle / name
        root.mkdir()
        frozen = dict(self.snapshot)
        if revision:
            frozen["input_revision"] = revision
        id_ = frozen["inputs"][0]["id"]
        synthesis = {"model": "gpt-6-luna", "prompt_version": "fixture-v1",
                     "shortlist": [id_], "body_item_ids": []}
        document = {"schema_version": 1, "digests": [{
            **frozen, "synthesis": synthesis,
            "groups": [{"label": "Reviewed topic", "summary": "Reviewed prose.", "item_ids": [id_]}],
        }]}
        journal = {**synthesis, "body_status": {id_: "unavailable"}}
        for filename, data in (("draft.json", document), ("snapshot.json", frozen), ("run.json", journal)):
            (root / filename).write_text(json.dumps(data), encoding="utf-8")
        return root / "draft.json"

    def test_stages_bundle_with_newer_reviewed_items_and_last_active_coverage(self):
        unchanged = {path: path.read_bytes() for path in self.base.iterdir()}
        output = self.root / "release"
        result = stage_release(self.bundle, self.base, self.registry, output, [self.draft])
        rows = _read_items(output / "data-public/items.ndjson")
        prior_ids = list(_read_items(self.base / "items.ndjson"))
        self.assertEqual(list(rows)[:len(prior_ids)], prior_ids)
        self.assertEqual(rows[self.annotated["item_id"]]["about_country_codes"], ["UA"])
        self.assertEqual(rows[self.newer["item_id"]], self.newer)
        self.assertEqual(result["total_items"], 5)
        self.assertEqual(result["coverage_status"], "ok")
        index = json.loads((output / "catalog/digests/index.json").read_bytes())
        self.assertEqual(len(index["entries"]), 1)
        self.assertEqual({path: path.read_bytes() for path in self.base.iterdir()}, unchanged)
        with self.assertRaisesRegex(ValidationError, "already exists"):
            stage_release(self.bundle, self.base, self.registry, output, [])

    def test_mismatched_bundle_revision_does_not_leave_a_partially_approved_release(self):
        invalid = self.write_draft("different-revision", revision="data-" + "0" * 24)
        output = self.root / "release"
        with self.assertRaisesRegex(ValidationError, "does not belong"):
            stage_release(self.bundle, self.base, self.registry, output, [self.draft, invalid])
        self.assertFalse(output.exists())
        self.assertEqual(json.loads((self.base / "digests.json").read_bytes())["digests"], [])
