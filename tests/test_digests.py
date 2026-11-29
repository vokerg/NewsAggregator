from copy import deepcopy
from datetime import date, timedelta
import unittest

from newsagg.digests import freeze_digest, project_digests
from newsagg.models import ValidationError


REVISION = "data-" + "a" * 24


def item(id_, published, *, first_seen="2026-10-25T12:00:00Z", perspective="dk-media"):
    return {
        "id": id_, "published_at": published, "first_seen_at": first_seen,
        "perspective_ids": [perspective], "original_url": "https://example.org/" + id_,
    }


def freeze(items, groups=None, *, day="2026-10-25", frozen_at="2026-10-26T00:00:00Z"):
    return freeze_digest(items, day=day, perspective="dk-media", timezone_name="Europe/Copenhagen",
                         frozen_at=frozen_at, revision=REVISION, coverage="partial",
                         groups=groups if groups is not None else [])


def archive(digest):
    return {"schema_version": 1, "digests": [digest]}


class DigestTests(unittest.TestCase):
    def test_closed_dst_fall_day_and_late_arrival(self):
        items = [
            item("before", "2026-10-24T21:59:59Z"),
            item("start", "2026-10-24T22:00:00Z"),
            item("last", "2026-10-25T22:59:59Z"),
            item("end", "2026-10-25T23:00:00Z"),
            item("undated", None),
            item("late", "2026-10-25T22:00:00Z", first_seen="2026-10-26T00:00:01Z"),
            item("different-view", "2026-10-25T12:00:00Z", perspective="ru-state-media"),
        ]
        groups = [{"label": "Topic", "item_ids": ["start", "last"]}]
        digest = freeze(items, groups)
        self.assertEqual(digest["window_start"], "2026-10-24T22:00:00Z")
        self.assertEqual(digest["window_end"], "2026-10-25T23:00:00Z")
        self.assertEqual([i["id"] for i in digest["inputs"]], ["last", "start", "undated"])
        _, initial = project_digests(archive(digest), items)

        # A later archive can include more rows and supply a previously unknown date.
        later = [dict(row) for row in items]
        later[4]["published_at"] = "2026-10-24T12:00:00Z"
        later.append(item("another-late", "2026-10-25T12:00:00Z", first_seen="2026-10-26T01:00:00Z"))
        _, published_again = project_digests(archive(digest), later)
        self.assertEqual(initial, published_again)
        self.assertEqual(published_again[0]["input_revision"], REVISION)
        self.assertEqual(published_again[0]["items"][1]["original_url"], "https://example.org/start")

    def test_spring_day_and_open_window_rejection(self):
        digest = freeze([], day="2026-03-29", frozen_at="2026-03-29T22:00:00Z")
        self.assertEqual(digest["window_start"], "2026-03-28T23:00:00Z")
        self.assertEqual(digest["window_end"], "2026-03-29T22:00:00Z")
        self.assertEqual(digest["groups"], [])
        with self.assertRaises(ValidationError):
            freeze([], day="2026-03-29", frozen_at="2026-03-29T21:59:59Z")

    def test_archive_keeps_more_than_120_closed_editions(self):
        days = [(date(2026, 1, 1) + timedelta(days=offset)).isoformat()
                for offset in range(121)]
        snapshots = [freeze([], day=day, frozen_at="2026-10-26T00:00:00Z") for day in days]
        index, entries = project_digests({"schema_version": 1, "digests": snapshots}, [])
        self.assertEqual(len(entries), 121)
        self.assertEqual(index["entries"][-1]["day"], days[0])

    def test_rejects_unknown_cross_perspective_and_duplicate_citations(self):
        items = [
            item("dk", "2026-10-25T12:00:00Z"),
            item("ru", "2026-10-25T12:00:00Z", perspective="ru-independent-media"),
        ]
        for bad_ids in (["unknown"], ["ru"], ["dk", "dk"]):
            with self.subTest(bad_ids=bad_ids), self.assertRaises(ValidationError):
                freeze(items, [{"label": "Topic", "item_ids": bad_ids}])

        digest = freeze(items, [{"label": "Topic", "item_ids": ["dk"]}])
        corrupted = deepcopy(digest)
        corrupted["window_end"] = "2026-10-26T00:00:00Z"
        with self.assertRaises(ValidationError):
            project_digests(archive(corrupted), items)
        with self.assertRaises(ValidationError):
            project_digests({"schema_version": 1, "digests": [digest, digest]}, items)


if __name__ == "__main__":
    unittest.main()
