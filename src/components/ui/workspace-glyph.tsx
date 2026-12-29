import type { SVGProps } from "react";

// A single 20-unit optical grid. Keep the 1.5-unit guard area free for round caps.
// Business objects use a silhouette or a structural cue. Action icons never include a tile.
const panel =
  "M4.5 3H15.5A2.5 2.5 0 0 1 18 5.5v9a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 2 14.5v-9A2.5 2.5 0 0 1 4.5 3Z";
const sheet =
  "M6 2h6l4 4v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm5.5.5V5a1.5 1.5 0 0 0 1.5 1.5h2.5";
const eye =
  "M1.75 10Q5 4.5 10 4.5T18.25 10Q15 15.5 10 15.5T1.75 10ZM12.5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z";
const paths = {
  // Project workflows. Each is recognisable without a colour or a badge.
  slides: "M2 3h16M3.5 3v9.5a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1V3M10 13.5v2m-3.5 2.25L10 15.5l3.5 2.25M6 10l2.75-2.75L11 9l3-3",
  network: "M12.5 4.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM7 15.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm11 0a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM10 7v3M4.5 13v-2q0-1 1-1h9q1 0 1 1v2",
  agreement: sheet + "M7 8h2m-2 4 2 2 4-4",
  coaching: "M2 7l8-4 8 4-8 4-8-4ZM5 9v5q5 4 10 0V9m3-2v6",
  directory: "M3.5 2.5H8V8H2.5V3.5a1 1 0 0 1 1-1ZM12 2.5h4.5a1 1 0 0 1 1 1V8H12ZM2.5 12H8v5.5H3.5a1 1 0 0 1-1-1ZM12 12h5.5v4.5a1 1 0 0 1-1 1H12Z",
  board: panel + "M8 3v14M8 10h10",
  folder:
    "M2 6a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2ZM2 9h16",
  today:
    "M7 4H5.5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2H13M8.5 2h3a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 1 0-3ZM6.75 11.25l2.25 2.25 4.5-5",
  radar: "M10 2a8 8 0 1 0 8 8M10 6a4 4 0 1 0 4 4M10 10l7-7M9.5 10.5l1-1",
  business:
    "M7 5V4a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v1M4 5h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM2 9q8 3.5 16 0M10 10.75V13",
  review:
    "M16 8V6l-4-4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3m2.5-15.5V5a1.5 1.5 0 0 0 1.5 1.5h2.5M7.5 10H12m-4.5 3.25H9m2.25 2 2.25 2.25 4.5-5",
  memory: "M10 2 18 6 10 10 2 6 10 2ZM2 10l8 4 8-4M2 14l8 4 8-4",
  settings:
    "M2.5 5.5H5m4.5 0h8M2.5 14.5h8m4.5 0h2.5M9.5 5.5a2.25 2.25 0 1 1-4.5 0 2.25 2.25 0 0 1 4.5 0ZM15 14.5a2.25 2.25 0 1 1-4.5 0 2.25 2.25 0 0 1 4.5 0Z",
  people:
    "M10.75 6.25a3.25 3.25 0 1 1-6.5 0 3.25 3.25 0 0 1 6.5 0ZM2 17v-1a4 4 0 0 1 4-4h3a4 4 0 0 1 4 4v1M14 3.5a3 3 0 0 1 0 5.5m1 3a4 4 0 0 1 3 4v1",
  runs: "M2 10h3l3-7 4 14 3-7h3",
  arrow: "M2.5 10h15M12 4.5l5.5 5.5-5.5 5.5",
  chevron: "m7.25 4.5 5.5 5.5-5.5 5.5",
  menu: "M2.5 4.5h15M2.5 10h15M2.5 15.5h15",
  check: "m3 10 4.5 4.5L17 5",
  clock: "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM10 5.5v5l3.25 1.75",
  search:
    "M14.75 8.5a6.25 6.25 0 1 1-12.5 0 6.25 6.25 0 0 1 12.5 0ZM13 13l4.5 4.5",
  logout: "M9 2.5H5A2 2 0 0 0 3 4.5v11a2 2 0 0 0 2 2h4M8 10h10m-4-4 4 4-4 4",
  ticket:
    "M4 4h12a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4V6a2 2 0 0 1 2-2Zm8 0v2m0 3.5v1m0 3.5v2",
  quality: "M10 2Q6 4.5 3 4.5V9q0 6 7 9 7-3 7-9V4.5Q14 4.5 10 2Zm-3 8 2 2 4-4",
  outcomes: "M4 17v-4m6 4v-6m6 6V8M3 8.5l5-4.25 3 2.25 6-4",
  import: "M10 2v10m-4-4 4 4 4-4M2.5 12v3A2 2 0 0 0 4.5 17h11a2 2 0 0 0 2-2v-3",
  handoff: "M2 6h15m-3.5-3.5L17 6l-3.5 3.5M18 14H3m3.5 3.5L3 14l3.5-3.5",
  warning:
    "M8.45 3.5a1.8 1.8 0 0 1 3.1 0l6.2 10.9a1.8 1.8 0 0 1-1.55 2.7H3.8a1.8 1.8 0 0 1-1.55-2.7ZM10 7.5v3m0 3v.25",
  external:
    "M8 3H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3M11 2.5h6.5V9m0-6.5L9 11",
  members:
    panel +
    "M9.75 8.25a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM4.5 14q3.25-4.5 6.5 0m2-6h2m-2 4h2",
  portfolio: "M9 2a8 8 0 1 0 9 9H9ZM12 2.25V8h5.75A7.75 7.75 0 0 0 12 2.25Z",
  certificate:
    "M9 16H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v2M6.5 7H13m-6.5 4H8m9 1a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM12 14.25V18l2-1.25L16 18v-3.75",
  compare:
    "M3.5 4h3A1.5 1.5 0 0 1 8 5.5v9A1.5 1.5 0 0 1 6.5 16h-3A1.5 1.5 0 0 1 2 14.5v-9A1.5 1.5 0 0 1 3.5 4Zm10 0h3A1.5 1.5 0 0 1 18 5.5v9a1.5 1.5 0 0 1-1.5 1.5h-3a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 13.5 4Z",
  studio:
    "M10 6.5V10M4 13.5V11a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v2.5M7 2.5h6v4H7ZM2 13.5h4v4H2ZM14 13.5h4v4h-4Z",
  home: "M2 9 9 2.8a1.5 1.5 0 0 1 2 0L18 9m-14-1v8a1.5 1.5 0 0 0 1.5 1.5H8v-6h4v6h2.5A1.5 1.5 0 0 0 16 16V8",
  inbox:
    "M2 11 4 4h12l2 7v4a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-4Zm0 0h4l2 2h4l2-2h4",
  bookmark: "M4.5 17.5v-13a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v13L10 14Z",
  knowledge:
    "M4 15.5V5a2.5 2.5 0 0 1 2.5-2.5H16V13H6.5a2.25 2.25 0 1 0 0 4.5H16M15 13v4M7.5 6.5h5M7.5 9.5h3",
  focus:
    "M16.5 10a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM2 10h3m10 0h3M10 2v3m0 10v3M10 9.5v1",
  summary: sheet + "M7 10h6m-6 3.5h4",
  collector:
    "M3 3a14 14 0 0 1 14 14M3 8.5a8.5 8.5 0 0 1 8.5 8.5M6.5 15.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z",
  spark:
    "M8 3q.75 6.25 7 7-6.25.75-7 7-.75-6.25-6-7 5.25-.75 6-7ZM16 2v4m-2-2h4",
  thumb:
    "M5.5 8.5l4-6Q13 2 12 6l-.5 2h4a2 2 0 0 1 2 2l-1.25 5.5A2 2 0 0 1 14 17H5.5ZM2.5 9v8",
  ignore: "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM7.5 7.5l5 5m0-5-5 5",
  refresh: "M16.75 8A7 7 0 1 0 16 13.5M16.75 3v5h-5",
  flag: "M4 18V3q3-1.5 6 0t6 0v9q-3 1.5-6 0t-6 0",
  edit: "m3 13.75 11-11a1.75 1.75 0 0 1 2.5 0l.75.75a1.75 1.75 0 0 1 0 2.5l-11 11L2.5 17.5ZM12.5 4.25 15.75 7.5",
  merge: "M3 17v-2.5Q3 11 6.5 11H10m7 6v-2.5Q17 11 13.5 11H10V2.5m-4 4 4-4 4 4",
  copy: "M5 13H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v1M9 7h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z",
  calendar: panel + "M2 8h16M6 2v3m8-3v3M6 12.5h2m4 0h2",
  source: sheet + "M10 15V9.5m-2.5 2.75L10 9.5l2.5 2.75",
  close: "M4.5 4.5l11 11m0-11-11 11",
  plus: "M3 10h14M10 3v14",
  filter: "M2 5h16M5 10h10M8 15h4",
  more: "M3 10h.4M9.8 10h.4M16.6 10h.4",
  rows: "M3.5 3h13Q18 3 18 4.5v2Q18 8 16.5 8h-13Q2 8 2 6.5v-2Q2 3 3.5 3ZM3.5 12h13q1.5 0 1.5 1.5v2q0 1.5-1.5 1.5h-13Q2 17 2 15.5v-2Q2 12 3.5 12Z",
  milestones: "M5 7a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5Zm0 11a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5ZM5 8v4m5-7.5h7m-7 11h7m-7-6h4",
  density: "M2.5 5h1m3.5 0h10.5M2.5 10h1m3.5 0h10.5M2.5 15h1m3.5 0h10.5",
  peek: panel + "M12 3v14M5.5 8h3m-3 4h1.75",
  expand: panel + "M7 3v14m4-10 3 3-3 3",
  collapse: panel + "M7 3v14m7-10-3 3 3 3",
  eye,
  concealed:
    "M2 2l16 16M5 6.3Q3 7.5 1.75 10q4 7 11.5 5M8.5 4.6Q14 3.5 18.25 10L16 13M8 8q-2 4 4 4",
  globe:
    "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM2 10h16M10 2C5.5 5.25 5.5 14.75 10 18 14.5 14.75 14.5 5.25 10 2Z",
  return: "M17 4v5.5a2 2 0 0 1-2 2H3m4-4-4 4 4 4",
};
export type Glyph = keyof typeof paths;
export const glyphNames = Object.keys(paths) as Glyph[];

