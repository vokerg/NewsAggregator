import { DatePipe } from "@angular/common";
import { ChangeDetectionStrategy, Component, inject } from "@angular/core";
import { toSignal } from "@angular/core/rxjs-interop";
import { ActivatedRoute, RouterLink } from "@angular/router";
import {
  catchError,
  combineLatest,
  map,
  of,
  startWith,
  Subject,
  switchMap,
} from "rxjs";
import { DigestRepository } from "../../core/data-access/digest-repository";
import { perspectiveName } from "./perspective-name";

@Component({
  imports: [DatePipe, RouterLink],
  templateUrl: "./digest-detail.page.html",
  styleUrl: "./digests.css",
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DigestDetailPage {
  private readonly repository = inject(DigestRepository);
  private readonly route = inject(ActivatedRoute);
  readonly reload = new Subject<void>();
  readonly perspectiveName = perspectiveName;
  readonly state = toSignal(
    combineLatest([
      this.route.paramMap,
      this.reload.pipe(startWith(undefined)),
    ]).pipe(
      switchMap(([params]) =>
        this.repository
          .load(params.get("day") ?? "", params.get("perspective") ?? "")
          .pipe(
            map((digest) =>
              digest
                ? ({ kind: "ready", digest } as const)
                : ({ kind: "missing" } as const),
            ),
            catchError(() => of({ kind: "error" } as const)),
            startWith({ kind: "loading" } as const),
          ),
      ),
    ),
    { initialValue: { kind: "loading" } as const },
  );
}
