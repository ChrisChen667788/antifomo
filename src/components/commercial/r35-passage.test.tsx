import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { passageHits, SourcePassage } from "./r35-passage";

afterEach(cleanup);

it("marks complete graphemes and keeps the exact source text, inline punctuation and spaces", () => {
  const text = "ＡＢＣ 🧑🏽‍💻 Cafe\u0301 and  abc · 断网复核";
  const spans = passageHits(text, "ABC café 🧑🏽‍💻 断网 网复核");
  expect(spans.map((s) => text.slice(s.start, s.end))).toEqual([
    "ＡＢＣ",
    "🧑🏽‍💻",
    "Cafe\u0301",
    "abc",
    "断网复核",
  ]);
  expect(passageHits("123 ABC", "ref:ABC #123 p:123 source:ABC")).toEqual([]);
  expect(passageHits("Verify   cost", '"Verify cost"')).toEqual([]);
});

it("cycles through literal matches without changing the quote or moving keyboard focus", () => {
  const text = "核对 [x]，断网之后仍可复核。";
  render(
    <SourcePassage
      text={text}
      query="[x] 断网 复核"
      en={false}
      className="source"
    />,
  );
  expect(document.querySelector("blockquote")?.textContent).toBe(text);
  const previous = screen.getByRole("button", { name: "原文上一处" });
  previous.focus();
  fireEvent.click(previous);
  expect(previous).toHaveFocus();
  expect(document.querySelector("mark[data-current=true]")).toHaveTextContent(
    "复核",
  );
  fireEvent.click(screen.getByRole("button", { name: "原文下一处" }));
  expect(document.querySelector("mark[data-current=true]")).toHaveTextContent(
    "[x]",
  );
});
