import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { R11Delivery, publicRecord } from "./r11-delivery";
import {
  lotActions,
  operationBody,
  type Board,
  type Lot,
} from "./r11-delivery-fields";

const props = {
  token: "isolated",
  userId: "person",
  persona: "sa",
  space: { space_id: "space", role: "editor" },
  opportunity: { id: "project" },
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const scope = {
  delivery_id: "delivery",
  purpose: "internal",
  revision: 3,
  item_id: "item",
  title: "业务系统接口",
  criteria: "响应可达",
};
const lot: Lot = {
  id: "lot",
  revision: 1,
  scope_title: scope.title,
  criteria: scope.criteria,
  data: {
    title: "接口批次",
    boundary: "业务系统",
    scope,
    state: "draft",
    dependencies: [],
    samples: [],
    packets: [],
    watches: [],
  },
};
const initial: Board = {
  items: [],
  choices: [scope],
  unmapped: [scope],
  tickets: [],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("creates a lot from the frozen row and loads the persisted revision before planning the sample", async () => {
  let board = initial;
  const submitted: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url, init: RequestInit) => {
      if (init.method === "POST") {
        submitted.push(JSON.parse(String(init.body)));
        board = { ...initial, unmapped: [], items: [lot] };
        return Response.json(lot);
      }
      return Response.json(board);
    }),
  );
  render(<R11Delivery {...props} />);
  fireEvent.change(await screen.findByLabelText("冻结范围条目"), {
    target: { value: "delivery/3/internal/item" },
  });
  fireEvent.change(screen.getByLabelText("验收批次"), {
    target: { value: lot.data.title },
  });
  fireEvent.change(screen.getByLabelText("本批边界"), {
    target: { value: lot.data.boundary },
  });
  fireEvent.click(screen.getByRole("button", { name: "建立验收批次" }));
  expect(
    await screen.findByRole("button", { name: "制定抽样方案" }),
  ).toBeVisible();
  expect(submitted[0]).toMatchObject({
    expected_revision: 0,
    scope: {
      delivery_id: "delivery",
      item_id: "item",
      purpose: "internal",
      revision: 3,
    },
  });
  expect(submitted[0].scope).not.toHaveProperty("title");
  board = { items: [], choices: [], unmapped: [], tickets: [] };
  fireEvent.focus(window);
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "制定抽样方案" }),
    ).not.toBeInTheDocument(),
  );
  expect(await screen.findByText(/先在本商机的交付项目中冻结/)).toBeVisible();
});
it("drops late private responses when the project changes", async () => {
  let finish: ((r: Response) => void) | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      String(url).includes("/project/")
        ? new Promise<Response>((resolve) => {
            finish = resolve;
          })
        : Response.json({ ...initial, items: [], choices: [], unmapped: [] }),
    ),
  );
  const ui = render(<R11Delivery {...props} />);
  await waitFor(() => expect(finish).toBeDefined());
  ui.rerender(
    <R11Delivery
      {...props}
      opportunity={{ ...props.opportunity, id: "different" }}
    />,
  );
  await screen.findByText(/先在本商机的交付项目中冻结/);
  await act(async () => finish!(Response.json({ ...initial, items: [lot] })));
  expect(screen.queryByText("业务系统接口 · 响应可达")).not.toBeInTheDocument();
});
it("offers only same-scope service case pins and serializes the observed revision", () => {
  const board = {
    ...initial,
    tickets: [
      { id: "mine", revision: 4, title: "同一包", scope },
      {
        id: "other",
        revision: 1,
        title: "另一包",
        scope: { ...scope, item_id: "different" },
      },
    ],
  };
  const operating = { ...lot, data: { ...lot.data, state: "operating" } };
  const action = lotActions(operating, board, "service", "person", []).find(
    (a) => a.key === "watch",
  )!;
  expect(action.fields[0].options).toEqual([["mine", "同一包"]]);
  expect(
    operationBody(action, { ticket: "mine", target_minutes: "15" }, board, ""),
  ).toEqual({
    action: "watch",
    ticket: { id: "mine", revision: 4 },
    target_minutes: 15,
  });
  expect(lotActions(operating, board, "sales", "sales", [])).toEqual([]);
});