// Shorten internal strokes at 16 px and below. Preserve the silhouette at
// every size so dense rows, project tabs and command search read alike.
const smallPaths: Partial<Record<Glyph, string>> = {
  agreement: sheet + "M7 11.5 9 13.5l4-4",
  coaching: "M2 7l8-4 8 4-8 4-8-4ZM5 9v5q5 4 10 0V9",
  settings: "M2 6h3m5 0h8M2 14h8m5 0h3M10 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm5 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  people: "M10 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM2 17v-1a5 4.5 0 0 1 10 0v1m1-14a3 3 0 0 1 0 6m2 3q3 1 3 5",
  outcomes: "M4 17v-3m6 3v-6m6 6V8M3 9l5-4 3 2 6-5",
  radar: "M10 2a8 8 0 1 0 8 8M10 6a4 4 0 1 0 4 4M10 10l7-7",
  folder:
    "M2 6a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2Z",
  business:
    "M7 5V3.5A1.5 1.5 0 0 1 8.5 2h3A1.5 1.5 0 0 1 13 3.5V5M4 5h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM2 10h16M10 10v2.5",
  review:
    "M16 8V6l-4-4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M7.5 7H11m-3.5 4h2.25m1 4 2.5 2.5 4.75-5.25",
  members:
    panel +
    "M10.25 8a2.25 2.25 0 1 1-4.5 0 2.25 2.25 0 0 1 4.5 0ZM5 14q3-4 6 0m2-4h2",
  ticket:
    "M4 4h12a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4V6a2 2 0 0 1 2-2Zm8 0v4m0 4v4",
  certificate:
    "M8.5 16H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v2M6.5 8h3M17 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM12 14.5V18l2-1 2 1v-3.5",
  calendar: panel + "M2 8h16M6 2v3m8-3v3M6 12.5h3",
  knowledge:
    "M4 15.5V5a2.5 2.5 0 0 1 2.5-2.5H16V13H6.5a2.25 2.25 0 1 0 0 4.5H16M15 13v4M7.5 7h5",
  spark: "M9 2Q10 9 17 10 10 11 9 18 8 11 2 10 8 9 9 2ZM16.5 3v.5",
  globe:
    "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM2 10h16M10 2q-7 8 0 16 7-8 0-16",
  peek: panel + "M12 3v14M5.5 10h3",
};

