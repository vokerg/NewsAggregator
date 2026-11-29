import { TestBed } from "@angular/core/testing";
import { describe, expect, it, vi } from "vitest";
import { buildFilterOptions, DEFAULT_FEED_FILTERS } from "./news-filtering";
import { NewsFiltersPanel } from "./news-filters";

describe("NewsFiltersPanel", () => {
  it("exposes labelled native controls and emits independent facet changes", () => {
    TestBed.configureTestingModule({ imports: [NewsFiltersPanel] });
    const fixture = TestBed.createComponent(NewsFiltersPanel);
    fixture.componentRef.setInput("filters", DEFAULT_FEED_FILTERS);
    fixture.componentRef.setInput(
      "options",
      buildFilterOptions(
        [
          {
            id: "example",
            source_id: "dr",
            source_name: "DR",
            published_at: null,
            first_seen_at: "2026-11-18T08:00:00Z",
            perspective_ids: ["dk-media"],
            about_country_codes: ["UA"],
          },
        ],
        DEFAULT_FEED_FILTERS,
      ),
    );
    fixture.detectChanges();

    const emitted = vi.fn();
    const subscription =
      fixture.componentInstance.filtersChanged.subscribe(emitted);
    const element = fixture.nativeElement as HTMLElement;
    const viewLabel = element.querySelector('label[for="filter-view"]');
    const aboutLabel = element.querySelector('label[for="filter-about"]');
    expect(viewLabel?.textContent).toContain("VIEW FROM");
    expect(aboutLabel?.textContent).toContain("ABOUT");

    const select = element.querySelector("#filter-view") as HTMLSelectElement;
    select.value = "dk-media";
    select.dispatchEvent(new Event("change"));
    expect(emitted).toHaveBeenCalledWith({
      ...DEFAULT_FEED_FILTERS,
      view: "dk-media",
    });

    (element.querySelector(".clear-button") as HTMLButtonElement).click();
    expect(emitted).toHaveBeenLastCalledWith(DEFAULT_FEED_FILTERS);
    subscription.unsubscribe();
  });

  it("shows URL-selected facets when their options first render", () => {
    TestBed.configureTestingModule({ imports: [NewsFiltersPanel] });
    const fixture = TestBed.createComponent(NewsFiltersPanel);
    const filters = {
      ...DEFAULT_FEED_FILTERS,
      view: "dk-media",
      about: "UA",
    };
    fixture.componentRef.setInput("filters", filters);
    fixture.componentRef.setInput("options", buildFilterOptions([], filters));
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    const view = element.querySelector<HTMLSelectElement>("#filter-view");
    const about = element.querySelector<HTMLSelectElement>("#filter-about");
    expect(view?.value).toBe("dk-media");
    expect(about?.value).toBe("UA");

    fixture.componentRef.setInput("filters", DEFAULT_FEED_FILTERS);
    fixture.componentRef.setInput(
      "options",
      buildFilterOptions([], DEFAULT_FEED_FILTERS),
    );
    fixture.detectChanges();
    expect(view?.value).toBe("");
    expect(about?.value).toBe("");
  });
});
