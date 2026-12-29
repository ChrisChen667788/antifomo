// Port of PPT Master visualization_layout/geometry.py, copyright 2025-2026
// Hugo He (MIT, docs/slide-studio/licenses/PPT-Master.txt). Match Python's
// Decimal at exact grid boundaries despite binary floating-point rounding.
export function chartAxis(
  values: number[],
  unit: string,
): [number, number, number] {
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values);
  if (hi === lo || !Number.isFinite(lo) || !Number.isFinite(hi))
    return [0, 1, 0.2];
  const pad = (hi - lo) * 0.06;
  const low = lo ? lo - pad : 0;
  let high = hi ? hi + pad : 0;
  if ((unit === "%" || unit === "％") && lo === 0 && hi <= 100)
    high = Math.min(high, 100);
  const goal = (high - low) / 5;
  const power = 10 ** Math.floor(Math.log10(goal));
  const step =
    ([1, 2, 2.5, 3, 4, 5, 10].find((f) => f * power >= goal * (1 - 1e-12)) ??
      10) * power;
  const clean = (val: number) => Number(val.toPrecision(12)) || 0;
  return [
    clean(Math.floor(low / step + 1e-12) * step),
    clean(Math.ceil(high / step - 1e-12) * step),
    clean(step),
  ];
}
