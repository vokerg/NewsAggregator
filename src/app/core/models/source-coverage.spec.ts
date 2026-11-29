import { describe, expect, it } from "vitest";
import { parseSourceCoverage } from "./source-coverage";

const revision = "data-0123456789abcdef01234567";
const source = {
  id: "example-rss",
  name: "Example publisher",
  status: "partial",
  discovered: 2,
  extracted: 1,
  skipped: 0,
  reason: "body_unavailable",
};
const document = {
  schema_version: 1,
  revision,
  run_at: "2026-11-29T19:40:40Z",
  sources: [source],
};

describe("Source coverage report", () => {
  it("keeps validated counts from the matching catalog", () => {
    expect(parseSourceCoverage(document, revision)).toEqual({
      run_at: document.run_at,
      sources: [source],
    });
    expect(() => parseSourceCoverage(document, "data-different")).toThrow();
  });

  it("rejects duplicated sources, invented explanations and invalid counts", () => {
    for (const sources of [
      [source, source],
      [{ ...source, reason: "Unexpected server response" }],
      [{ ...source, discovered: -1 }],
      [{ ...source, original_url: "https://example.org/feed" }],
    ]) {
      expect(() =>
        parseSourceCoverage({ ...document, sources }, revision),
      ).toThrow();
    }
  });
});
