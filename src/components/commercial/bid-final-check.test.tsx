import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { it, afterEach, expect, vi } from "vitest";
import { BidFinalCheck } from "./bid-final-check";
import type { Book } from "./r12-bid-editor";
afterEach(cleanup);
const book = {
  revision: 3,
  bid_revision: 2,
  package_key: "02",
  criteria: [{ review: { decision: "accept", by: "reviewer" } }],
  sections: [{ author: "other" }],
  receipts: [],
  blockers: [],
  sha256: "fixed",
  citation_count: 1,
  document: "提交证明",
} as unknown as Book;
it("审阅与正文逐版核对，撰写人不能签发", () => {
  const send = vi.fn();
  const view = (actor: string, key: string) => (
    <BidFinalCheck
      key={key}
      book={book}
      member={() => "核验员"}
      actor={actor}
      editor
      busy={false}
      send={send}
    />
  );
  const root = render(view("owner", "v1"));
  expect(screen.getByText(/核验员/)).toBeTruthy();
  const button = screen.getByText("按当前正文指纹签发");
  expect(button).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  expect(send).toHaveBeenCalledWith({
    action: "sign",
    expected_sha256: "fixed",
  });
  root.rerender(view("owner", "v2"));
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  root.rerender(view("other", "v3"));
  expect(screen.queryByRole("button")).toBeNull();
});

it("正文分段定位仍保留逐字符原文，换包、换人和换版清除勾选", () => {
  const body =
    "# 合成审计\n\n标包 02\n\n## 授权\n\n第1项\n\n条款依据 〔1〕\n\n## 引用目录\n\n1. 原文\n";
  const panel = (v: number, actor: string, lot = "02") => (
    <BidFinalCheck
      book={{
        ...book,
        sections: [
          {
            id: "s",
            author: "third",
            heading: "授权",
            wording: "第1项",
            criteria: ["a"],
          },
        ],
        package_key: lot,
        document: body,
        revision: v,
      }}
      actor={actor}
      editor
      busy={false}
      send={vi.fn()}
      member={() => "独立复核"}
    />
  );
  const view = render(panel(1, "operator"));
  const doc = screen.getByLabelText("当前正文全文");
  expect(doc.textContent).toBe(body);
  const picker = screen.getByLabelText("跳转至正文或引用目录");
  fireEvent.change(picker, { target: { value: "2" } });
  expect(doc.querySelector('[data-current="true"]')?.textContent).toContain(
    "## 引用目录",
  );
  fireEvent.click(screen.getByText("上一段"));
  expect(doc.querySelector('[data-current="true"]')?.textContent).toContain(
    "## 授权",
  );
  expect(doc.textContent).toBe(body);
  for (const changed of [
    panel(2, "operator"),
    panel(2, "reviewer"),
    panel(2, "reviewer", "03"),
  ]) {
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByText("按当前正文指纹签发")).not.toBeDisabled();
    view.rerender(changed);
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByText("按当前正文指纹签发")).toBeDisabled();
  }
});
