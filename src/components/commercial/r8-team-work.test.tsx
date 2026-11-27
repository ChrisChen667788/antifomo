import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { TeamWork } from "./r8-team-work";
import type { ProjectProps } from "./project-tools";

const props = {
  token: "test",
  userId: "u",
  persona: "sales",
  space: { space_id: "s", role: "owner" },
  opportunity: { id: "o" },
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function open(label: string) {
  const detail = screen.getByText(label, { selector: "summary" })
    .parentElement as HTMLDetailsElement;
  detail.open = true;
  fireEvent(detail, new Event("toggle"));
}

it("records only selected project cards for the signed-in role", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") {
        bodies.push(JSON.parse(init.body as string));
        return Response.json({ revision: 1 });
      }
      return Response.json({
        items: [],
        choices: [
          {
            id: "plan-a",
            revision: 4,
            cards: [
              {
                action_type: "visit_sequence",
                title: "首次拜访顺序",
                target_persona: "销售",
                evidence: [],
              },
              { action_type: "bid", title: "投标要点", evidence: [] },
            ],
          },
        ],
      });
    }),
  );
  render(<TeamWork {...props} domain="agenda" />);
  open("议程与会后落实");
  expect(
    await screen.findByRole("button", { name: "保存本岗拜访议程" }),
  ).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /投标要点/ }));
  fireEvent.click(screen.getByRole("button", { name: "保存本岗拜访议程" }));
  expect(await screen.findByText("已登记 · 第 1 版")).toBeInTheDocument();
  expect(bodies).toMatchObject([
    { role: "sales", plan_id: "plan-a", cards: ["bid"], expected_revision: 0 },
  ]);
});

it("keeps a closed handoff readable without an extra sign-off button", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        choices: [],
        items: [
          {
            id: "hand",
            revision: 3,
            basis: { title: "联调验收", criteria: "完成联调" },
            data: {
              state: "accepted",
              materials: ["接口清单"],
              conditions: ["窗口需重核"],
              scope: { revision: 2 },
            },
          },
        ],
      }),
    ),
  );
  render(<TeamWork {...props} persona="delivery" domain="handoff" />);
  open("交付材料签收");
  expect(
    await screen.findByText(/交付已签收 · 冻结范围第 2 版/),
  ).toBeInTheDocument();
  expect(screen.getByText("未决条件 · 窗口需重核")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "登记交付处置" })).toBeNull();
});

it("restores a handoff draft to its verified scope after reordering and erases it on revision or withdrawal", async () => {
  const a = {
    delivery_id: "delivery",
    item_id: "A",
    purpose: "internal",
    revision: 1,
    title: "甲方接口",
  };
  const b = { ...a, item_id: "B", title: "乙方环境" };
  let choices = [a, b];
  const bodies: Record<string, unknown>[] = [];
  let hold: (() => void) | undefined;
  let pause = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") {
        bodies.push(JSON.parse(init.body as string));
        return Response.json({ revision: 1 });
      }
      if (pause)
        await new Promise<void>((resolve) => {
          hold = resolve;
        });
      return Response.json({ items: [], choices });
    }),
  );
  render(<TeamWork {...props} persona="sa" domain="handoff" />);
  open("交付材料签收");
  const field = () =>
    screen.findByRole("textbox", { name: "交接材料（每行一项）" });
  const selector = () => screen.findByRole("combobox", { name: "办理依据" });
  const select = async (name: RegExp) => {
    const value = (screen.getByRole("option", { name }) as HTMLOptionElement)
      .value;
    fireEvent.change(await selector(), { target: { value } });
  };
  fireEvent.change(await field(), { target: { value: "只给甲方的联调材料" } });
  choices = [b, a];
  pause = true;
  fireEvent.focus(window);
  expect(
    screen.queryByDisplayValue("只给甲方的联调材料"),
  ).not.toBeInTheDocument();
  await act(async () => {
    pause = false;
    hold?.();
  });
  expect(await field()).toHaveValue("只给甲方的联调材料");
  expect(
    ((await selector()) as HTMLSelectElement).selectedOptions[0].textContent,
  ).toContain("甲方接口");
  await select(/乙方环境/);
  expect(await field()).toHaveValue("");
  await select(/甲方接口/);
  expect(await field()).toHaveValue("只给甲方的联调材料");

  choices = [b, { ...a, revision: 2 }];
  fireEvent.focus(window);
  expect(
    await screen.findByRole("option", { name: "请重新选择办理依据" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "冻结交接材料清单" }),
  ).not.toBeInTheDocument();
  await select(/甲方接口/);
  expect(await field()).toHaveValue("");
  fireEvent.change(await field(), { target: { value: "新版材料" } });
  choices = [b];
  fireEvent.focus(window);
  await screen.findByRole("option", { name: "请重新选择办理依据" });
  choices = [
    b,
    { ...a, revision: 2 },
    { ...a, revision: 2 },
    { ...a, item_id: "", title: "标识缺失" },
  ];
  fireEvent.focus(window);
  await screen.findByRole("option", { name: /乙方环境/ });
  expect(
    screen.queryByRole("option", { name: /甲方接口|标识缺失/ }),
  ).toBeNull();
  choices = [b, { ...a, revision: 2 }];
  fireEvent.focus(window);
  await screen.findByRole("option", { name: /甲方接口/ });
  await select(/甲方接口/);
  expect(await field()).toHaveValue("");
  fireEvent.change(await field(), { target: { value: "复核后的材料" } });
  fireEvent.click(screen.getByRole("button", { name: "冻结交接材料清单" }));
  await screen.findByText("已登记 · 第 1 版");
  expect(bodies).toMatchObject([
    { scope: { item_id: "A", revision: 2 }, materials: ["复核后的材料"] },
  ]);
});
