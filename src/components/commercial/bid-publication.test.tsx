import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { BidPublication } from "./bid-publication";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const input = { url: "/bid", token: "team", receipt: "proof", revision: 8 };
const data = {
  stage: "prepared",
  may_review: false,
  manifest: {
    book_revision: 8,
    template_revision: 1,
    receipt_id: "proof",
    template: "bid_summary",
    rows: [
      {
        section_id: "sec",
        criterion_id: "row",
        heading: "审计",
        locator: "附件第 2 版",
        pin: { quote: "明确留痕" },
      },
    ],
  },
};

it("制作者只能取内部核读样张，不显示最终文件或代签按钮", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(data)),
  );
  render(<BidPublication {...input} />);
  fireEvent.click(screen.getByText("核读 Word 与 PDF"));
  await screen.findByText("取内部样张 PDF");
  expect(screen.getByText(/另一位有权限的成员/)).toBeInTheDocument();
  expect(screen.queryByText("下载已核读 PDF")).toBeNull();
  expect(screen.queryByText(/确认签发/)).toBeNull();
});

it("模板切换后拒绝旧核读回执，独立成员取样前无法确认签发", async () => {
  let release!: (r: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            release = resolve;
          }),
      )
      .mockResolvedValueOnce(
        Response.json({
          ...data,
          may_review: true,
          manifest: { ...data.manifest, template: "bid_technical" },
        }),
      ),
  );
  render(<BidPublication {...input} />);
  fireEvent.click(screen.getByText("核读 Word 与 PDF"));
  fireEvent.change(screen.getByLabelText("签发文件模板"), { target: { value: "bid_technical" } });
  await screen.findByText(/确认签发/);
  await act(async () => release(Response.json({ ...data, stage: "issued" })));
  expect(screen.queryByText("下载已核读 PDF")).toBeNull();
  expect(screen.getByText(/确认签发/)).toBeDisabled();
  fireEvent(window, new Event("offline"));
  expect(screen.queryByText("取内部样张 PDF")).toBeNull();
});
