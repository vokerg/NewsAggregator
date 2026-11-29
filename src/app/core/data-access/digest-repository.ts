import { DOCUMENT } from "@angular/common";
import { HttpClient } from "@angular/common/http";
import { inject, Injectable } from "@angular/core";
import { map, of, switchMap } from "rxjs";
import { parseDigest, parseDigestIndex } from "../models/digest";

@Injectable({ providedIn: "root" })
export class DigestRepository {
  private readonly http = inject(HttpClient);
  private readonly document = inject(DOCUMENT);

  private url(path: string): string {
    return new URL("catalog/digests/" + path, this.document.baseURI).toString();
  }

  list() {
    return this.http
      .get<unknown>(this.url("index.json"), {
        headers: { "Cache-Control": "no-cache" },
      })
      .pipe(map(parseDigestIndex));
  }

  load(day: string, perspective: string) {
    return this.list().pipe(
      switchMap(({ entries, revision }) => {
        const key = entries.find(
          (entry) => entry.day === day && entry.perspective_id === perspective,
        );
        if (!key) return of(null);
        return this.http
          .get<unknown>(
            this.url(`${key.day}/${key.perspective_id}.json?rev=${revision}`),
          )
          .pipe(map((document) => parseDigest(document, key, revision)));
      }),
    );
  }
}
