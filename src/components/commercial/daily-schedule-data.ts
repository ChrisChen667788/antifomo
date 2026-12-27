export type ScheduleProject = {
  id: string;
  title: string;
  deadline?: string | null;
};
export type ScheduleEntry = ScheduleProject & {
  due: number | null;
  day: string;
  minute: string;
  bucket: "overdue" | "today" | "later" | "undated";
};
export type ScheduleInput = {
  projects: ScheduleProject[];
  zone: string;
  now: string;
  lang: "zh" | "en";
  open: (id: string) => void;
};

// An unzoned string must never be interpreted in the browser's own zone.
export function instant(value?: string | null) {
  const parts = value?.match(
    /^(\d{4})-(\d\d)-(\d\d)T([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d{1,9})?)?(Z|[+-](?:0\d|1\d|2[0-3]):[0-5]\d)$/i,
  );
  if (!value || !parts) return null;
  const day = value.slice(0, 10);
  const midnight = new Date(day + "T00:00:00Z");
  if (
    !Number.isFinite(midnight.getTime()) ||
    midnight.toISOString().slice(0, 10) !== day
  )
    return null;
  const epoch = Date.parse(value);
  return Number.isFinite(epoch) ? epoch : null;
}

function clock(zone: string) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    calendar: "gregory",
    numberingSystem: "latn",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZoneName: "longOffset",
  });
}
function local(formatter: Intl.DateTimeFormat, at: number) {
  const tokens = Object.fromEntries(
    formatter.formatToParts(at).map((part) => [part.type, part.value]),
  );
  return {
    day: [tokens.year, tokens.month, tokens.day].join("-"),
    minute:
      tokens.hour +
      ":" +
      tokens.minute +
      " " +
      tokens.timeZoneName
        .replace("GMT", "UTC")
        .replace(/^UTC[+-]00:00$/, "UTC"),
  };
}

export function schedule(
  projects: ScheduleProject[],
  zone: string,
  now: string,
) {
  const epoch = instant(now);
  if (epoch === null) return null;
  let formatter: Intl.DateTimeFormat;
  let fallback = false;
  try {
    formatter = clock(zone);
  } catch {
    formatter = clock("UTC");
    fallback = true;
  }
  const point = local(formatter, epoch);
  const rows: ScheduleEntry[] = [];
  const ids = new Set<string>();
  for (const item of projects) {
    if (ids.has(item.id)) continue;
    ids.add(item.id);
    const due = instant(item.deadline);
    const date = due === null ? { day: "", minute: "" } : local(formatter, due);
    rows.push({
      ...item,
      ...date,
      due,
      bucket:
        due === null
          ? "undated"
          : due < epoch
            ? "overdue"
            : date.day === point.day
              ? "today"
              : "later",
    });
  }
  rows.sort((a, b) => (a.due ?? Infinity) - (b.due ?? Infinity));
  // Search the real next day boundary. A calendar day need not have 24 hours.
  let low = Math.floor(epoch / 60000),
    high = low + 48 * 60;
  while (high - low > 1) {
    const mid = Math.floor((low + high) / 2);
    if (local(formatter, mid * 60000).day === point.day) low = mid;
    else high = mid;
  }
  const available = Math.max(0, Math.floor((high * 60000 - epoch) / 60000));
  return {
    rows,
    zone: fallback ? "UTC" : zone,
    fallback,
    epoch,
    point,
    available,
    tomorrow: local(formatter, high * 60000).day,
  };
}
export type Timeline = NonNullable<ReturnType<typeof schedule>>;
