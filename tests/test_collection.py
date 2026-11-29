from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from newsagg.__main__ import FixtureFetcher
from newsagg.adapters import Candidate, discover, extract_body, parse_feed, parse_index
from newsagg.fetch import FetchError, Response, SafeFetcher, public_ips
from newsagg.models import (Source, ValidationError, canonical_url, check_public_text,
                            load_registry, parse_timestamp, require_url)
from newsagg.runtime import _read_items, make_item, run, validate_public_item


ROOT = Path(__file__).resolve().parent
FIX = ROOT / "fixtures"
AT = datetime(2026, 11, 18, 8, 0, tzinfo=timezone.utc)


def sources():
    return load_registry(FIX / "registry.json")[1]


def fixtures():
    return FixtureFetcher(FIX / "fixtures-map.json")


class RegistryTests(unittest.TestCase):
    def test_real_registry_preserves_publisher_country_language_and_perspective(self):
        registry = load_registry(Path("config/sources.json"))[1]
        by_id = {source.source_id: source for source in registry}
        expected = {
            "dr-nyheder": ("DR Nyheder", "DK", ("da",), ("dk-media",)),
            "tv2-nyheder": ("TV 2 Nyheder", "DK", ("da",), ("dk-media",)),
            "newsmaker-ru": ("NewsMaker (Russian)", "MD", ("ru",), ("md-media",)),
            "newsmaker-ro": ("NewsMaker (Romanian)", "MD", ("ro",), ("md-media",)),
            "meduza-ru": ("Meduza (Russian)", "LV", ("ru",), ("ru-independent-media",)),
            "unian-uk": ("УНІАН", "UA", ("uk",), ("ua-media",)),
            "suspilne-novyny": ("Суспільне Новини", "UA", ("uk",), ("ua-media",)),
            "rossiya-24": ("Россия 24", "RU", ("ru",), ("ru-state-media",)),
        }
        for source_id, metadata in expected.items():
            with self.subTest(source=source_id):
                source = by_id[source_id]
                self.assertTrue(source.enabled)
                self.assertEqual((source.display_name, source.publisher_country, source.languages,
                                  source.perspective_ids), metadata)

    def test_registry_rejects_unknown_timezone(self):
        payload = json.loads((FIX / "registry.json").read_text())
        payload["timezone"] = "Not/A_Real_Timezone"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "registry.json"
            path.write_text(json.dumps(payload))
            with self.assertRaises(ValidationError):
                load_registry(path)

    def test_registry_rejects_duplicate_ids_and_unknown_fields(self):
        base = json.loads((FIX / "registry.json").read_text())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "registry.json"
            base["sources"].append(base["sources"][0])
            path.write_text(json.dumps(base))
            with self.assertRaises(ValidationError):
                load_registry(path)
            base["sources"].pop()
            base["sources"][0]["llm_summary"] = "not part of ingest"
            path.write_text(json.dumps(base))
            with self.assertRaises(ValidationError):
                load_registry(path)

    def test_source_perspective_is_distinct_from_subject_and_country(self):
        with tempfile.TemporaryDirectory() as d:
            status = run(sources(), fixtures(), Path(d), now=AT)
            rows = _read_items(Path(d) / "public/items.ndjson")
            self.assertEqual(status["status"], "ok")
            item = next(r for r in rows.values() if "Ukraine" in r["headline"])
            self.assertEqual(item["publisher_country"], "DK")
            self.assertEqual(item["perspective_ids_at_capture"], ["dk-media"])
            self.assertEqual(item["about_country_codes"], [])
            self.assertEqual(item["body_publication_status"], "not_published")
            self.assertNotIn("body", item)

    def test_url_rules_and_identity(self):
        for url in ["http://news.example.org/x", "https://user:pass@news.example.org/x",
                    "https://127.0.0.1/x", "https://news.example.org:8443/x",
                    "https://news.example.org/x?access_token=secret",
                    "https://news.example.org/x?client_secret=secret",
                    "https://news.example.org/x?session_id=secret",
                    "https://news.example.org/x?X-Amz-Signature=secret",
                    "https://news.example.org/x?refreshToken=secret",
                    "https://news.example.org/x#access_token=secret"]:
            with self.assertRaises(ValidationError, msg=url):
                require_url(url)
        self.assertEqual(canonical_url("https://news.example.org/a?utm_source=x&n=1#z"), "https://news.example.org/a?n=1")
        self.assertEqual(parse_timestamp("2026-11-18T04:00:00+02:00"), "2026-11-18T02:00:00Z")
        self.assertIsNone(parse_timestamp("2026-11-18 04:00:00"))


