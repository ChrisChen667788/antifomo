// Leave native scrolling in control. Correct only a clipped, actively edited
// field after the visual viewport settles (keyboard opening or rotation).
export function fieldOffset(
  top: number,
  bottom: number,
  start: number,
  height: number,
) {
  const inset = 12;
  const end = start + height - inset;
  if (height < 72 || bottom <= top) return 0;
  // Don't chase the caret in a multiline editor larger than its viewport.
  if (bottom - top > height - inset * 2 && top < end && bottom > start + inset)
    return 0;
  if (top < start + inset || bottom - top > height - inset * 2)
    return top - start - inset;
  return Math.max(0, bottom - end);
}

export function keepEditingFieldVisible() {
  const viewport = window.visualViewport;
  if (!viewport || !window.matchMedia?.("(any-pointer: coarse)").matches)
    return;
  let pending: number | undefined;
  const cancel = () => window.clearTimeout(pending);
  const schedule = () => {
    cancel();
    const field = document.activeElement;
    if (
      !(
        field instanceof HTMLInputElement ||
        field instanceof HTMLTextAreaElement
      ) ||
      !field.closest(".r21-root .r21-page") ||
      field.closest('[role="dialog"],dialog') ||
      field.matches(
        ":disabled,[readonly],[type=checkbox],[type=range],[type=radio],[type=file]",
      )
    )
      return;
    pending = window.setTimeout(() => {
      if (
        document.activeElement !== field ||
        !field.isConnected ||
        viewport.scale !== 1 ||
        document.hidden
      )
        return;
      const box = field.getBoundingClientRect();
      const delta = fieldOffset(
        box.top,
        box.bottom,
        viewport.offsetTop,
        viewport.height,
      );
      if (Math.abs(delta) > 1)
        window.scrollBy({ top: delta, behavior: "instant" });
    }, 160);
  };
  viewport.addEventListener("resize", schedule);
  document.addEventListener("focusin", schedule);
  // Never pull someone back after they start reviewing another section.
  for (const name of ["pointerdown", "touchmove", "wheel"])
    document.addEventListener(name, cancel, { capture: true, passive: true });
  return () => {
    cancel();
    viewport.removeEventListener("resize", schedule);
    document.removeEventListener("focusin", schedule);
    for (const name of ["pointerdown", "touchmove", "wheel"])
      document.removeEventListener(name, cancel, true);
  };
}
