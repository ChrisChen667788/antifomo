import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { intelligenceApi } from "@/lib/api/intelligence";
import { ClaimComparison } from "./claim-comparison";

const auth = {
  api: intelligenceApi,
  token: "test",
  space: { space_id: "S", name: "合成", role: "reviewer" as const },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const data = {
  buyer: "合成单位",
  identifier: "001",
  project_number: "SYN-01",
  lots: ["A", "B"].map((lot) => ({
    lot_id: lot,
    changed: lot === "A",
    revision: 1,
    token: "review-" + lot,
    selection: null,
  })),
  match_candidates: [
    {
      account_id: "acc",
      name: "合成单位",
      normalized: "合成单位",
      identifier: "001",
      match_reasons: ["strong"],
      conflicts: [] as string[],
      projects: [
        {
          opportunity_id: "opp",
          project_number: "SYN-01",
          owner_name: "合成销售",
          title: "合成项目",
          same_project: true,
          lots: [{ lot_id: "A", changed: true, eligible: true }],
        },
      ],
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("仅本包提供项目关联并提交对应标包的依据，另一个包只能沿用客户", async () => {
  const payload: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      payload.push(JSON.parse(String(init.body)));
      return Response.json({});
    }),
  );
  const refresh = vi.fn(async () => {});
  render(
    <ClaimComparison
      auth={auth}
      data={data}
      path="/signals/s"
      refresh={refresh}
    />,
  );
  fireEvent.click(screen.getByText("认领前核对客户与项目"));
  expect(screen.getByText("本包有变更")).toBeTruthy();
  fireEvent.click(screen.getByText("关联项目"));
  await waitFor(() => expect(refresh).toHaveBeenCalled());
  expect(payload[0]).toMatchObject({
    lot_id: "A",
    opportunity_id: "opp",
    token: "review-A",
    expected_revision: 1,
  });
  fireEvent.change(screen.getByLabelText(/本次核对标包/), {
    target: { value: "B" },
  });
  expect((screen.getByText("关联项目") as HTMLButtonElement).disabled).toBe(
    true,
  );
  expect(screen.queryByText("本包有变更")).toBeNull();
  fireEvent.click(screen.getByText("沿用客户"));
  await waitFor(() =>
    expect(payload[1]).toMatchObject({
      lot_id: "B",
      token: "review-B",
      account_id: "acc",
      action: "reuse",
    }),
  );
});
it("强标识冲突只允许提交核实，失权后不展示客户标识", () => {
  const conflicts = {
    ...data,
    match_candidates: [
      {
        ...data.match_candidates[0],
        identifier: "002",
        conflicts: ["identifier"],
      },
    ],
  };
  const props = { auth, path: "/signals/s", refresh: vi.fn() };
  const node = render(<ClaimComparison {...props} data={conflicts} />);
  expect((screen.getByText("核实主体") as HTMLButtonElement).disabled).toBe(
    false,
  );
  expect((screen.getByText("沿用客户") as HTMLButtonElement).disabled).toBe(
    true,
  );
  node.rerender(
    <ClaimComparison {...props} data={{ ...data, match_candidates: [] }} />,
  );
  expect(screen.queryByText(/002/)).toBeNull();
});
