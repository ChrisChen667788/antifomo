import { vi, it, expect, afterEach } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  act,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { ClauseReader } from "./clause-reader";
import type { Board } from "./r21-promises";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  request.mockReset();
});
const setup = (local = false, state = "review") => {
  const onAccessError = vi.fn();
  const board = {
    state,
    revision: 3,
    signal: { revision_id: "rev" },
    local_check_enabled: local,
    proposal: { quote: "尾款支付。", span_id: "one", payment: "发票后30天" },
  } as Board;
  render(
    <ClauseReader
      board={board}
      en={false}
      token="mock"
      endpoint="/check"
      onAccessError={onAccessError}
    />,
  );
  if (state !== "stale")
    fireEvent.click(screen.getByText("逐句对照已提交的条款"));
  return onAccessError;
};
const result = {
  mode: "rules",
  review_required: true,
  revision: 3,
  signal_revision: "rev",
  span_id: "one",
  matches: [
    { text: "尾款支付。", rule: true, model: false, line: 1, topic: "payment" },
  ],
  lines: 1,
  unmatched: ["service"],
  metrics: {},
  reason: "",
};
it("requires a user action and sends no quote or draft", async () => {
  request.mockResolvedValue(result);
  setup();
  expect(request).not.toHaveBeenCalled();
  expect(screen.queryByText("加用本地模型复核")).toBeNull();
  fireEvent.click(screen.getByText("按规则对照"));
  expect(await screen.findByText("尾款支付。")).toBeTruthy();
  expect(screen.getByText(/发票后30天/)).toBeTruthy();
  expect(JSON.parse(String(request.mock.calls[0][2]?.body))).toEqual({
    expected_revision: 3,
    signal_revision: "rev",
    mode: "rules",
  });
  fireEvent.click(screen.getByText("收起并清除结果"));
  expect(screen.queryByText("尾款支付。")).toBeNull();
  expect(document.activeElement?.tagName).toBe("SUMMARY");
});
it("declares busy fallback without losing rule matches", async () => {
  request.mockResolvedValue({ ...result, reason: "busy" });
  setup(true);
  fireEvent.click(screen.getByText("加用本地模型复核"));
  expect(await screen.findByText(/模型忙/)).toBeTruthy();
  expect(screen.getByText(/仅规则/)).toBeTruthy();
  expect(screen.getByText("尾款支付。")).toBeTruthy();
});
it.each([
  { revision: 2 },
  { signal_revision: "other" },
  { matches: [{ text: "假引文", topic: "service" }] },
  { span_id: "two" },
])("drops mismatched results %j", async (extra) => {
  request.mockResolvedValue({ ...result, ...extra });
  setup();
  fireEvent.click(screen.getByText("按规则对照"));
  expect(await screen.findByText(/材料或权限已改变/)).toBeTruthy();
  expect(screen.queryByText("假引文")).toBeNull();
});
it("discards a late response after cancellation", async () => {
  let release!: (v: unknown) => void;
  request.mockImplementation(
    () =>
      new Promise((resolve) => {
        release = resolve;
      }),
  );
  setup(true);
  fireEvent.click(screen.getByText("加用本地模型复核"));
  fireEvent.click(screen.getByText("停止等待"));
  expect(request.mock.calls[0][2]?.signal?.aborted).toBe(true);
  await act(async () => release(result));
  expect(screen.queryByText("尾款支付。")).toBeNull();
});
it("drops old data when hidden, forwards loss of access", async () => {
  const fail = setup();
  request
    .mockResolvedValueOnce(result)
    .mockRejectedValueOnce(new CommercialApiError(403, {}));
  fireEvent.click(screen.getByText("按规则对照"));
  await screen.findByText("尾款支付。");
  vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByText("尾款支付。")).toBeNull();
  await act(async () => {
    fireEvent.click(screen.getByText("按规则对照"));
  });
  expect(fail).toHaveBeenCalledOnce();
});
it("offers no comparison of an expired commitment", () => {
  setup(true, "stale");
  expect(screen.queryByText("加用本地模型复核")).toBeNull();
});