class AdapterTests(unittest.TestCase):
    def test_rss_and_undated(self):
        result = parse_feed((FIX / "rss.xml").read_text(), sources()[0])
        self.assertEqual(len(result.items), 2)
        self.assertEqual(result.items[0].published_at, "2026-11-17T22:30:00Z")
        self.assertIsNone(result.items[1].published_at)
        self.assertTrue(result.items[0].original_url.endswith("utm_source=rss"))

    def test_atom(self):
        result = parse_feed((FIX / "atom.xml").read_text(), sources()[0])
        self.assertEqual(result.items[0].headline, "Atom entry")
        self.assertEqual(result.items[0].published_at, "2026-11-17T23:00:00Z")

    def test_rss1_namespace_and_relative_article_link(self):
        xml = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
               'xmlns="http://purl.org/rss/1.0/" '
               'xmlns:dc="http://purl.org/dc/elements/1.1/">'
               '<item><title>RDF entry</title><link>/stories/rdf</link>'
               '<dc:date>2026-11-18T01:00:00+01:00</dc:date></item></rdf:RDF>')
        items = parse_feed(xml, sources()[0]).items
        self.assertEqual(items[0].original_url, "https://news.example.org/stories/rdf")
        self.assertEqual(items[0].published_at, "2026-11-18T00:00:00Z")

    def test_atom_relative_article_link(self):
        xml = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Relative</title>'
               '<link href="/stories/relative"/></entry></feed>')
        items = parse_feed(xml, sources()[0]).items
        self.assertEqual(items[0].original_url, "https://news.example.org/stories/relative")

    def test_malformed_or_entity_feed_fails_closed(self):
        for payload in ["oops", "<!DOCTYPE rss [<!ENTITY x 'BAD'>]><rss/>", "<html/>"]:
            with self.assertRaises(FetchError):
                parse_feed(payload, sources()[0])

    def test_index_pagination_bounded_and_original_links(self):
        result = discover(sources()[1], fixtures(), AT)
        self.assertEqual(len(result.items), 2)
        self.assertEqual(result.items[0].published_at, "2026-11-17T16:30:00Z")
        self.assertEqual(result.items[1].original_url, "https://news.example.org/stories/four")

    def test_body_extraction_excludes_scripts(self):
        body, published = extract_body((FIX / "body.html").read_text())
        self.assertEqual(body, "Article heading First public-ish sentence. Second sentence.")
        self.assertNotIn("SECRET_TOKEN", body)
        self.assertEqual(published, "2026-11-18T07:00:00Z")

    def test_body_void_tags_in_hidden_nodes_do_not_hide_visible_text(self):
        html = ('<article><nav><img src="/x">Hidden <span>navigation</span></nav>'
                '<p>Visible first.</p><script>SECRET_TOKEN</script>'
                '<p>Visible second.</p></article>')
        body, _ = extract_body(html)
        self.assertEqual(body, "Visible first. Visible second.")
        self.assertNotIn("SECRET_TOKEN", body or "")
        self.assertNotIn("navigation", body or "")

    def test_body_malformed_nested_tags_do_not_leak_hidden_text(self):
        html = ('<article><nav><span>Hidden</span></nav>'
                '<p>Visible</p></article> Outside')
        body, _ = extract_body(html)
        self.assertEqual(body, "Visible")

    def test_dr_body_reads_only_the_primary_article(self):
        dr = replace(sources()[0], source_id="dr-nyheder")
        html = ('<article itemscope itemtype="https://schema.org/NewsArticle">'
                '<meta itemprop="datePublished" content="2026-11-24T12:00:00+01:00">'
                '<h1>Headline</h1><div itemprop="articleBody">'
                '<p>Text with a <a href="/nyheder/example">link</a>, and more.</p>'
                '<p>Second paragraph.</p></div><p>Related links</p></article>'
                '<article><div itemprop="articleBody">Unrelated story.</div></article>')
        self.assertEqual(extract_body(html, source=dr),
                         ("Text with a link, and more. Second paragraph.", "2026-11-24T11:00:00Z"))

    def test_dr_index_and_headline_only_are_not_article_bodies(self):
        dr = replace(sources()[0], source_id="dr-nyheder")
        html = ('<article itemscope itemtype="https://schema.org/NewsArticle">'
                '<h1>Headline only</h1></article>'
                '<article><div itemprop="articleBody">Unrelated story.</div></article>')
        self.assertEqual(extract_body(html, source=dr), (None, None))

    def test_tv2_body_reads_editorial_text_across_multiple_blocks(self):
        tv2 = replace(sources()[0], source_id="tv2-nyheder")
        html = ('<article class="tc_deck tc_article__wrapper">'
                '<header class="tc_page__header"><div class="tc_richcontent">Standfirst.</div></header>'
                '<div class="tc_page__body"><div class="tc_richcontent"><p>First paragraph.</p></div>'
                '<div class="tc_embed"><div class="tc_richcontent">Embedded text.</div></div>'
                '<div class="tc_richcontent"><h2>Subheading</h2><p>Second paragraph.</p></div></div>'
                '<div class="tc_page__footer"><div class="tc_richcontent">Related link.</div></div>'
                '</article><article class="tc_teaser">Another article.</article>')
        self.assertEqual(extract_body(html, source=tv2),
                         ("First paragraph. Subheading Second paragraph.", None))

    def test_newsmaker_body_excludes_infinite_scroll_articles(self):
        html = ('<meta property="article:published_time" content="2026-11-24T18:00:00Z">'
                '<div class="js-current-article"><h1>Headline</h1>'
                '<div class="elementor-widget-theme-post-content"><p>First story.</p></div></div>'
                '<div class="js-infinite-scroll-article js-current-article">'
                '<div class="elementor-widget-theme-post-content"><p>Another story.</p></div></div>')
        for source_id in ("newsmaker-ru", "newsmaker-ro"):
            with self.subTest(source=source_id):
                source = replace(sources()[0], source_id=source_id)
                self.assertEqual(extract_body(html, source=source), ("First story.", "2026-11-24T18:00:00Z"))
                related_only = html[html.index('<div class="js-infinite-scroll-article'):]
                self.assertEqual(extract_body(related_only, source=source), (None, None))
                video = html.replace('class="js-current-article"', 'class="big-article"')
                self.assertEqual(extract_body(video, source=source), ("First story.", "2026-11-24T18:00:00Z"))

    def test_meduza_body_excludes_recommendations_embeds_and_share_tools(self):
        source = replace(sources()[0], source_id="meduza-ru")
        html = ('<div class="GeneralMaterial-module-article"><p>First paragraph.</p>'
                '<div class="RelatedList-module-root"><article>Recommended story.</article></div>'
                '<figure class="EmbedBlock-module_root__fixture">Embedded post.</figure>'
                '<p>Second paragraph.</p>'
                '<div class="Toolbar-module_root__fixture">Share.</div></div>')
        self.assertEqual(extract_body(html, source=source), ("First paragraph. Second paragraph.", None))
        self.assertEqual(extract_body('<article>Recommended story.</article>', source=source), (None, None))

    def test_ukrainian_extractors_target_the_primary_text_container(self):
        examples = (
            ("unian-uk", '<div class="article"><h1>Title</h1>'
             '<div class="article-text"><p>Article text.</p></div><p>Read more.</p></div>'),
            ("suspilne-novyny", '<article class="post-body"><h1>Title</h1>'
             '<div class="l-article-content__container-inner c-art-c__c"><p>Article text.</p></div></article>'
             '<article class="post-aside">Related stories.</article>'),
        )
        for source_id, html in examples:
            with self.subTest(source=source_id):
                self.assertEqual(extract_body(html, source=replace(sources()[0], source_id=source_id)),
                                 ("Article text.", None))

    def test_rossiya24_discovers_only_episode_title_links_and_preserves_unknown_dates(self):
        source = replace(sources()[1], adapter="rossiya24-episodes", item_tag="div",
                         link_path_prefix="/video/")
        base = "https://news.example.org"

        class EpisodeFixtures:
            def get(self, url, _source):
                if url == source.index_url:
                    return url, ('<div class="card-episode__date"><a href="/video/1">Date label</a></div>'
                                 '<div class="card-episode__title"><a href="/video/1">First episode</a></div>'
                                 '<div class="card-episode__title"><a href="/video/2">Second episode</a></div>'
                                 '<a href="/video/3">Unrelated video</a>')
                if url == base + "/video/1":
                    return url, ('<meta property="og:description" content="Publisher episode description.">'
                                 '<script type="application/ld+json">{"@type":"VideoObject",'
                                 '"uploadDate":"2026-11-24T22:00:00+03:00"}</script>'
                                 '<iframe src="/video/3"></iframe>')
                if url == base + "/video/2":
                    raise FetchError("http_error")
                raise AssertionError(url)

        result = discover(source, EpisodeFixtures(), AT)
        self.assertEqual(result.items, [
            Candidate(base + "/video/1", "First episode", "2026-11-24T19:00:00Z", "Publisher episode description."),
            Candidate(base + "/video/2", "Second episode", None),
        ])
        _, registry = load_registry(Path("config/sources.json"))
        rossiya = next(entry for entry in registry if entry.source_id == "rossiya-24")
        public_episode = make_item(rossiya, result.items[0], AT, "not_requested", None,
                                   result.items[0].published_at)
        validate_public_item(public_episode)
        self.assertEqual(public_episode["original_url"], base + "/video/1")
        self.assertEqual(public_episode["published_at"], "2026-11-24T19:00:00Z")
        self.assertEqual(public_episode["perspective_ids_at_capture"], ["ru-state-media"])
        self.assertNotIn("publisher_description", public_episode)

    def test_invalid_article_link_is_skipped(self):
        result, _ = parse_index('<article><a href="https://evil.org/secret">Story</a></article>', "https://news.example.org/news", sources()[1])
        self.assertEqual((len(result.items), result.skipped), (0, 1))


