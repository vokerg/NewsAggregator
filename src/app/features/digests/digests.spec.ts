import { provideHttpClient } from "@angular/common/http";
import {
  HttpTestingController,
  provideHttpClientTesting,
} from "@angular/common/http/testing";
import { TestBed } from "@angular/core/testing";
import { provideRouter } from "@angular/router";
import { RouterTestingHarness } from "@angular/router/testing";
import { describe, expect, it } from "vitest";
import { routes } from "../../app.routes";
import { parseDigestIndex } from "../../core/models/digest";
import { DigestDetailPage } from "./digest-detail.page";
import { DigestListPage } from "./digest-list.page";

const revision = "digests-0123456789abcdef01234567";
const day = "2026-11-28";
const key = { day, perspective_id: "dk-media" };
const timestamp = "2026-11-28T15:00:00Z";
const document = {
  schema_version: 1,
  revision,
  ...key,
  timezone: "Europe/Copenhagen",
  window_start: "2026-11-27T23:00:00Z",
  window_end: "2026-11-28T23:00:00Z",
  frozen_at: "2026-11-29T10:00:00Z",
  input_revision: "data-0123456789abcdef01234567",
  coverage_status: "partial",
  inputs: [{ id: "dr-1", timestamp }],
  groups: [{ label: "Topic ABC", item_ids: ["dr-1"] }],
  items: [
    {
      id: "dr-1",
      title: "Example headline",
      source_id: "dr",
      source_name: "Example publisher",
      original_url: "https://example.org/one",
      perspective_ids: ["dk-media"],
      about_country_codes: ["UA"],
      published_at: timestamp,
      first_seen_at: "2026-11-29T09:00:00Z",
      extraction_status: "not_requested",
    },
  ],
};

function start() {
  TestBed.configureTestingModule({
    providers: [
      provideRouter(routes),
      provideHttpClient(),
      provideHttpClientTesting(),
    ],
  });
  return TestBed.inject(HttpTestingController);
}

function index(http: HttpTestingController, entries = [key]) {
  http
    .expectOne((req) => req.url.endsWith("/catalog/digests/index.json"))
    .flush({ schema_version: 1, revision, entries });
}

function detail(http: HttpTestingController) {
  return http.expectOne((req) =>
    req.url.endsWith(`/catalog/digests/${day}/dk-media.json?rev=${revision}`),
  );
}

describe("Daily digests", () => {
  it("keeps older editions indexed beyond the original archive limit", () => {
    const entries = Array.from({ length: 121 }, (_, offset) => ({
      day: new Date(Date.UTC(2026, 0, offset + 1)).toISOString().slice(0, 10),
      perspective_id: "dk-media",
    }));
    expect(
      parseDigestIndex({ schema_version: 1, revision, entries }).entries,
    ).toEqual(entries);
  });

  it("links to a dated perspective and resolves evidence with its publisher and provenance", async () => {
    const http = start();
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl("/digests", DigestListPage);
    index(http);
    harness.detectChanges();
    expect(
      harness.routeNativeElement
        ?.querySelector(".digest-links a")
        ?.getAttribute("href"),
    ).toBe(`/digests/${day}/dk-media`);

    await harness.navigateByUrl(`/digests/${day}/dk-media`, DigestDetailPage);
    index(http);
    detail(http).flush(document);
    harness.detectChanges();
    const root = harness.routeNativeElement;
    expect(root?.textContent).toContain("Danish media");
    expect(root?.textContent).toContain("partial");
    expect(root?.textContent).toContain("Topic ABC");
    expect(root?.textContent).toContain("Example publisher");
    expect(root?.textContent).toContain(document.input_revision);
    expect(root?.querySelector(".headline")?.getAttribute("href")).toBe(
      "https://example.org/one",
    );
    expect(root?.querySelector(".article-record")?.getAttribute("href")).toBe(
      "/news/dr-1",
    );
    http.verify();
  });

  it("renders reviewed synthesis and its body coverage", async () => {
    const http = start();
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl(`/digests/${day}/dk-media`, DigestDetailPage);
    index(http);
    detail(http).flush({
      ...document,
      synthesis: {
        model: "gpt-6-luna",
        prompt_version: "perspective-digest-v1",
        shortlist: ["dr-1"],
        body_item_ids: [],
      },
      groups: [
        {
          label: "Topic ABC",
          item_ids: ["dr-1"],
          summary: "The example publisher emphasized regional coverage.",
        },
      ],
    });
    harness.detectChanges();
    const root = harness.routeNativeElement;
    expect(root?.textContent).toContain("Model-assisted digest");
    expect(root?.textContent).toContain("0 of 1 shortlisted records");
    expect(root?.textContent).toContain(
      "The example publisher emphasized regional coverage.",
    );
    expect(
      root?.querySelector(".digest-story")?.querySelectorAll("a"),
    ).toHaveLength(0);
    const sources = root?.querySelector<HTMLDetailsElement>(".digest-sources");
    expect(sources?.open).toBe(false);
    expect(sources?.querySelector(".headline")?.getAttribute("href")).toBe(
      "https://example.org/one",
    );
    expect(root?.textContent).toContain("gpt-6-luna");
    http.verify();
  });

  it("distinguishes an unpublished perspective, an empty digest and a broken citation", async () => {
    const http = start();
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl(
      `/digests/${day}/ru-state-media`,
      DigestDetailPage,
    );
    index(http);
    harness.detectChanges();
    expect(harness.routeNativeElement?.textContent).toContain(
      "Digest not published",
    );

    await harness.navigateByUrl(`/digests/${day}/dk-media`, DigestDetailPage);
    index(http);
    detail(http).flush({ ...document, groups: [], items: [] });
    harness.detectChanges();
    expect(harness.routeNativeElement?.textContent).toContain(
      "No articles were selected",
    );

    await harness.navigateByUrl(
      `/digests/${day}/ru-state-media`,
      DigestDetailPage,
    );
    index(http);
    await harness.navigateByUrl(`/digests/${day}/dk-media`, DigestDetailPage);
    index(http);
    detail(http).flush({
      ...document,
      groups: [{ label: "Topic ABC", item_ids: ["outside"] }],
    });
    harness.detectChanges();
    expect(harness.routeNativeElement?.textContent).toContain(
      "Digest unavailable",
    );
    http.verify();
  });
});
