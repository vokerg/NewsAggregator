import { isDay } from "./catalog-index";
import {
  hasExactKeys,
  isPublicText,
  isRecord,
  isZonedTimestamp,
  parseCatalog,
} from "./catalog-parser";
import { NewsItem } from "./news";

export interface DigestKey {
  readonly day: string;
  readonly perspective_id: string;
}

export interface DigestIndex {
  readonly revision: string;
  readonly entries: readonly DigestKey[];
}

export interface DigestGroup {
  readonly label: string;
  readonly articles: readonly NewsItem[];
}

export interface PerspectiveDigest extends DigestKey {
  readonly timezone: string;
  readonly windowStart: string;
  readonly windowEnd: string;
  readonly frozenAt: string;
  readonly inputRevision: string;
  readonly coverage: string;
  readonly inputCount: number;
  readonly selectedCount: number;
  readonly groups: readonly DigestGroup[];
}

function isPerspective(value: unknown): value is string {
  return typeof value === "string" && /^[a-z][a-z0-9-]{0,79}$/.test(value);
}

function isDigestKey(value: unknown): value is DigestKey {
  return (
    isRecord(value) &&
    hasExactKeys(value, ["day", "perspective_id"]) &&
    isDay(value["day"]) &&
    isPerspective(value["perspective_id"])
  );
}

export function parseDigestIndex(value: unknown): DigestIndex {
  if (
    !isRecord(value) ||
    !hasExactKeys(value, ["schema_version", "revision", "entries"]) ||
    value["schema_version"] !== 1 ||
    typeof value["revision"] !== "string" ||
    !/^digests-[a-f0-9]{24}$/.test(value["revision"]) ||
    !Array.isArray(value["entries"]) ||
    value["entries"].length > 120 ||
    !value["entries"].every(isDigestKey)
  ) {
    throw new Error("Unsupported digest index");
  }
  const keys = value["entries"].map(
    (entry) => entry.day + "/" + entry.perspective_id,
  );
  if (new Set(keys).size !== keys.length) {
    throw new Error("Duplicate digest key");
  }
  return { revision: value["revision"], entries: value["entries"] };
}

function isUtc(value: unknown): value is string {
  return isZonedTimestamp(value) && value.endsWith("Z");
}

export function parseDigest(
  value: unknown,
  key: DigestKey,
  revision: string,
): PerspectiveDigest {
  if (
    !isRecord(value) ||
    !hasExactKeys(value, [
      "schema_version",
      "revision",
      "day",
      "perspective_id",
      "timezone",
      "window_start",
      "window_end",
      "frozen_at",
      "input_revision",
      "coverage_status",
      "inputs",
      "groups",
      "items",
    ]) ||
    value["schema_version"] !== 1 ||
    value["revision"] !== revision ||
    value["day"] !== key.day ||
    value["perspective_id"] !== key.perspective_id ||
    !isPublicText(value["timezone"], 100) ||
    !isUtc(value["window_start"]) ||
    !isUtc(value["window_end"]) ||
    !isUtc(value["frozen_at"]) ||
    !isPublicText(value["input_revision"], 29) ||
    !/^data-[a-f0-9]{24}$/.test(value["input_revision"]) ||
    !isPublicText(value["coverage_status"], 7) ||
    !["unknown", "idle", "ok", "partial", "failed"].includes(
      value["coverage_status"],
    ) ||
    !Array.isArray(value["inputs"]) ||
    value["inputs"].length > 500 ||
    !Array.isArray(value["groups"]) ||
    value["groups"].length > 12 ||
    !Array.isArray(value["items"]) ||
    value["items"].length > 48
  ) {
    throw new Error("Unsupported digest");
  }
  const start = Date.parse(value["window_start"]);
  const end = Date.parse(value["window_end"]);
  const frozen = Date.parse(value["frozen_at"]);
  const duration = end - start;
  if (duration < 23 * 3600000 || duration > 25 * 3600000 || frozen < end) {
    throw new Error("Invalid digest window");
  }
  const inputs = new Map<string, number>();
  for (const input of value["inputs"]) {
    if (
      !isRecord(input) ||
      !hasExactKeys(input, ["id", "timestamp"]) ||
      typeof input["id"] !== "string" ||
      !/^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(input["id"]) ||
      !isUtc(input["timestamp"]) ||
      Date.parse(input["timestamp"]) < start ||
      Date.parse(input["timestamp"]) >= end ||
      inputs.has(input["id"])
    ) {
      throw new Error("Invalid frozen digest input");
    }
    inputs.set(input["id"], Date.parse(input["timestamp"]));
  }

  const catalog = parseCatalog({
    schema_version: 1,
    revision,
    items: value["items"],
  });
  const items = new Map(catalog.items.map((item) => [item.id, item]));
  const used = new Set<string>();
  const labels = new Set<string>();
  const groups: DigestGroup[] = [];
  for (const group of value["groups"]) {
    if (
      !isRecord(group) ||
      !hasExactKeys(group, ["label", "item_ids"]) ||
      !isPublicText(group["label"], 120) ||
      labels.has(group["label"]) ||
      !Array.isArray(group["item_ids"]) ||
      group["item_ids"].length === 0 ||
      group["item_ids"].length > 48
    ) {
      throw new Error("Invalid digest topic");
    }
    labels.add(group["label"]);
    const articles = group["item_ids"].map((id: unknown) => {
      const item = typeof id === "string" ? items.get(id) : undefined;
      const timestamp = item && inputs.get(item.id);
      if (
        !item ||
        timestamp === undefined ||
        used.has(item.id) ||
        !item.perspective_ids.includes(key.perspective_id) ||
        Date.parse(item.first_seen_at) > frozen ||
        ![item.published_at, item.first_seen_at].some(
          (date) => date !== null && Date.parse(date) === timestamp,
        )
      ) {
        throw new Error("Invalid digest citation");
      }
      used.add(item.id);
      return item;
    });
    groups.push({ label: group["label"], articles });
  }
  if (used.size !== items.size) throw new Error("Unreferenced digest metadata");
  return {
    ...key,
    timezone: value["timezone"],
    windowStart: value["window_start"],
    windowEnd: value["window_end"],
    frozenAt: value["frozen_at"],
    inputRevision: value["input_revision"],
    coverage: value["coverage_status"],
    inputCount: inputs.size,
    selectedCount: used.size,
    groups,
  };
}
