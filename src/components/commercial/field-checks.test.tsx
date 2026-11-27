import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FieldChecks } from "./field-checks";
import type { Opportunity } from "@/lib/api/commercial-business";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const basis = {
  title: "测试附件",
  version: 2,
  filename: null,
  attachment_version: null,
};
const base = {
  basis,
  basis_token: "snapshot",
  revision: 0,
  closed: false,
  can_confirm: true,
  can_request: true,
  fields: [
    { key: "subject", label: "适用主体", status: "unreviewed" },
    { key: "amount", label: "金额或数值", status: "unreviewed" },
  ],
  candidates: [],
};
const props = {
  target: "bid" as const,
  recordId: "record",
  clause: "clause",
  label: "资格",
  token: "demo",
  space: { space_id: "space", name: "演练", role: "reviewer" as const },
  opportunity: { id: "deal" } as Opportunity,
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
it("records an exact Unicode character range and leaves unsupported fields open for evidence", async () => {
  const text = "🔎新报价与上次报价：30，现改为38万元";
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, opt: RequestInit) => {
      if (opt.body) {
        const payload = JSON.parse(String(opt.body));
        calls.push(payload);
        return new Response(
          JSON.stringify({
            ...base,
            revision: calls.length,
            fields: base.fields.map((f) =>
              f.key === "amount"
                ? { ...f, status: "confirmed", value: payload.value }
                : f,
            ),
          }),
        );
      }
      if (String(url).includes("/segments?"))
        return new Response(
          JSON.stringify({
            items: [{ id: "row", start: 20, paragraph: 3, page: 2, text }],
            total: 1,
            next_offset: null,
            basis_token: "snapshot",
          }),
        );
      return new Response(JSON.stringify(base));
    }),
  );
  render(<FieldChecks {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "资格 · 字段核查" }));
  await screen.findByRole("option", { name: "金额或数值" });
  fireEvent.change(screen.getByLabelText("字段", { exact: true }), {
    target: { value: "amount" },
  });
  fireEvent.click(screen.getByText("查找段落"));
  fireEvent.click(
    await screen.findByRole("button", { name: /第 2 页.*第 3 段/ }),
  );
  fireEvent.change(screen.getByLabelText("引用原文"), {
    target: { value: "现改为38万元" },
  });
  fireEvent.change(screen.getByLabelText("原文中的字段值"), {
    target: { value: "38万元" },
  });
  fireEvent.click(screen.getByText("确认此字段"));
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]).toMatchObject({
    value: "38万元",
    quote: "现改为38万元",
    segment_id: "row",
    start: 20 + Array.from(text.slice(0, text.indexOf("现改为"))).length,
    status: "confirmed",
    expected_revision: 0,
  });
  fireEvent.change(screen.getByLabelText("字段", { exact: true }), {
    target: { value: "subject" },
  });
  fireEvent.change(screen.getByLabelText("核查备注或待补资料"), {
    target: { value: "待补实名记录" },
  });
  fireEvent.click(screen.getByText("登记待补证"));
  await waitFor(() => expect(calls).toHaveLength(2));
  expect(calls[1]).toMatchObject({
    status: "needs_evidence",
    note: "待补实名记录",
    expected_revision: 1,
  });
  expect(calls[1]).not.toHaveProperty("value");
});
it("presents stale citations as previous values and withholds write controls for readers", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            ...base,
            can_confirm: false,
            can_request: false,
            fields: [
              {
                key: "amount",
                label: "金额或数值",
                status: "stale",
                value: "18万元",
                basis,
                citation: {
                  quote: "此前额度18万元",
                  start: 3,
                  end: 10,
                  page: null,
                  paragraph: 7,
                },
              },
            ],
          }),
        ),
    ),
  );
  render(<FieldChecks {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "资格 · 字段核查" }));
  await screen.findByText(/此前登记 · 18万元/);
  fireEvent.click(screen.getByText("查看原文与位置"));
  expect(screen.getByText(/原文未标页.*第 7 段/)).toBeTruthy();
  expect(screen.queryByText("确认此字段")).toBeNull();
  expect(screen.queryByText("登记待补证")).toBeNull();
});
