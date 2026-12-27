import type {
  Opportunity,
  OpportunityStage,
} from "@/lib/api/commercial-business";
import type { BidSummary } from "./r7-radar";

export const zones = {
  "Europe/London": ["伦敦", "London"],
  "Asia/Singapore": ["新加坡", "Singapore"],
  "Asia/Tokyo": ["东京", "Tokyo"],
  "Asia/Kolkata": ["新德里", "New Delhi"],
  "Asia/Dubai": ["迪拜", "Dubai"],
  "Europe/Paris": ["巴黎", "Paris"],
  "Europe/Berlin": ["柏林", "Berlin"],
  "America/New_York": ["纽约", "New York"],
  "America/Los_Angeles": ["洛杉矶", "Los Angeles"],
  "Australia/Sydney": ["悉尼", "Sydney"],
  UTC: ["协调世界时", "UTC"],
} as const;
export type Zone = keyof typeof zones;
export type Language = "zh" | "en" | "both";

type Phrase = readonly [string, string];
const stages: Record<OpportunityStage, Phrase> = {
  lead: ["线索", "Lead"],
  discovery: ["需求发现", "Discovery"],
  qualified: ["已确认条件", "Qualified"],
  solution: ["方案验证", "Solution validation"],
  proposal: ["商务提案", "Proposal"],
  won: ["赢单", "Closed won"],
  lost: ["关闭或丢单", "Closed lost"],
};

type OpportunityInput = Pick<Opportunity, "stage" | "revision" | "deadline">;
type LotInput = Pick<
  BidSummary,
  | "package_key"
  | "bid_revision"
  | "deadline"
  | "deadline_status"
  | "terminated"
  | "decision_current"
  | "decision"
  | "blockers"
  | "rows"
>;

// Calendar dates alone and naive local times are not instants. No host-time-zone fallback.
function instant(value?: string | null) {
  const match = value?.match(
    /^([1-9]\d{3}-\d\d-\d\d)T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.(\d{1,9}))?)?(Z|[+-](?:0\d|1[0-3]):[0-5]\d|[+-]14:00)$/,
  );
  if (!match || match[3] === "-00:00") return null;
  const date = new Date(value!);
  const day = new Date(match[1] + "T00:00:00Z");
  if (
    !Number.isFinite(+date) ||
    !Number.isFinite(+day) ||
    !day.toISOString().startsWith(match[1])
  )
    return null;
  return { date, fraction: match[2]?.replace(/0+$/, "") };
}

function zoned(
  when: NonNullable<ReturnType<typeof instant>>,
  zone: Zone | "Asia/Shanghai",
) {
  const fields = new Intl.DateTimeFormat("en-GB", {
    calendar: "gregory",
    numberingSystem: "latn",
    hourCycle: "h23",
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZoneName: "longOffset",
  }).formatToParts(when.date);
  const p = Object.fromEntries(fields.map(({ type, value }) => [type, value]));
  const offset =
    p.timeZoneName === "GMT" ? "+00:00" : p.timeZoneName.replace(/^GMT/, "");
  if (!/^[+-]\d\d:\d\d$/.test(offset))
    throw new RangeError("Missing time zone offset");
  const sec = when.fraction
    ? ":" + p.second + "." + when.fraction
    : p.second === "00"
      ? ""
      : ":" + p.second;
  return {
    day: p.year + "-" + p.month + "-" + p.day,
    clock: p.hour + ":" + p.minute + sec,
    offset: "UTC" + offset,
  };
}

export function clocks(value: string | null, zone: Zone) {
  const time = instant(value);
  if (!time || !Object.hasOwn(zones, zone)) return null;
  try {
    const base = zoned(time, "Asia/Shanghai"),
      remote = zoned(time, zone);
    const difference = Math.round(
      (Date.parse(remote.day + "T00:00:00Z") -
        Date.parse(base.day + "T00:00:00Z")) /
        86400000,
    );
    if (!Number.isFinite(difference)) return null;
    return { base, remote, difference };
  } catch {
    // Unsupported zone data must not silently revert to the workstation's zone.
    return null;
  }
}

function version(value: number) {
  return Number.isSafeInteger(value) && value > 0 ? "v" + value : "—";
}

