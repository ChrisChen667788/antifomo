import { afterEach, vi, it, expect } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import { ReferenceDesk } from "./reference-desk";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  req.mockReset();
});

it("retains the selected occurrence and asks the server to recheck the original page", async () => {
  const row = {
    kind: "bid",
    lot: "A",
    line: 1,
    text: "测试。测试。",
    text_digest: "b".repeat(64),
    document: "c".repeat(64),
    page: 18,
    ref: "d".repeat(64),
  };
  req
    .mockResolvedValueOnce({
      snapshot: "a".repeat(64),
      entries: [row],
      disputes: [],
      can_rebuild: false,
      index_verified: false,
    })
    .mockResolvedValueOnce({
      ref: row.ref,
      start: 3,
      end: 5,
      selection: "测试",
      text: row.text,
    });
  render(
    <ReferenceDesk
      token="user"
      admin={false}
      userId="a"
      dirty={false}
      oid="o"
      en={false}
      invalidate={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("原文定位与影响范围"));
  fireEvent.change(await screen.findByLabelText("首字"), {
    target: { value: "4" },
  });
  fireEvent.change(screen.getByLabelText("末字"), { target: { value: "5" } });
  fireEvent.click(screen.getByText("复核选段"));
  await waitFor(() =>
    expect(document.querySelector("mark")?.textContent).toBe("测试"),
  );
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toEqual({
    ref: row.ref,
    start: 3,
    end: 5,
    page: 18,
    expected_text: row.text_digest,
  });
  expect(screen.queryByText("撤回材料")).toBeNull();
});
