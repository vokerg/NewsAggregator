import { ChangeDetectionStrategy, Component, inject } from "@angular/core";
import { toSignal } from "@angular/core/rxjs-interop";
import { RouterLink } from "@angular/router";
import { catchError, map, of, startWith, Subject, switchMap } from "rxjs";
import { DigestRepository } from "../../core/data-access/digest-repository";
import { RU_STATE_VIEW } from "../../core/models/news-filtering";
import { perspectiveName } from "./perspective-name";

@Component({
  imports: [RouterLink],
  templateUrl: "./digest-list.page.html",
  styleUrl: "./digests.css",
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DigestListPage {
  private readonly repository = inject(DigestRepository);
  readonly reload = new Subject<void>();
  readonly stateView = { view: RU_STATE_VIEW };
  readonly perspectiveName = perspectiveName;
  readonly state = toSignal(
    this.reload.pipe(
      startWith(undefined),
      switchMap(() =>
        this.repository.list().pipe(
          map(({ entries }) => ({ kind: "ready", entries }) as const),
          catchError(() => of({ kind: "error" } as const)),
          startWith({ kind: "loading" } as const),
        ),
      ),
    ),
    { requireSync: true },
  );
}
