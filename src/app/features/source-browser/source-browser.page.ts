import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
} from "@angular/core";
import { DatePipe } from "@angular/common";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { RouterLink } from "@angular/router";
import { map, of, switchMap } from "rxjs";
import { NEWS_READ_REPOSITORY } from "../../core/data-access/news-read-repository";
import { DiscoveryItem } from "../../core/models/news";
import { SourceCoverage } from "../../core/models/source-coverage";

export interface CatalogSource {
  readonly id: string;
  readonly name: string;
  readonly count: number;
  readonly perspectives: readonly string[];
  readonly coverage?: SourceCoverage;
}

/** Only sources represented by public catalog items appear here. */
export function summarizeCatalogSources(
  items: readonly DiscoveryItem[],
): readonly CatalogSource[] {
  const collected = new Map<
    string,
    { name: string; count: number; perspectives: Set<string> }
  >();
  for (const item of items) {
    const existing = collected.get(item.source_id);
    if (existing) {
      existing.count += 1;
      item.perspective_ids.forEach((perspective) =>
        existing.perspectives.add(perspective),
      );
    } else {
      collected.set(item.source_id, {
        name: item.source_name,
        count: 1,
        perspectives: new Set(item.perspective_ids),
      });
    }
  }
  return Array.from(collected, ([id, source]) => ({
    id,
    name: source.name,
    count: source.count,
    perspectives: Array.from(source.perspectives).sort(),
  })).sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}

type SourceState =
  | { kind: "loading" }
  | { kind: "error" }
  | {
      kind: "ready";
      revision: string;
      runAt?: string;
      sources: readonly CatalogSource[];
    };

@Component({
  selector: "app-source-browser",
  imports: [RouterLink, DatePipe],
  templateUrl: "./source-browser.page.html",
  styleUrl: "./source-browser.page.css",
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SourceBrowserPage {
  private readonly repository = inject(NEWS_READ_REPOSITORY);
  private readonly destroyRef = inject(DestroyRef);

  readonly state = signal<SourceState>({ kind: "loading" });
  readonly statusLabels = {
    ok: "Successful",
    partial: "Partial",
    failed: "Failed",
    idle: "Skipped by cadence",
  };
  readonly reasonLabels = {
    body_unavailable: "Some article text could not be retrieved.",
    robots_disallowed: "The publisher’s robots policy blocked retrieval.",
    bad_item: "Some publisher records could not be processed.",
    fetch_error: "A retrieval error occurred.",
  };

  constructor() {
    this.reload();
  }

  reload(): void {
    this.state.set({ kind: "loading" });
    this.repository
      .loadDiscovery()
      .pipe(
        switchMap((catalog) =>
          (catalog.revision.startsWith("fixture-")
            ? of(null)
            : this.repository.loadSourceCoverage(catalog.revision)
          ).pipe(map((coverage) => ({ catalog, coverage }))),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: ({ catalog, coverage }) => {
          const sources = new Map(
            summarizeCatalogSources(catalog.items).map((source) => [
              source.id,
              source,
            ]),
          );
          for (const capture of coverage?.sources ?? []) {
            const source = sources.get(capture.id) ?? {
              id: capture.id,
              name: capture.name,
              count: 0,
              perspectives: [],
            };
            sources.set(capture.id, { ...source, coverage: capture });
          }
          this.state.set({
            kind: "ready",
            revision: catalog.revision,
            runAt: coverage?.run_at,
            sources: Array.from(sources.values()).sort(
              (a, b) =>
                a.name.localeCompare(b.name) || a.id.localeCompare(b.id),
            ),
          });
        },
        error: () => this.state.set({ kind: "error" }),
      });
  }
}
