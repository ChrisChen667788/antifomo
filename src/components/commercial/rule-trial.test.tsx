import {
  cleanup,
  screen,
  render,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RuleTrial } from "./rule-trial";
import { intelligenceApi } from "@/lib/api/intelligence";
const props = {
  base: "/api/commercial/spaces/s/coverage/tracks/t",
  api: intelligenceApi,
  token: "test",
  space: { space_id: "s", name: "合成团队", role: "editor" as const },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onSaved: vi.fn(),
  manifests: [
    {
      id: "m",
      name: "采购",
      revision: 1,
      start: "2026-12-01",
      end: "2026-12-07",
      complete: true,
    },
  ],
  revision: 4,
  rules: { aliases: ["知识图谱"] },
};
const initial = {
  id: "trial",
  revision: 1,
  track_revision: 4,
  available: 1,
  complete: true,
  sample_size: 1,
  can_vote: true,
  judge: true,
  summary: null,
  status: "review",
  gaps: 1,
  items: [{ key: "sample", signal_id: "s", revision_id: "r", voted: false }],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("先盲评，缺少第二份意见禁止发布，分歧只能先裁决", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      if (init.body) {
        sent.push(JSON.parse(String(init.body)));
        return Response.json({ ...initial, revision: 2 });
      }
      return Response.json({
        items: [
          sent.length
            ? {
                ...initial,
                revision: 2,
                summary: {
                  dispute: 1,
                  minutes: 6,
                  valid_added: 0,
                  read_per_gain: null,
                },
                items: [
                  {
                    ...initial.items[0],
                    voted: true,
                    change: "added",
                    outcome: "dispute",
                  },
                ],
              }
            : initial,
        ],
      });
    }),
  );
  render(<RuleTrial {...props} />);
  fireEvent.click(await screen.findByText(/样本 1 · 待独立复核/));
  expect(screen.queryByText(/新增有效/)).toBeNull();
  expect((screen.getByText("发布核准词表") as HTMLButtonElement).disabled).toBe(
    true,
  );
  fireEvent.change(screen.getByLabelText(/能联系到业务方/), {
    target: { value: "yes" },
  });
  fireEvent.change(screen.getByLabelText(/技术适配/), {
    target: { value: "uncertain" },
  });
  fireEvent.change(screen.getByLabelText("核读分钟"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByText("提交独立意见"));
  await screen.findByText(/样本 1 · 新增 · 待裁决/);
  expect(sent[0]).toMatchObject({
    contact: "yes",
    fit: "uncertain",
    action: "vote",
    minutes: 3,
    sample_key: "sample",
  });
  expect(screen.getByText(/需核读 — 份/)).toBeTruthy();
  expect((screen.getByText("发布核准词表") as HTMLButtonElement).disabled).toBe(
    true,
  );
  fireEvent.click(screen.getByText("裁决为无效"));
  await waitFor(() =>
    expect(sent[1]).toMatchObject({
      action: "resolve",
      verdict: "invalid",
      expected_revision: 2,
    }),
  );
});
it("发布使用同一试算重签后的短时凭据，并回指前版", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      if (init.body) sent.push(JSON.parse(String(init.body)));
      const state = {
        ...initial,
        revision: 1 + sent.length,
        items: [],
        summary: { minutes: 8, valid_added: 1, read_per_gain: 2 },
      };
      return Response.json(
        init.body ? { ...state, token: "short-lived" } : { items: [state] },
      );
    }),
  );
  render(<RuleTrial {...props} />);
  await screen.findByText(/需核读 2.00 份/);
  fireEvent.click(screen.getByText(/重新核验并签发/));
  await waitFor(() =>
    expect(
      (screen.getByText("发布核准词表") as HTMLButtonElement).disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByText("发布核准词表"));
  await waitFor(() =>
    expect(sent[1]).toMatchObject({
      action: "publish",
      token: "short-lived",
      expected_revision: 2,
    }),
  );
  expect(props.onSaved).toHaveBeenCalled();
});
