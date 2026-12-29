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
  treatment?: "focus" | "columns" | "sectionLight" | "sectionDark";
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
  brand?: SlideBrand;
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

export interface MasterGraphic {
  layer: "master" | "layout";
  shape: "rect" | "roundRect" | "ellipse";
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface SlideBrand {
  graphics?: MasterGraphic[];
  themeColors?: Record<
    | "dk2"
    | "lt2"
    | "accent2"
    | "accent3"
    | "accent4"
    | "accent5"
    | "accent6"
    | "hlink"
    | "folHlink",
    string
  >;
  paper: string;
  ink: string;
  accent: string;
  heading: string;
  body: string;
  headingLatin: string;
  bodyLatin: string;
  logo?: { image: string; x: number; y: number; w: number; h: number } | null;
}
export interface SlideMetrics {
  blocked: boolean;
  effectiveLayout: SlideLayout;
  issues: string[];
  density: number;
  balance: number;
  hierarchy: number;
  collisions: number;
  score: number;
}
export interface RenderPage {
  index: number;
  layout: SlideLayout;
  proposed: SlideLayout;
  preview: string;
  revised: string;
  before: SlideMetrics;
  after: SlideMetrics;
  action: string;
}
export interface RenderReview {
  available: boolean;
  message: string;
  pages: RenderPage[];
  changed: number[];
}