class FetchTests(unittest.TestCase):
    def test_rejects_private_and_mixed_dns(self):
        with self.assertRaises(FetchError):
            public_ips("news.example.org", lambda _h: ["93.184.216.34", "127.0.0.1"])
        with self.assertRaises(FetchError):
            public_ips("news.example.org", lambda _h: ["169.254.169.254"])

    def make_fetcher(self, responses, **kwargs):
        calls = []
        def transport(url, ip, timeout, limit):
            calls.append((url, ip))
            return responses[url]
        f = SafeFetcher(transport=transport, resolver=lambda h: ["8.8.8.8"],
                        min_interval=0, retries=0, **kwargs)
        return f, calls

    def test_robots_disallow_and_fail_closed(self):
        responses = {"https://news.example.org/robots.txt": Response(200, b"User-agent: *\nDisallow: /blocked\n", {})}
        f, calls = self.make_fetcher(responses)
        with self.assertRaisesRegex(FetchError, "robots_disallowed"):
            f.get("https://news.example.org/blocked", sources()[0])
        self.assertEqual(len(calls), 1)
        f, _ = self.make_fetcher({"https://news.example.org/robots.txt": Response(503, b"error", {})})
        with self.assertRaisesRegex(FetchError, "robots_unavailable"):
            f.get("https://news.example.org/rss", sources()[0])

    def test_redirect_unsafe_domain_and_cycle(self):
        responses = {
            "https://news.example.org/robots.txt": Response(404, b"", {}),
            "https://news.example.org/rss": Response(302, b"", {"location": "https://evil.org/steal"}),
        }
        f, calls = self.make_fetcher(responses)
        with self.assertRaisesRegex(FetchError, "cross_publisher_host"):
            f.get("https://news.example.org/rss", sources()[0])
        self.assertFalse(any(u.startswith("https://evil.org") for u, _ in calls))

    def test_redirect_target_robots_checked(self):
        responses = {
            "https://news.example.org/robots.txt": Response(200, b"User-agent: *\nDisallow: /private\n", {}),
            "https://news.example.org/rss": Response(302, b"", {"location": "/private"}),
            "https://news.example.org/private": Response(200, b"secret", {"content-type": "text/plain"}),
        }
        f, calls = self.make_fetcher(responses)
        with self.assertRaisesRegex(FetchError, "robots_disallowed"):
            f.get("https://news.example.org/rss", sources()[0])
        self.assertNotIn(("https://news.example.org/private", "8.8.8.8"), calls)

    def test_bounded_response_mime_and_rate_limited(self):
        responses = {"https://news.example.org/robots.txt": Response(404, b"", {}),
                     "https://news.example.org/rss": Response(200, b"X"*30, {"content-type": "application/octet-stream"})}
        f, _ = self.make_fetcher(responses, max_bytes=20)
        with self.assertRaisesRegex(FetchError, "oversized_response"):
            f.get("https://news.example.org/rss", sources()[0])
        responses["https://news.example.org/rss"] = Response(200, b"OK", {"content-type": "application/octet-stream"})
        f, _ = self.make_fetcher(responses)
        with self.assertRaisesRegex(FetchError, "unsupported_content_type"):
            f.get("https://news.example.org/rss", sources()[0])
        responses["https://news.example.org/rss"] = Response(429, b"", {})
        f, _ = self.make_fetcher(responses)
        with self.assertRaisesRegex(FetchError, "rate_limited"):
            f.get("https://news.example.org/rss", sources()[0])

    def test_bounded_retry_then_success(self):
        count = [0]
        def transport(url, ip, timeout, limit):
            if url.endswith("robots.txt"):
                return Response(404, b"", {})
            count[0] += 1
            return (Response(503, b"", {"retry-after": "1"}) if count[0] == 1 else
                    Response(200, b"success", {"content-type": "text/plain"}))
        delays = []
        f = SafeFetcher(transport=transport, resolver=lambda h: ["8.8.8.8"],
                        min_interval=0, retries=1, sleeper=delays.append)
        _, body = f.get("https://news.example.org/rss", sources()[0])
        self.assertEqual(body, "success")
        self.assertEqual(count[0], 2)
        self.assertEqual(delays, [1.0])

    def test_rate_interval_observed(self):
        times = [0.0]
        sleep_calls = []
        def snooze(seconds):
            sleep_calls.append(seconds)
            times[0] += seconds
        responses = {"https://news.example.org/robots.txt": Response(404, b"", {}),
                     "https://news.example.org/rss": Response(200, b"ok", {"content-type": "text/plain"})}
        f, calls = self.make_fetcher(responses, clock=lambda: times[0], sleeper=snooze)
        f.min_interval = 1.0
        f.get("https://news.example.org/rss", sources()[0])
        self.assertGreaterEqual(sum(sleep_calls), 1.0)


