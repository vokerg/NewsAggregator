from datetime import datetime, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from newsagg.adapters import Candidate
from newsagg.digests import freeze_digest
from newsagg.llm_digest import approve, generate, main, plan, selection_payload
from newsagg.models import ValidationError, load_registry
from newsagg.openai_digest import MODEL, OpenAIDigest
from newsagg.publish import _public_item, publish
from newsagg.runtime import make_item


class DigestExperimentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.registry = Path("tests/fixtures/registry.json")
        self.zone, registry = load_registry(self.registry)
        self.sources = {source.source_id: source for source in registry}
        source = registry[0]
        now = datetime(2026, 11, 18, 8, tzinfo=timezone.utc)
        rows = [
            make_item(source, Candidate(f"https://news.example.org/stories/item-{n}", f"Headline {n}", None),
                      now, "not_requested", None, None)
            for n in range(3)
        ]
        self.archive = self.root / "items.ndjson"
        self.archive.write_text("".join(json.dumps(row) + "\n" for row in rows))
        self.items = {row["item_id"]: _public_item(row, self.sources) for row in rows}
        self.ids = list(self.items)
        self.snapshot = freeze_digest(
            list(self.items.values()), day="2026-11-18", perspective="dk-media",
            timezone_name=self.zone, frozen_at="2026-11-19T10:00:00Z",
            revision="data-" + "a" * 24, coverage="partial", groups=[],
        )
        self.selection = selection_payload(self.snapshot, self.items, 8)

    def run_experiment(self, replies, verify=False, repair_budget=None):
        calls, fetched = [], []
        ids = self.ids

        class Client:
            def generate(_self, payload):
                calls.append(payload)
                value = replies[len(calls) - 1]
                if isinstance(value, Exception):
                    raise value
                return value, {"input_tokens": 100, "output_tokens": 25}

        class Fetcher:
            def get(_self, url, _source):
                fetched.append(url)
                return url, "<article><p>Never persist this fixture body.</p></article>"

        folder = self.root / "run"
        generate(self.snapshot, self.items, self.sources, client=Client(), fetcher=Fetcher(),
                 run_dir=folder, estimate=plan(self.snapshot, self.selection, verify),
                 verify=verify, selection=self.selection, repair_budget=repair_budget)
        return folder, calls, fetched

    def test_two_passes_only_fetch_shortlist_then_publish_reviewed_draft(self):
        source = self.items[self.ids[1]]
        output = {"groups": [{"label": "Local coverage", "summary": "The publisher emphasized local news.",
                              "item_ids": [source["id"]]}]}
        folder, calls, fetched = self.run_experiment([{"item_ids": [source["id"]]}, output])
        self.assertEqual(len(calls), 2)
        self.assertEqual(fetched, [source["original_url"]])
        self.assertNotIn("body", json.loads(calls[0]["input"])["articles"][0])
        self.assertIn("fixture body", json.loads(calls[1]["input"])["articles"][0]["body"])
        citation_schema = calls[1]["text"]["format"]["schema"]["properties"]["groups"]["items"]["properties"]["item_ids"]
        self.assertEqual(citation_schema["items"]["enum"], [source["id"]])
        for file in folder.iterdir():
            self.assertNotIn("fixture body", file.read_text())
        draft = folder / "draft.json"
        catalog = self.root / "digests.json"
        approve(draft, catalog, list(self.items.values()), False)
        version = catalog.read_bytes()
        approve(draft, catalog, list(self.items.values()), False)
        self.assertEqual(version, catalog.read_bytes())
        dest = self.root / "catalog"
        publish(self.archive, self.registry, dest, digests=catalog)
        result = json.loads((dest / "digests/2026-11-18/dk-media.json").read_text())
        self.assertEqual(result["groups"], output["groups"])
        self.assertEqual(result["synthesis"]["model"], MODEL)
        self.assertEqual(result["synthesis"]["body_item_ids"], [source["id"]])
        self.assertEqual(result["items"][0]["original_url"], source["original_url"])
        changed = json.loads(draft.read_text())
        changed["digests"][0]["synthesis"]["body_item_ids"] = []
        draft.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValidationError, "review changed"):
            approve(draft, catalog, list(self.items.values()), True)
        self.assertEqual(version, catalog.read_bytes())

    def test_hallucinated_ids_and_verifier_fail_closed(self):
        with self.assertRaises(ValidationError):
            self.run_experiment([{"item_ids": ["fabricated"]}])
        folder = self.root / "run"
        usage = json.loads((folder / "run.json").read_text())
        self.assertEqual(len(usage["passes"]), 1)
        self.assertFalse((folder / "draft.json").exists())
        with self.assertRaises(FileExistsError):
            self.run_experiment([{"item_ids": [self.ids[0]]}])

    def test_rejected_synthesis_can_be_repaired_privately_before_publication(self):
        groups = [
            {"label": "Repeated label", "summary": "First report.", "item_ids": [self.ids[0]]},
            {"label": "Repeated label", "summary": "Second report.", "item_ids": [self.ids[1]]},
        ]
        with self.assertRaisesRegex(ValidationError, "duplicate digest topic label"):
            self.run_experiment([{"item_ids": self.ids[:2]}, {"groups": groups}])
        folder = self.root / "run"
        self.assertFalse((folder / "draft.json").exists())
        unvalidated = folder / "unvalidated-draft.json"
        catalog = self.root / "digests.json"
        with self.assertRaises(ValidationError):
            approve(unvalidated, catalog, list(self.items.values()), False)
        self.assertFalse(catalog.exists())

        repair = json.loads(unvalidated.read_text())
        repair["digests"][0]["groups"][1]["label"] = "Second topic"
        reviewed = folder / "draft.json"
        reviewed.write_text(json.dumps(repair))
        approve(reviewed, catalog, list(self.items.values()), False)
        self.assertEqual(json.loads(catalog.read_text()), repair)

    def test_optional_pass_preserves_validated_draft_on_failure(self):
        answer = {"groups": [{"label": "Topic", "summary": "Publisher coverage.",
                              "item_ids": [self.ids[0]]}]}
        with self.assertRaisesRegex(ValidationError, "service unavailable"):
            self.run_experiment([{"item_ids": [self.ids[0]]}, answer,
                                 ValidationError("service unavailable")], verify=True)
        folder = self.root / "run"
        self.assertTrue((folder / "draft.json").exists())
        self.assertFalse((folder / "verification.json").exists())
        self.assertEqual(len(json.loads((folder / "run.json").read_text())["passes"]), 3)

    def test_budget_gate_precedes_key_and_network(self):
        args = ["--archive", str(self.archive), "--registry", str(self.registry),
                "run", "--day", "2026-11-18", "--perspective", "dk-media",
                "--status", str(self.root / "status.json"), "--live",
                "--max-usd", "0.0001"]
        with patch("newsagg.llm_digest._coverage", return_value="partial"),                 patch("newsagg.llm_digest.OpenAIDigest.generate") as send,                 patch("sys.stdout", new=io.StringIO()), patch("sys.stderr", new=io.StringIO()) as error:
            self.assertEqual(main(args), 1)
            self.assertIn("exceeds --max-usd", error.getvalue())
            send.assert_not_called()
        self.assertLess(Decimal(plan(self.snapshot, self.selection, True)["estimated_upper_usd"]), Decimal("0.02"))

    def test_flagged_draft_is_repaired_once_and_checked_again(self):
        original = {"groups": [{"label": "Coverage", "summary": "A disputed claim.", "item_ids": self.ids[:2]}]}
        repaired = {"groups": [{"label": "Coverage", "summary": "The outlet made a disputed claim.",
                                "item_ids": self.ids[:2]}]}
        folder, calls, fetched = self.run_experiment([
            {"item_ids": self.ids[:2]}, original, {"issues": ["Attribute the disputed claim."]},
            repaired, {"issues": []},
        ], verify=True, repair_budget=Decimal("0.02"))
        self.assertEqual(len(calls), 5)
        self.assertEqual(len(fetched), 2)
        self.assertEqual(json.loads(calls[3]["input"])["findings"], ["Attribute the disputed claim."])
        self.assertEqual(json.loads((folder / "draft.json").read_text())["digests"][0]["groups"],
                         repaired["groups"])
        self.assertEqual(json.loads((folder / "verification.json").read_text()), {"issues": []})

    def test_underfunded_repair_keeps_failed_verification(self):
        draft = {"groups": [{"label": "Coverage", "summary": "A disputed claim.", "item_ids": self.ids[:2]}]}
        with self.assertRaisesRegex(ValidationError, "remaining budget"):
            self.run_experiment([{"item_ids": self.ids[:2]}, draft, {"issues": ["Attribution"]}],
                                verify=True, repair_budget=Decimal("0.0001"))
        self.assertEqual(json.loads((self.root / "run/verification.json").read_text()),
                         {"issues": ["Attribution"]})


class ResponsesTransportTests(unittest.TestCase):
    def test_requests_structured_output_and_reads_usage(self):
        client = OpenAIDigest("test-credential")
        payload = client.request_payload("instructions", {"articles": []}, {"type": "object"},
                                         "selection", 100)
        wire = {"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": '{"item_ids":[]}'}]},
        ], "usage": {"input_tokens": 15, "output_tokens": 5}}
        with patch.object(client._opener, "open", return_value=io.BytesIO(json.dumps(wire).encode())) as send:
            output, usage = client.generate(payload)
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
            self.assertEqual(json.loads(request.data)["text"]["format"]["type"], "json_schema")
            self.assertFalse(json.loads(request.data)["store"])
            self.assertEqual(output, {"item_ids": []})
            self.assertEqual(usage, {"input_tokens": 15, "output_tokens": 5})


if __name__ == "__main__":
    unittest.main()