function lotNumber(key: string) {
  return key.trim().match(/^(?:第)?([0-9]{1,4})(?:包)?$/)?.[1];
}

// Only fixed phrases, integer versions, unambiguous lot numbers and formatted instants
// may reach the brief. In particular, never interpolate any task, owner or evidence text.
export function handoff(
  opportunity: OpportunityInput,
  lots: LotInput[],
  index: number | null,
  zone: Zone,
  language: Language,
) {
  const say = ([zh, en]: Phrase) =>
    language === "en" ? en : language === "zh" ? zh : zh + " / " + en;
  const lot = index === null ? undefined : lots[index];
  if ((index !== null && !lot) || !Object.hasOwn(zones, zone)) return null;
  const lines = [say(["仅供内部交接", "Internal handoff only"])];
  const stage = Object.hasOwn(stages, opportunity.stage)
    ? say(stages[opportunity.stage])
    : say(["阶段待核", "Stage unverified"]);
  lines.push(
    [say(["商机", "Opportunity"]), version(opportunity.revision), stage].join(
      " · ",
    ),
  );
  let date = opportunity.deadline;
  let instruction: Phrase = [
    "与主责确认下一步和跟进时间。",
    "Confirm the next action and follow-up time with the owner.",
  ];
  let reason: Phrase | undefined;
  const closed = opportunity.stage === "won" || opportunity.stage === "lost";
  if (lot) {
    const number = lotNumber(lot.package_key);
    const unique =
      number &&
      lots.filter((l) => Number(lotNumber(l.package_key)) === Number(number))
        .length === 1;
    lines.push(
      [
        unique
          ? say(["第 " + number + " 包", "Lot " + number])
          : say(["须核实标包编号", "Confirm lot reference"]),
        version(lot.bid_revision),
      ].join(" · "),
    );
    date = lot.deadline;
    if (lot.terminated)
      reason = [
        "标包已终止，请核对终止公告。",
        "Lot terminated. Check the cancellation notice.",
      ];
    else if (lot.deadline_status === "ended")
      reason = [
        "递交已截止，请核对结果。",
        "Submission closed. Check the result.",
      ];
    else if (lot.decision_current && lot.decision?.data.outcome === "decline")
      reason = [
        "本包不参与，请核对决定。",
        "No bid on this lot. Verify the decision.",
      ];
    else if (lot.deadline_status !== "upcoming")
      reason = [
        "递交时间未核准，请查最新公告。",
        "Submission time unconfirmed. Check the latest notice.",
      ];
    if (lot.decision_current && lot.decision?.data.outcome === "hold")
      instruction = [
        "本包暂缓决定，请与主责复核。",
        "Decision on hold. Check with the owner.",
      ];
    else if (lot.rows.some((r) => r.state === "failed"))
      instruction = [
        "请复核不满足的资格条件。",
        "Recheck the failed eligibility requirements.",
      ];
    else if (lot.blockers.length || lot.rows.some((r) => r.state === "gap"))
      instruction = [
        "请核实缺件或更正公告。",
        "Check missing evidence or amendments.",
      ];
    else
      instruction = [
        "请按最新公告复核递交条件。",
        "Verify submission conditions against the latest notice.",
      ];
  }
  if (closed)
    reason = [
      "商机已关闭，请核对归档和交接记录。",
      "Opportunity closed. Check the archive and handoff records.",
    ];
  const pair = reason ? null : clocks(date, zone);
  if (reason) lines.push(say(reason));
  else {
    lines.push(
      lot
        ? say(["标包递交时点", "Lot submission deadline"])
        : say([
            "内部跟进时间，非截标时间",
            "Internal follow-up only, not a bid deadline",
          ]),
    );
    if (pair) {
      const stamp = (d: typeof pair.base) =>
        [d.day, d.clock, d.offset].join(" ");
      lines.push(
        say(["北京", "Beijing"]) + "  " + stamp(pair.base),
        say(zones[zone]) + "  " + stamp(pair.remote),
      );
    } else
      lines.push(
        say([
          "缺少可换算的完整时间，请核对时区和原始记录。",
          "Time unverified. Check the source date, time and zone.",
        ]),
      );
    lines.push(say(instruction));
  }
  return { text: lines.join("\n"), pair };
}