function pixels(value: SVGProps<SVGSVGElement>["width"]) {
  if (typeof value === "number") return value;
  if (value && /^\d+(?:\.\d+)?(?:px)?$/.test(value)) return parseFloat(value);
}

// Keep compact line work legible at 1x without changing the 20-unit grid.
function opticalWeight(size: number) {
  if (size <= 12) return 2;
  if (size <= 14) return 1.85;
  if (size <= 16) return 1.65;
  if (size <= 18) return 1.55;
  return 1.5;
}

export function WorkspaceGlyph({
  symbol,
  width,
  height,
  role,
  "aria-hidden": hidden,
  ...props
}: SVGProps<SVGSVGElement> & { symbol: Glyph }) {
  const size = pixels(width) ?? pixels(height) ?? 20;
  const weight = symbol === "more" ? 2.7 : opticalWeight(size);
  const named = Boolean(props["aria-label"] || props["aria-labelledby"]);
  const path = (size <= 16 && smallPaths[symbol]) || paths[symbol];
  return (
    <svg
      aria-hidden={hidden ?? (named || role ? undefined : true)}
      role={
        role ??
        (named && hidden !== true && hidden !== "true" ? "img" : undefined)
      }
      focusable="false"
      width={width ?? height ?? 20}
      height={height ?? width ?? 20}
      viewBox="0 0 20 20"
      data-glyph={symbol}
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={weight}
      {...props}
    >
      <path d={path} />
    </svg>
  );
}
