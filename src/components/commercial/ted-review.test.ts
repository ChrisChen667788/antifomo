import { expect, it } from "vitest";
import type { TedItem } from "./ted-pages";
import { compareBatches, pageDigest, type TedBatch } from "./ted-review";
const filters = {
  country: "FRA",
  cpv: "72000000",
  since: "2025-02-03",
  until: "2025-02-07",
  limit: 3,
};
const item: TedItem = {
  title: "Café municipal",
  number: "12-2025",
  language: "fra",
  codes: ["72000000", "72100000"],
  published: "2025-02-05",
  match: "category",
};
function batch(id: number, rows: TedItem[] = [item]): TedBatch {
  return {
    id,
    filters,
    pages: [
      {
        receivedAt: 5000,
        total: rows.length,
        retrieved: rows.length,
        excluded: 0,
        filters,
        items: rows,
        truncated: false,
      },
    ],
  };
}
it("does not flag reordered notices, CPV sets, whitespace or Unicode composition", () => {
  const another = { ...item, number: "22-2025" };
  const result = compareBatches(
    batch(1, [item, another]),
    batch(2, [
      another,
      {
        ...item,
        codes: [...item.codes].reverse(),
        title: "Cafe\u0301  municipal ",
      },
    ]),
  );
  expect(result).toEqual({ rows: [], unchanged: 2, limited: false });
});
it("distinguishes a language switch from an amendment and puts classification first", () => {
  const next = {
    ...item,
    title: "Municipal",
    language: "eng",
    codes: ["75100000"],
    published: "2025-02-04",
  };
  const result = compareBatches(batch(1), batch(2, [next]));
  expect(result?.rows[0].changes).toEqual([
    "classification",
    "date",
    "language",
  ]);
  expect(result?.rows[0].before?.title).toBe(item.title);
  expect(result?.rows[0].after?.title).toBe(next.title);
});
it("keeps different numbers separate even when the titles match", () => {
  const result = compareBatches(
    batch(1),
    batch(2, [{ ...item, number: "88-2025" }]),
  );
  expect(result?.rows.map((d) => d.changes)).toEqual([["seen"], ["missing"]]);
});
it("marks comparisons with overlapping or partial ranges and retains first observations", () => {
  const initial = batch(1);
  const recent = batch(2, [{ ...item, title: "Updated" }]);
  recent.pages.push(initial.pages[0]);
  const result = compareBatches(initial, recent);
  expect(result?.rows[0].changes).toEqual(["title"]);
  expect(result?.rows[0].after?.sourcePage).toBe(1);
  expect(result?.limited).toBe(true);
  const partial = batch(3);
  partial.pages[0].truncated = true;
  expect(compareBatches(initial, partial)?.limited).toBe(true);
});
it.each([
  { country: "DEU" },
  { cpv: "72100000" },
  { since: "2025-02-02" },
  { until: "2025-02-04" },
  { limit: 5 },
])("refuses mismatched conditions %j", (difference) => {
  expect(
    compareBatches(batch(1), {
      ...batch(2),
      filters: { ...filters, ...difference },
    }),
  ).toBeUndefined();
});
it("never compares obsolete or identical requests", () => {
  expect(
    compareBatches(batch(1), { ...batch(2), stale: true }),
  ).toBeUndefined();
  expect(compareBatches(batch(1), batch(1))).toBeUndefined();
  expect(compareBatches(batch(1), { ...batch(2), pages: [] })).toBeUndefined();
});
it("accepts only the backend page digest format", () => {
  const hex = "1a".repeat(32);
  expect(pageDigest(hex)).toBe(hex);
  for (const value of [hex + "a", "https://example.invalid", null, [hex]])
    expect(pageDigest(value)).toBeUndefined();
});