it("offers independent replacements per pending condition and sends the reason", () => {
  const history = [
    {
      from_owner_id: "old",
      to_owner_id: "departed",
      actor_id: "prior",
      reason: "换班",
      at: "2026-12-01T08:00:00Z",
    },
  ];
  const pending = {
    id: "account",
    requirement: "账号",
    owner_id: "departed",
    author: "author",
    reassignments: history,
  };
  const row = {
    ...lot,
    data: {
      ...lot.data,
      dependencies: [pending, { ...pending, id: "done", proof: "已核" }],
    },
  };
  const people = [
    "admin",
    "author",
    "departed",
    "prior",
    "service",
    "readonly",
    "sales",
  ].map((id) => ({
    user_id: id,
    name: id,
    persona: id === "sales" ? "sales" : "service",
    role: id === "readonly" ? "viewer" : "reviewer",
  }));
  const ownerActions = lotActions(row, initial, "sales", "admin", people, true);
  const reassign = ownerActions.find((a) => a.key === "reassign_dependency")!;
  expect(reassign.fields[0].options).toEqual([
    ["account/service", "账号 → service"],
  ]);
  expect(
    operationBody(
      reassign,
      { assignment: "account/service", reason: "原核实人离岗" },
      initial,
      "",
    ),
  ).toEqual({
    action: "reassign_dependency",
    dependency_id: "account",
    owner_id: "service",
    reason: "原核实人离岗",
  });
  expect(
    lotActions(row, initial, "sales", "admin", people).some(
      (a) => a.key === "reassign_dependency",
    ),
  ).toBe(false);
  expect(
    lotActions(row, initial, "sa", "author", people).some(
      (a) => a.key === "reassign_dependency",
    ),
  ).toBe(true);
  expect(ownerActions.some((a) => a.key === "protocol")).toBe(false);
});

it("locks rerun, independent verification and receipt to distinct actors and states", () => {
  const pending = {
    ...lot,
    data: {
      ...lot.data,
      state: "verification_pending",
      correction: { cause: "版本", fix: "修正", author: "fixer" },
      samples: [
        {
          tested: 10,
          passed: 9,
          percent: 90,
          meets: true,
          author: "runner",
          proof: "重跑",
        },
      ],
    },
  };
  const task = (who: string, row: Lot = pending) =>
    lotActions(row, initial, "delivery", who, []).map((a) => a.key);
  expect(task("fixer")).not.toContain("verify_sample");
  expect(task("runner")).not.toContain("verify_sample");
  expect(task("independent")).toEqual(["verify_sample"]);
  expect(
    task("independent", {
      ...pending,
      data: { ...pending.data, verifier_id: "other" },
    }),
  ).toHaveLength(0);
  expect(
    task("independent", {
      ...pending,
      data: { ...pending.data, state: "passed", history_only: true },
    }),
  ).toHaveLength(0);
});
it("keeps the authorised proposal pin and stable sample identifiers", () => {
  const board = {
    ...initial,
    needs_proposal: true,
    proposals: [
      {
        id: "poc",
        revision: 7,
        title: "样本试点",
        sample: "甲",
        environment: "环境甲",
        success: "时延达标",
      },
    ],
  };
  const protocol = lotActions(lot, board, "sa", "u", []).find(
    (a) => a.key === "protocol",
  )!;
  expect(
    operationBody(
      protocol,
      {
        proposal: "poc/7",
        sample_size: "2",
        sample_ids: "样本1\r\n样本2\n",
        minimum_percent: "90",
        baseline_minutes: "8",
      },
      board,
      "",
    ),
  ).toEqual({
    action: "protocol",
    poc_id: "poc",
    poc_revision: 7,
    sample_ids: ["样本1", "样本2"],
    sample_size: 2,
    minimum_percent: 90,
    baseline_minutes: 8,
  });
});
it("renders a customer-only transcript without people, proofs or internal notes", () => {
  const run = {
    kind: "verify_sample",
    tested: 10,
    passed: 9,
    percent: 90,
    meets: true,
    proof: "受限日志",
    author: "内部成员",
  };
  const output = publicRecord({
    packet_digest: "f".repeat(64),
    revision: 12,
    minimum_percent: 90,
    runs: [run],
  });
  expect(output).toContain("独立复验 · 检查 10 项，合格 9 项");
  expect(output).not.toMatch(/受限日志|内部成员/);
});
it("highlights changed conditions before requesting a verification and shows slow work separately", async () => {
  const row = {
    ...lot,
    data: {
      ...lot.data,
      state: "verification_pending",
      protocol: {
        sample_size: 10,
        sample_ids: ["样本1"],
        sample_name: "试验集",
        population: "一组",
        minimum_percent: 90,
        baseline_minutes: 8,
        environment: "环境甲",
        script_version: "v1",
        basis_digest: "binding",
      },
      samples: [
        {
          tested: 10,
          passed: 9,
          percent: 90,
          meets: true,
          proof: "现场原文",
          workflow_minutes: 9,
          minutes_saved: -1,
        },
      ],
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ ...initial, items: [row] })),
  );
  render(<R11Delivery {...props} />);
  expect(await screen.findByText(/全流程 9 人分钟.*增加 1/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("环境与设备版本"), {
    target: { value: "环境乙" },
  });
  expect(screen.getByText(/环境与原基线不一致/)).toBeVisible();
});
