import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { R12Radar } from "./r12-radar";
import { intelligenceApi } from "@/lib/api/intelligence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function setup(reviewer = false, openTracks?: () => void) {
  const requests: { path: string; body: Record<string, unknown> }[] = [];
  const row = {
    id: "cycle",
    name: "知识库采购",
    revision: 1,
    status: reviewer ? "paused" : "active",
    track_revision: 3,
    max_rounds: 2,
    rounds: [],
    quality: null,
    expires_at: "2026-12-08T00:00:00Z",
    sample: reviewer
      ? {
          eligible: 1,
          through_round: 1,
          items: [
            {
              key: "a".repeat(64),
              url: "https://procure.example/1",
              title: "采购意向",
              excerpt: "采购标的为知识管理系统",
              status: "open",
              mine: null,
              ballots: 0,
            },
          ],
        }
      : null,
  };
  let created = reviewer;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const path = new URL(input).pathname,
        body = JSON.parse(String(init.body || "{}"));
      requests.push({ path, body });
      if (path.endsWith("/radar-cycles")) {
        if (init.method === "POST") {
          created = true;
          return Response.json(row);
        }
        return Response.json({
          tracks: openTracks ? [] : [{ id: "track", name: "知识库采购", revision: 3 }],
          items: created ? [row] : [],
        });
      }
      if (path.endsWith("/actions")) {
        row.revision++;
        if (body.action === "pause") row.status = "paused";
        return Response.json(row);
      }
      return Response.json(row);
    }),
  );
  render(
    <R12Radar openTracks={openTracks}
      {...{
        token: "t",
        space: {
          space_id: "S",
          name: "质检",
          role: reviewer ? "reviewer" : "editor",
        },
        api: intelligenceApi,
        onForbidden: vi.fn(),
        onExpired: vi.fn(),
      }}
    />,
  );
  return requests;
}
it("opens the prerequisite without creating or starting a collection plan", async () => {
  const open = vi.fn();
  const requests = setup(false, open);
  const next = await screen.findByRole("button", { name: "前往赛道监测" });
  const reads = requests.length;
  fireEvent.click(next);
  expect(open).toHaveBeenCalledOnce();
  expect(requests).toHaveLength(reads);
  expect(screen.queryByRole("button", { name: "创建采集计划" })).toBeNull();
});

it("creates a bounded plan for a selected track and pauses at the current revision", async () => {
  const req = setup();
  fireEvent.change(await screen.findByLabelText("最多轮数"), {
    target: { value: "2" },
  });
  fireEvent.click(screen.getByText("创建采集计划"));
  fireEvent.click(await screen.findByText("暂停后续轮次"));
  await screen.findByText("恢复连续采集");
  expect(req.find((r) => r.body.track_id)?.body).toMatchObject({
    track_id: "track",
    max_rounds: 2,
    duration_hours: 24,
    sample_size: 8,
  });
  expect(
    req.find((r) => r.body.action === "pause")?.body.expected_revision,
  ).toBe(1);
});
it("shows the pinned excerpt to reviewers and submits an independent decision", async () => {
  const req = setup(true);
  await screen.findByText("采购标的为知识管理系统");
  expect(screen.queryByText("创建采集计划")).toBeNull();
  expect(screen.queryByText("恢复连续采集")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^相关$/ }));
  await waitFor(() =>
    expect(req.some((r) => r.body.action === "vote")).toBe(true),
  );
  expect(req.find((r) => r.body.action === "vote")?.body).toMatchObject({
    verdict: "relevant",
    sample_key: "a".repeat(64),
    expected_revision: 1,
  });
});
