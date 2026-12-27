import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import type { ReviewProps } from "./wave-lab";
import { WaveRuntime } from "./wave-runtime";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: ReviewProps = {
  token: "test",
  language: "en",
  space: { space_id: "s", name: "Demo", role: "owner" },
  opportunity: {
    space_id: "s",
    id: "o",
    revision: 1,
  } as ReviewProps["opportunity"],
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const status = {
  profile: "native_rules",
  history: [],
  revision: 3,
  can_rollback: false,
};
const overview = {
  lots: [{ lot: "AA", count: 1, revision: "digest" }],
  owner: true,
  capacity: 4096,
  runtimes: ["ollama"],
  status,
};
const source = {
  document: "d",
  ref: "r",
  text_digest: "t",
  text: "🧾 CNY 120.00",
  page: 4,
};
const plan = {
  count: 1,
  offset: 0,
  estimated_seconds: 15,
  batches: [{ lines: [1], upper_bound: 2000 }],
  skipped: [],
  sources: [source],
};
const sent = (i: number) => JSON.parse(String(req.mock.calls[i][2]?.body));
afterEach(() => {
  cleanup();
  req.mockReset();
});
it("keeps the model opt-in and only retries an explicit request using its original key", async () => {
  req
    .mockResolvedValueOnce(overview)
    .mockResolvedValueOnce({
      ready: true,
      reason: "ready",
      format: "gguf",
      capacity: 4096,
      max_context: 8192,
    })
    .mockRejectedValueOnce(new CommercialApiError(500, { code: "secret" }))
    .mockResolvedValueOnce({ state: "replayed", status });
  render(<WaveRuntime {...props} />);
  const compare = (await screen.findByText(
    "Compare eight cases",
  )) as HTMLButtonElement;
  expect(compare.disabled).toBe(true);
  expect(sent(0)).toEqual({});
  fireEvent.click(screen.getByText("Check readiness"));
  await screen.findByText(/gguf/);
  fireEvent.click(compare);
  fireEvent.click(await screen.findByText("Retry original request"));
  await screen.findByText("Replayed saved result");
  expect(sent(2)).toEqual({
    action: "compare",
    runtime: "ollama",
    revision: 3,
    request_key: expect.any(String),
  });
  expect(sent(2)).toEqual(sent(3));
  expect(document.body.textContent).not.toContain("secret");
});
it("submits exact integer amounts with Unicode offsets and no source text", async () => {
  req
    .mockResolvedValueOnce(overview)
    .mockResolvedValueOnce(plan)
    .mockResolvedValueOnce({ review: [{ state: "excerpt_only" }] });
  render(<WaveRuntime {...props} language="zh" />);
  fireEvent.click(await screen.findByText("估算批次"));
  const field = await screen.findByPlaceholderText("120.00");
  fireEvent.change(field, { target: { value: "120.00" } });
  fireEvent.click(screen.getByText("核对原文金额"));
  await screen.findByText(/核条款语境/);
  expect(sent(2)).toEqual({
    action: "verify",
    lot: "AA",
    revision: "digest",
    items: [
      {
        ref: "r",
        document: "d",
        text_digest: "t",
        amount_minor: 12000,
        currency: "CNY",
        start: 2,
        end: 12,
      },
    ],
  });
  fireEvent.change(screen.getByLabelText("每批秒数"), {
    target: { value: 10 },
  });
  expect(screen.queryByText(source.text)).toBeNull();
});
it("clears the source when permissions change", async () => {
  req
    .mockResolvedValueOnce(overview)
    .mockResolvedValueOnce(plan)
    .mockRejectedValueOnce(new CommercialApiError(403, {}));
  render(<WaveRuntime {...props} />);
  fireEvent.click(await screen.findByText("Estimate batches"));
  const field = await screen.findByPlaceholderText("120.00");
  fireEvent.change(field, { target: { value: "120.00" } });
  fireEvent.click(screen.getByText("Check against source"));
  await screen.findByRole("alert");
  expect(screen.queryByText(source.text)).toBeNull();
  expect(props.onForbidden).toHaveBeenCalled();
});
it("leaves the native baseline available to reviewers", async () => {
  req
    .mockResolvedValueOnce({ ...overview, owner: false, lots: [] })
    .mockResolvedValueOnce({ state: "done", status });
  render(
    <WaveRuntime {...props} space={{ ...props.space, role: "reviewer" }} />,
  );
  fireEvent.click(await screen.findByText("Run rules baseline"));
  await screen.findByText("Complete");
  expect(sent(1).action).toBe("baseline");
  expect(screen.queryByText("Compare eight cases")).toBeNull();
});
