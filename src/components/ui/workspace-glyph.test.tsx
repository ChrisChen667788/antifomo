import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { glyphNames, WorkspaceGlyph } from "./workspace-glyph";
import { AppIcon } from "./app-icon";
import { CommercialIcon } from "../commercial/icons";

describe("workspace pictograms", () => {
  it.each([12, 14, 16, 18, 20, 24])(
    "draws unique shapes on the shared grid at %i px",
    (size) => {
      const unique = new Set();
      for (const symbol of glyphNames) {
        const markup = renderToStaticMarkup(
          <WorkspaceGlyph symbol={symbol} width={size} />,
        );
        expect(markup).toContain('viewBox="0 0 20 20"');
        expect(markup).toContain('stroke="currentColor"');
        expect(markup).toContain('stroke-linecap="round"');
        expect(markup).toContain('aria-hidden="true"');
        expect(markup).toContain('focusable="false"');
        expect(markup).toContain('stroke-linejoin="round"');
        expect(markup).toContain(`width="${size}"`);
        expect(markup).toContain(`height="${size}"`);
        const path = markup.match(/<path d="([^"]+)"/)?.[1];
        expect(path, symbol).toBeTruthy();
        expect(unique.has(path), symbol).toBe(false);
        unique.add(path);
      }
    },
  );
  it("keeps explicit image names and classic aliases while optically sizing compact controls", () => {
    const named = renderToStaticMarkup(
      <AppIcon name="briefcase" aria-label="Projects" width={16} />,
    );
    expect(named).not.toContain("aria-hidden");
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Projects"');
    expect(named).toContain('data-glyph="business"');
    expect(named).toContain('stroke-width="1.65"');
    expect(
      renderToStaticMarkup(<CommercialIcon name="business" size={14} />),
    ).toContain('stroke-width="1.85"');
    expect(renderToStaticMarkup(<CommercialIcon name="business" />)).toContain(
      'stroke-width="1.5"',
    );
  });
  it("preserves explicit accessibility and sizing attributes when changing icon sizes", () => {
    const named = renderToStaticMarkup(
      <WorkspaceGlyph
        symbol="clock"
        height="14px"
        aria-labelledby="deadline"
      />,
    );
    expect(named).toContain('role="img"');
    expect(named).toContain('width="14px"');
    expect(named).toContain('stroke-width="1.85"');
    const decorative = renderToStaticMarkup(
      <AppIcon
        name="source"
        aria-hidden="true"
        aria-label="Paper"
        width={12}
        height={16}
        strokeWidth={1.25}
      />,
    );
    expect(decorative).toContain('aria-hidden="true"');
    expect(decorative).not.toContain('role="img"');
    expect(decorative).toContain('height="16"');
    expect(decorative).toContain('width="12"');
    expect(decorative).toContain('stroke-width="1.25"');
  });
  it.each([
    [14, "h-3.5 w-3.5"],
    [16, "w-4 h-4"],
  ] as const)(
    "applies the same %i px variant to classic utility classes as the business desk",
    (size, className) => {
      const classic = renderToStaticMarkup(
        <AppIcon name="review" className={className} />,
      );
      const desk = renderToStaticMarkup(
        <CommercialIcon name="review" size={size} />,
      );
      const full = renderToStaticMarkup(<CommercialIcon name="review" />);
      const outline = (html: string) => html.match(/<path d="([^"]+)"/)?.[1];
      expect(outline(classic)).toBe(outline(desk));
      expect(outline(classic)).not.toBe(outline(full));
      expect(classic).toContain(`width="${size}"`);
      expect(classic).toContain(`height="${size}"`);
      expect(classic.match(/stroke-width="[^"]+"/)?.[0]).toBe(
        desk.match(/stroke-width="[^"]+"/)?.[0],
      );
      const explicit = renderToStaticMarkup(
        <AppIcon name="review" className={className} width={20} />,
      );
      expect(outline(explicit)).toBe(outline(full));
    },
  );
});
