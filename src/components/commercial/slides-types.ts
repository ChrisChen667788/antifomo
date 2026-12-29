export type SlideTheme = "azure" | "jade" | "midnight";
export type CraftLayout = "evidence" | "journey" | "layers";
export type SlideLayout =
  "cover" | "brief" | "flow" | "compare" | "action" | CraftLayout;
export function isCraftLayout(layout: SlideLayout): layout is CraftLayout {
  return layout === "evidence" || layout === "journey" || layout === "layers";
}
export interface SlideChart {
  kind: "column" | "line";
  series: string;
  unit: string;
  points: { label: string; value: number }[];
}
export type SlideTransition = "fade" | "push" | "wipe";
export interface Slide {
  chart?: SlideChart | null;
  transition?: SlideTransition | null;
  title: string;
  layout: SlideLayout;
  body: string[];
  notes: string;
  source: string;
  locked: boolean;
  image: string;
}
export interface SlideDeck {
  title: string;
  theme: SlideTheme;
  slides: Slide[];
  warnings: string[];
}
export type SlideMode = "create" | "rewrite" | "beautify" | "revise";
export interface SlideResult {
  deck: SlideDeck;
  engine: "local" | "ollama" | "fallback" | "api";
  model_pages?: number[];
  craft?: {
    layout: string;
    citations?: { label: string; lines: number[] }[];
    covered: number[];
    missing: number[];
    flags: string[];
  };
  route: string;
  message: string;
}
