// Ephemeral, bounded to one explicitly confirmed public query. No session storage.
export type TedFilters = {
  country: string;
  cpv: string;
  since: string;
  until: string;
  limit: number;
};
export type TedItem = {
  number: string;
  language: string;
  title: string;
  published: string;
  match: "mixed" | "category" | "verify";
  codes: string[];
};
export type TedPage = {
  total: number;
  retrieved: number;
  excluded: number;
  truncated: boolean;
  filters: Omit<TedFilters, "limit"> & { limit?: number };
  items: TedItem[];
  // An older installation may only serve a single page.
  page?: number;
  page_cap?: number;
  next_page?: number | null;
  range_start?: number;
  range_end?: number;
  invalid?: number;
  duplicates?: number;
  short_page?: boolean;
  cooldown_seconds?: number;
};
export const pageCap = 10;
export function matchesRequest(
  reply: TedPage,
  filters: TedFilters,
  page: number,
) {
  const start = (page - 1) * filters.limit;
  if (
    !reply?.filters ||
    reply.filters.country !== filters.country ||
    reply.filters.cpv !== filters.cpv ||
    reply.filters.since !== filters.since ||
    reply.filters.until !== filters.until ||
    !Number.isSafeInteger(reply.total) ||
    !Number.isInteger(reply.retrieved) ||
    reply.retrieved < 0 ||
    reply.retrieved > filters.limit ||
    (reply.retrieved === 0 && (reply.total !== 0 || page !== 1)) ||
    reply.total < start + reply.retrieved ||
    !Array.isArray(reply.items) ||
    reply.items.length > reply.retrieved ||
    reply.items.some(
      (item) =>
        !item ||
        typeof item.number !== "string" ||
        !/^[0-9]{1,9}-[0-9]{4}$/.test(item.number) ||
        typeof item.title !== "string" ||
        !item.title.trim() ||
        typeof item.language !== "string" ||
        !/^[a-z]{3}$/.test(item.language) ||
        typeof item.published !== "string" ||
        item.published < filters.since ||
        item.published > filters.until ||
        !["category", "mixed", "verify"].includes(item.match) ||
        !Array.isArray(item.codes) ||
        !item.codes.length ||
        item.codes.length > 200 ||
        item.codes.some(
          (code) => typeof code !== "string" || !/^[0-9]{8}$/.test(code),
        ),
    ) ||
    new Set(reply.items.map((item) => item.number)).size !==
      reply.items.length ||
    (reply.cooldown_seconds !== undefined &&
      (!Number.isInteger(reply.cooldown_seconds) ||
        reply.cooldown_seconds < 0 ||
        reply.cooldown_seconds > 60)) ||
    reply.excluded !== reply.retrieved - reply.items.length ||
    reply.truncated !== start + reply.retrieved < reply.total
  )
    return false;
  if (reply.page === undefined) {
    return (
      page === 1 &&
      reply.next_page == null &&
      (reply.filters.limit === undefined ||
        reply.filters.limit === filters.limit)
    );
  }
  const short = reply.truncated && reply.retrieved < filters.limit;
  return (
    reply.page === page &&
    page <= pageCap &&
    reply.page_cap === pageCap &&
    reply.filters.limit === filters.limit &&
    reply.range_start === (reply.retrieved ? start + 1 : 0) &&
    reply.range_end === start + reply.retrieved &&
    reply.short_page === short &&
    reply.next_page ===
      (reply.truncated && !short && page < pageCap ? page + 1 : null) &&
    typeof reply.invalid === "number" &&
    Number.isInteger(reply.invalid) &&
    reply.invalid >= 0 &&
    typeof reply.duplicates === "number" &&
    Number.isInteger(reply.duplicates) &&
    reply.duplicates >= 0 &&
    reply.invalid + reply.duplicates === reply.excluded
  );
}

export function summarize(pages: TedPage[]) {
  const unique = new Map<string, TedItem & { sourcePage: number }>();
  let read = 0,
    excluded = 0,
    duplicates = 0,
    invalid = 0,
    overlaps = 0;
  for (const [i, page] of pages.entries()) {
    read += page.retrieved;
    excluded += page.excluded;
    duplicates += page.duplicates ?? 0;
    invalid += page.invalid ?? 0;
    for (const item of page.items) {
      if (unique.has(item.number)) overlaps++;
      else unique.set(item.number, { ...item, sourcePage: i + 1 });
    }
  }
  return {
    read,
    duplicates,
    invalid,
    overlaps,
    excluded: excluded + overlaps,
    items: Array.from(unique.values()),
  };
}
