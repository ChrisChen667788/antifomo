import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MaterialIntake } from "./r8-material-intake";
import { AdviceRuns } from "./r8-advice-runs";
import type { ProjectProps } from "./project-tools";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const boundary = {
  token: "isolated",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const segment = {
  index: 2,
  locator: "00:04.000 → 00:09.000",
  text: "授权段落",
};
const fingerprint = "a".repeat(64);

it("sends exactly the checked segment with its file and source revision after preview", async () => {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, req: RequestInit) => {
      const body = JSON.parse(req.body as string);
      calls.push({ url, body });
      return Response.json(
        url.endsWith("preview")
          ? {
              headers: {},
              sha256: fingerprint,
              source_revision: 3,
              segments: [
                { index: 1, locator: "00:00.000 → 00:04.000", text: "未批准" },
                segment,
              ],
            }
          : {
              signal_id: "sig",
              revision_id: "rev",
              version: 1,
              selected: [2],
              captured: 1,
            },
      );
    }),
  );
  render(<MaterialIntake {...boundary} sourceId="src" spaceId="space" />);
  fireEvent.click(screen.getByText("邮件与字幕取证"));
  const file = new File(["WEBVTT"], "demo.vtt");
  Object.defineProperty(file, "arrayBuffer", {
    value: async () => new TextEncoder().encode("WEBVTT").buffer,
  });
  fireEvent.change(screen.getByLabelText(/选择 EML/), {
    target: { files: [file] },
  });
  fireEvent.click(screen.getByText("预览文件段落"));
  expect(await screen.findByText("授权段落")).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText(/00:04.000 → 00:09.000/));
  fireEvent.change(screen.getByLabelText("此份材料的授权出处网址"), {
    target: { value: "https://example.org/human" },
  });
  fireEvent.change(screen.getByLabelText("选段授权依据"), {
    target: { value: "录音归档许可" },
  });
  fireEvent.click(screen.getByText("核准并归档选段"));
  expect(await screen.findByText(/已归档 · 第/)).toBeInTheDocument();
  expect(calls).toHaveLength(2);
  expect(calls[1].body).toMatchObject({
    selected: [2],
    expected_sha256: fingerprint,
    expected_source_revision: 3,
  });
});

it("blocks adoption without verified evidence and allows the author to cancel", async () => {
  const row = {
    id: "r",
    revision: 1,
    quote: null,
    can_adopt: false,
    data: {
      role: "sa",
      max_steps: 1,
      status: "pending",
      action_title: "核对范围",
      external_cost_fen: 0,
      steps: [{ tool: "opportunity", status: "read" }],
      reference: null,
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ items: [row] })),
  );
  const props: ProjectProps = {
    ...boundary,
    persona: "sa",
    space: { space_id: "space", role: "editor", name: "测试" },
    opportunity: {
      id: "one",
      space_id: "space",
      account_id: "account",
      signal_id: "signal",
      title: "采购项目",
      owner_id: "member",
      stage: "lead",
      next_action: "核对范围",
      deadline: null,
      revision: 1,
      stage_events: [],
      actions: [],
      latest_assessment: null,
    },
    assignees: [],
  };
  render(<AdviceRuns {...props} />);
  const summary = screen.getByText("岗位建议任务");
  fireEvent.click(summary);
  const reason = await screen.findByLabelText("处置理由");
  fireEvent.change(reason, { target: { value: "等待依据" } });
  fireEvent.change(screen.getByLabelText("本人跟进期限（北京时间）"), {
    target: { value: "2030-05-01T10:00" },
  });
  await waitFor(() =>
    expect(screen.getByText("本人采纳并登记跟进")).toBeDisabled(),
  );
  expect(screen.getByText("取消本次建议")).toBeEnabled();
});
