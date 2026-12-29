import type { DesignLayout } from "./slides-design";
import type { SlideBrand } from "./slides-types";

// Only these aggregate values may enter the editor. Never store this object in
// SlideDeck: working files, rendering and model requests share that schema.
export interface LocalStyle {
  format: "af-style-1";
  pages: number;
  decks: number;
  assets: number;
  accent: string;
  points: number[][];
}

const columns: Record<DesignLayout, number> = {
  brief: 0,
  compare: 1,
  evidence: 2,
  journey: 3,
  layers: 4,
};
const maxBytes = 16 * 1024;

export function relativeLuminance(hex: string) {
  const [r, g, b] = [0, 2, 4].map((offset) => {
    const v = parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return r * 0.2126 + g * 0.7152 + b * 0.0722;
}

function readableOnWhite(hex: string) {
  return 1.05 / (0.05 + relativeLuminance(hex)) >= 4.5;
}

function count(value: unknown, min: number): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= min &&
    value <= 10_000_000
  );
}

export function parseLocalStyle(text: string): LocalStyle | undefined {
  // The format has exactly six members and no nested objects. JSON.parse by
  // itself would silently accept repeated keys (including escaped spellings).
  if (text.length > maxBytes || text.split(":").length !== 7) return;
  let raw: Partial<LocalStyle>;
  try {
    raw = JSON.parse(text);
  } catch {
    return;
  }
  if (
    !raw ||
    typeof raw !== "object" ||
    Object.keys(raw).sort().join(",") !==
      "accent,assets,decks,format,pages,points"
  )
    return;
  const { format, pages, decks, assets, accent, points } = raw;
  if (
    format !== "af-style-1" ||
    !count(decks, 3) ||
    !count(pages, decks) ||
    !count(assets, 0) ||
    typeof accent !== "string" ||
    !/^[0-9A-F]{6}$/.test(accent) ||
    !readableOnWhite(accent) ||
    !Array.isArray(points) ||
    points.length !== 3 ||
    !points.every(
      (row) =>
        Array.isArray(row) &&
        row.length === 5 &&
        row.every((p) => Number.isInteger(p) && p >= -8 && p <= 8),
    )
  )
    return;
  return { format, pages, decks, assets, accent, points };
}

export function readLocalStyle(file: File): Promise<LocalStyle | undefined> {
  if (!/\.json$/i.test(file.name) || file.size === 0 || file.size > maxBytes) {
    return Promise.resolve(undefined);
  }
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(parseLocalStyle(String(reader.result)));
    reader.onabort = reader.onerror = () => resolve(undefined);
    reader.readAsText(file, "UTF-8");
  });
}

export function localStyleWeights(style: LocalStyle, body: string[]) {
  const chars = body.reduce((n, line) => n + Array.from(line.trim()).length, 0);
  const row = style.points[chars <= 100 ? 0 : chars <= 200 ? 1 : 2];
  return (layout: DesignLayout) => row[columns[layout]];
}

export function localStyleBrand(style: LocalStyle): SlideBrand {
  return {
    paper: "FFFFFF",
    ink: "132C43",
    accent: style.accent,
    heading: "Noto Sans CJK SC",
    body: "Noto Sans CJK SC",
    headingLatin: "Liberation Sans",
    bodyLatin: "Liberation Sans",
    logo: null,
  };
}
