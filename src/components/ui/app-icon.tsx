import type { SVGProps } from "react";
import { WorkspaceGlyph, type Glyph } from "./workspace-glyph";

interface AppIconProps extends SVGProps<SVGSVGElement> {
  name: Glyph | "briefcase";
}
export function AppIcon({ name, ...props }: AppIconProps) {
  // Legacy action bars specify size with utility classes. Supply the matching
  // optical size for the SVG before CSS overrides its intrinsic dimensions.
  const utility = props.className?.split(/\s+/);
  const width =
    props.width ??
    props.height ??
    (utility?.includes("w-3.5") ? 14 : utility?.includes("w-4") ? 16 : 20);
  return (
    <WorkspaceGlyph
      symbol={name === "briefcase" ? "business" : name}
      {...props}
      width={width}
    />
  );
}
