import type { CSSProperties } from "react";
import { WorkspaceGlyph, type Glyph } from "../ui/workspace-glyph";

export type CommercialIconName = Glyph;
type IconProps = { name: Glyph; size?: number; style?: CSSProperties };
export function CommercialIcon({ name, size = 20, style }: IconProps) {
  return (
    <WorkspaceGlyph symbol={name} width={size} height={size} style={style} />
  );
}
