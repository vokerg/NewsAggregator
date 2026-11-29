import { TestBed } from "@angular/core/testing";
import { provideRouter } from "@angular/router";
import { of } from "rxjs";
import { describe, expect, it } from "vitest";
import { NEWS_READ_REPOSITORY } from "../../core/data-access/news-read-repository";
import { NewsItem } from "../../core/models/news";
import {
  SourceBrowserPage,
  summarizeCatalogSources,
} from "./source-browser.page";

const item: NewsItem = {
  id: "one",
  title: "Example",
  source_id: "publisher",
  source_name: "Example publisher",
  original_url: "https://example.org/one",
  published_at: null,
  first_seen_at: "2026-11-18T08:00:00Z",
  perspective_ids: ["dk-media"],
  about_country_codes: ["UA"],
  extraction_status: "unavailable",
};

describe("SourceBrowserPage", () => {
  it("groups catalog items by durable source ID, retaining perspectives", () => {
    expect(
      summarizeCatalogSources([
        item,
        { ...item, id: "two", perspective_ids: ["md-media"] },
      ]),
    ).toEqual([
      {
        id: "publisher",
        name: "Example publisher",
        count: 2,
        perspectives: ["dk-media", "md-media"],
      },
    ]);
  });

  it("shows the published report and a failed source with no archived articles", () => {
    TestBed.configureTestingModule({
      imports: [SourceBrowserPage],
      providers: [
        provideRouter([]),
        {
          provide: NEWS_READ_REPOSITORY,
          useValue: {
            loadDiscovery: () => of({ revision: "data-test", items: [item] }),
            loadSourceCoverage: () =>
              of({
                run_at: "2026-11-19T10:00:00Z",
                sources: [
                  {
                    id: "publisher",
                    name: "Example publisher",
                    status: "partial",
                    discovered: 3,
                    extracted: 1,
                    skipped: 0,
                    reason: "body_unavailable",
                  },
                  {
                    id: "blocked",
                    name: "Blocked publisher",
                    status: "failed",
                    discovered: 0,
                    extracted: 0,
                    skipped: 0,
                    reason: "robots_disallowed",
                  },
                ],
              }),
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(SourceBrowserPage);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector("time")?.getAttribute("datetime")).toBe(
      "2026-11-19T10:00:00Z",
    );
    const cards = root.querySelectorAll(".source-list li");
    expect(cards[0]?.textContent).toContain("Blocked publisher");
    expect(cards[0]?.textContent).toContain(
      "The publisher’s robots policy blocked retrieval.",
    );
    expect(cards[0]?.querySelector("a")).toBeNull();
    expect(cards[1]?.textContent).toContain("Partial");
    expect(cards[1]?.textContent).toContain("3 discovered");
    expect(
      cards[1]?.querySelector('a[href="/news?source=publisher"]'),
    ).not.toBeNull();
  });

  it("shows catalog-derived source links and a synthetic-data warning", () => {
    TestBed.configureTestingModule({
      imports: [SourceBrowserPage],
      providers: [
        provideRouter([]),
        {
          provide: NEWS_READ_REPOSITORY,
          useValue: {
            loadDiscovery: () =>
              of({
                schema_version: 1,
                revision: "fixture-sources",
                items: [item],
              }),
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(SourceBrowserPage);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain("Demonstration data only");
    expect(element.textContent).toContain("Example publisher");
    expect(element.textContent).toContain("1 article");
    expect(
      element.querySelector('a[href="/news?source=publisher"]'),
    ).not.toBeNull();
  });
});
