import {
  hasExactKeys,
  isPublicText,
  isRecord,
  isZonedTimestamp,
} from "./catalog-parser";

const collectionStates = ["ok", "partial", "failed", "idle"] as const;
const collectionReasons = [
  "body_unavailable",
  "robots_disallowed",
  "bad_item",
  "fetch_error",
] as const;

export interface SourceCoverage {
  readonly id: string;
  readonly name: string;
  readonly status: (typeof collectionStates)[number];
  readonly discovered: number;
  readonly extracted: number;
  readonly skipped: number;
  readonly reason: (typeof collectionReasons)[number] | null;
}

export interface CollectionCoverage {
  readonly run_at: string;
  readonly sources: readonly SourceCoverage[];
}

function isCount(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 0 &&
    value <= 10_000
  );
}

function isKnown<T extends string>(
  value: unknown,
  allowed: readonly T[],
): value is T {
  return allowed.some((entry) => entry === value);
}

function isSource(value: unknown): value is SourceCoverage {
  return (
    isRecord(value) &&
    hasExactKeys(value, [
      "id",
      "name",
      "status",
      "discovered",
      "extracted",
      "skipped",
      "reason",
    ]) &&
    typeof value["id"] === "string" &&
    /^[a-z][a-z0-9-]{2,63}$/.test(value["id"]) &&
    isPublicText(value["name"], 240) &&
    isKnown(value["status"], collectionStates) &&
    isCount(value["discovered"]) &&
    isCount(value["extracted"]) &&
    isCount(value["skipped"]) &&
    (value["reason"] === null || isKnown(value["reason"], collectionReasons))
  );
}

export function parseSourceCoverage(
  value: unknown,
  revision: string,
): CollectionCoverage {
  if (
    !isRecord(value) ||
    !hasExactKeys(value, ["schema_version", "revision", "run_at", "sources"]) ||
    value["schema_version"] !== 1 ||
    value["revision"] !== revision ||
    !isZonedTimestamp(value["run_at"]) ||
    !value["run_at"].endsWith("Z") ||
    !Array.isArray(value["sources"]) ||
    value["sources"].length > 1_000 ||
    !value["sources"].every(isSource) ||
    new Set(value["sources"].map((source) => source.id)).size !==
      value["sources"].length
  ) {
    throw new Error("Unsupported source coverage report");
  }
  return { run_at: value["run_at"], sources: value["sources"] };
}
