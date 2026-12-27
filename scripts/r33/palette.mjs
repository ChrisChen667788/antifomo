// Contrast of opaque base tokens only. Rendered overlays, gradients and
// disabled states need a separate browser check.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(
  new URL(
    "../../src/components/commercial/workspace-tokens.css",
    import.meta.url,
  ),
  "utf8",
);
function luminance(color) {
  const hex = color.length === 3 ? color.replace(/./g, (x) => x + x) : color;
  assert.match(hex, /^[a-f0-9]{6}$/i);
  const weights = [0.2126, 0.7152, 0.0722];
  return hex.match(/../g).reduce((sum, byte, i) => {
    const v = parseInt(byte, 16) / 255;
    const linear = v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    return sum + weights[i] * linear;
  }, 0);
}
function token(name) {
  const pattern = new RegExp(
    "--work-" +
      name +
      ":\\s*light-dark\\(\\s*#([a-f0-9]+),\\s*#([a-f0-9]+)\\s*\\)",
    "i",
  );
  const pair = css.match(pattern);
  assert.ok(pair, "Missing opaque light/dark token: " + name);
  return pair.slice(1).map(luminance);
}
const pairs = [
  ["text", "page"],
  ["muted", "page"],
  ["muted", "selected"],
  ["accent", "page"],
  ["accent", "selected"],
  ["on-accent", "accent-fill"],
  ["on-accent", "accent"],
  ["success", "success-bg"],
  ["warning", "warning-bg"],
  ["danger", "danger-bg"],
  ["teal", "teal-bg"],
  ["focus", "page", 3],
  ["border-strong", "page", 3],
];
export const palette = pairs.map(([foreground, background, minimum = 4.5]) => {
  const front = token(foreground),
    back = token(background);
  const [light, dark] = front.map((v, i) => {
    const ratio = (Math.max(v, back[i]) + 0.05) / (Math.min(v, back[i]) + 0.05);
    assert.ok(
      ratio >= minimum,
      foreground + " / " + background + " below " + minimum,
    );
    return +ratio.toFixed(2);
  });
  return { foreground, background, minimum, light, dark };
});
