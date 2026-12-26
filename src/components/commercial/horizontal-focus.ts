import type { FocusEvent } from "react";

// Browser focus scrolling may stop as soon as a single pixel is visible.
// Move only the local strip, without changing the reader's vertical position.
export function revealItem(bar: HTMLElement, item: Element | null, margin = 5) {
  if (!item || bar.scrollWidth <= bar.clientWidth) return;
  const target = item.getBoundingClientRect();
  const rect = bar.getBoundingClientRect();
  if (!rect.width) return;
  const inset = Math.min(margin, Math.max(0, (rect.width - target.width) / 2));
  if (target.left < rect.left + inset)
    bar.scrollLeft += target.left - rect.left - inset;
  else if (target.right > rect.right - inset)
    bar.scrollLeft += target.right - rect.right + inset;
}

export function revealFocusedItem(event: FocusEvent<HTMLElement>) {
  const { target, currentTarget } = event;
  if (target.matches("button:focus-visible,summary:focus-visible")) {
    revealItem(currentTarget, target);
  }
}