class RuntimeTests(unittest.TestCase):
    def test_local_only_archive_is_excluded_from_public_items_and_status(self):
        rss, web = sources()
        research = replace(rss, rights_profile="local_only", extract_body=False)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            report = run([research, web], fixtures(), path, now=AT)
            repeat = run([research, web], fixtures(), path, now=AT + timedelta(hours=5), force=True)
            self.assertEqual((report["total_item_count"], repeat["total_item_count"]), (4, 4))
            public = _read_items(path / "public/items.ndjson")
            private = _read_items(path / "research/items.ndjson", local_only=True)
            self.assertEqual({row["source_id"] for row in public.values()}, {web.source_id})
            self.assertEqual({row["source_id"] for row in private.values()}, {research.source_id})
            public_status = json.loads((path / "public/status.json").read_text())
            self.assertEqual(public_status["total_item_count"], 2)
            self.assertEqual(set(public_status["sources"]), {web.source_id})
            with self.assertRaises(ValidationError):
                validate_public_item(next(iter(private.values())))
            candidate = Candidate("https://news.example.org/stories/one", "Episode", None, "Publisher description.")
            row = make_item(research, candidate, AT, "not_requested", None, None)
            self.assertEqual(row["publisher_description"], "Publisher description.")
            with self.assertRaises(ValidationError):
                validate_public_item(row)
            with self.assertRaises(ValidationError):
                run([rss, web], fixtures(), path, now=AT + timedelta(hours=10), force=True)

    def test_metadata_only_transition_preserves_research_and_publishes_new_observations(self):
        rss, _ = sources()
        private = replace(rss, rights_profile="local_only", extract_body=False)
        public = replace(private, rights_profile="metadata_only")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            run([private], fixtures(), path, now=AT)
            research = path / "research/items.ndjson"
            original = research.read_bytes()
            report = run([public], fixtures(), path, now=AT + timedelta(hours=5), force=True)
            self.assertEqual(research.read_bytes(), original)
            self.assertEqual(report["total_item_count"], 2)
            rows = _read_items(path / "public/items.ndjson")
            self.assertEqual(rows.keys(), _read_items(research, local_only=True).keys())
            self.assertTrue(all(row["rights_profile"] == "metadata_only" for row in rows.values()))
            with self.assertRaises(ValidationError):
                run([private], fixtures(), path, now=AT + timedelta(hours=10), force=True)

    def test_e2e_idempotence_cadence_and_timestamp(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            first = run(sources(), fixtures(), path, now=AT)
            rows = _read_items(path / "public/items.ndjson")
            self.assertEqual(first["status"], "ok")
            self.assertEqual((first["total_item_count"], first["sources"]["example-rss"]["extracted"]), (4, 2))
            self.assertEqual(len(rows), 4)
            second = run(sources(), fixtures(), path, now=AT + timedelta(minutes=5))
            self.assertEqual(second["status"], "idle")
            self.assertEqual(second["total_item_count"], 4)
            third = run(sources(), fixtures(), path, now=AT + timedelta(hours=5))
            self.assertEqual(third["total_item_count"], 4)
            self.assertTrue(all(r["first_seen_at"] == "2026-11-18T08:00:00Z" for r in _read_items(path / "public/items.ndjson").values()))
            self.assertEqual(first["sources"]["example-rss"]["status"], "ok")
            self.assertEqual(first["sources"]["example-web"]["status"], "ok")

    def test_failures_isolated_cursor_retained_and_partial(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            run(sources(), fixtures(), path, now=AT)
            before = json.loads((path / "state.json").read_text())
            class BrokenFetcher:
                def get(self, url, source):
                    if source.source_id == "example-rss":
                        raise FetchError("network_error")
                    return fixtures().get(url, source)
            report = run(sources(), BrokenFetcher(), path, now=AT + timedelta(hours=5))
            state = json.loads((path / "state.json").read_text())
            self.assertEqual(report["status"], "partial")
            self.assertEqual(report["sources"]["example-rss"]["status"], "failed")
            self.assertEqual(state["sources"]["example-rss"]["cursor"], before["sources"]["example-rss"]["cursor"])
            self.assertEqual(state["sources"]["example-rss"]["last_success_at"], before["sources"]["example-rss"]["last_success_at"])
            self.assertEqual(report["sources"]["example-web"]["status"], "ok")
            self.assertNotIn("https://", (path / "public/status.json").read_text())

    def test_body_failure_partial_and_headline_preserved(self):
        class BrokenBody:
            def get(self, url, source):
                if "/stories/" in url:
                    raise FetchError("http_error")
                return fixtures().get(url, source)
        with tempfile.TemporaryDirectory() as d:
            report = run(sources(), BrokenBody(), Path(d), now=AT)
            self.assertEqual(report["status"], "partial")
            rows = _read_items(Path(d) / "public/items.ndjson")
            self.assertTrue(any(v["body_extraction_status"] == "failed" for v in rows.values()))
            self.assertEqual(len(rows), 4)
            state = json.loads((Path(d) / "state.json").read_text())
            self.assertIsNone(state["sources"]["example-rss"].get("cursor"))

    def test_article_date_survives_unavailable_body(self):
        class MetadataOnlyBody:
            def get(self, url, source):
                if url.endswith("/stories/two"):
                    return url, ('<html><head><meta property="article:published_time" '
                                 'content="2026-11-18T10:00:00+01:00"></head><body>No article element</body></html>')
                return fixtures().get(url, source)

        with tempfile.TemporaryDirectory() as d:
            report = run(sources(), MetadataOnlyBody(), Path(d), now=AT)
            self.assertEqual(report["status"], "partial")
            rows = _read_items(Path(d) / "public/items.ndjson")
            article = next(row for row in rows.values() if row["original_url"].endswith("/stories/two"))
            self.assertEqual(article["body_extraction_status"], "unavailable")
            self.assertEqual(report["sources"]["example-rss"]["error_code"], "body_unavailable")
            self.assertEqual(article["published_at"], "2026-11-18T09:00:00Z")

    def test_late_body_retry_fills_only_unknown_publication_time(self):
        class FirstPassBodyUnavailable:
            def get(self, url, source):
                if url.endswith("/stories/two"):
                    raise FetchError("http_error")
                return fixtures().get(url, source)

        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            first = run(sources(), FirstPassBodyUnavailable(), path, now=AT)
            self.assertEqual(first["status"], "partial")
            before = next(v for v in _read_items(path / "public/items.ndjson").values()
                          if v["original_url"].endswith("/stories/two"))
            self.assertIsNone(before["published_at"])
            self.assertEqual(before["body_extraction_status"], "failed")
            second = run(sources(), fixtures(), path, now=AT + timedelta(hours=5))
            self.assertEqual(second["status"], "ok")
            after = next(v for v in _read_items(path / "public/items.ndjson").values()
                         if v["original_url"].endswith("/stories/two"))
            self.assertEqual(after["published_at"], "2026-11-18T07:00:00Z")
            self.assertEqual(after["body_extraction_status"], "extracted")
            self.assertEqual(after["first_seen_at"], before["first_seen_at"])
            self.assertEqual(after["item_id"], before["item_id"])
            self.assertEqual(second["total_item_count"], 4)

    def test_body_parser_exception_preserves_headline_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            with patch("newsagg.runtime.extract_body", side_effect=ValueError("secret=private")):
                report = run(sources(), fixtures(), Path(d), now=AT)
            self.assertEqual(report["status"], "partial")
            self.assertEqual(report["sources"]["example-rss"]["status"], "partial")
            self.assertEqual(report["sources"]["example-rss"]["error_code"], "body_unavailable")
            rows = _read_items(Path(d) / "public/items.ndjson")
            self.assertEqual(len(rows), 4)
            self.assertEqual(sum(row["body_extraction_status"] == "failed" for row in rows.values()), 2)
            public = (Path(d) / "public/status.json").read_text()
            self.assertNotIn("secret=private", public)

    def test_public_projection_rejects_secrets_and_body(self):
        with self.assertRaises(ValidationError):
            check_public_text("authorization: Bearer sk-supersecrettokenwithletters")
        with self.assertRaises(ValidationError):
            make_item(sources()[0], Candidate("https://news.example.org/stories/x?token=s3cr3t", "Clean", None), AT, "not_requested", None, None)
        good = make_item(sources()[0], Candidate("https://news.example.org/stories/x", "Valid", None), AT, "not_requested", None, None)
        good["body_text"] = "private article text"
        with self.assertRaises(ValidationError):
            validate_public_item(good)

    def test_malformed_archive_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "public/items.ndjson"
            path.parent.mkdir(parents=True)
            path.write_text('{"malformed":true}\n')
            with self.assertRaises(ValidationError):
                run(sources(), fixtures(), Path(d), now=AT)
            self.assertEqual(path.read_text(), '{"malformed":true}\n')

    def test_corrupt_or_secret_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            path.write_text(json.dumps({"schema_version": 1, "sources": {
                "example-rss": {"cursor": "https://bad.example?token=secret"}}}))
            with self.assertRaises(ValidationError):
                run(sources(), fixtures(), Path(d), now=AT)
            self.assertIn("token=secret", path.read_text())  # original not overwritten

    def test_cli_fixture_smoke_and_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            command = [sys.executable, "-m", "newsagg", "--registry", str(FIX / "registry.json"),
                       "--fixture-map", str(FIX / "fixtures-map.json"), "--output", d, "--at", "2026-11-18T08:00:00Z"]
            p = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)["total_item_count"], 4)
            p = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)["total_item_count"], 4)


if __name__ == "__main__":
    unittest.main()
