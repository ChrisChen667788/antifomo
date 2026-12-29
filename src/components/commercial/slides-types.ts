export type SlideTheme = "azure" | "jade" | "midnight";
export type SlideLayout = "cover" | "brief" | "flow" | "compare" | "action";
export interface Slide {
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
  route: string;
  message: string;
}
