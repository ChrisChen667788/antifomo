import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import type { ProjectProps } from "./project-tools";
import { DeliveryControl } from "./r9-delivery-control";

const context = {
  token: "session",
  userId: "s1",
  persona: "service",
  space: { space_id: "s", role: "reviewer" },
  opportunity: { id: "opp" },
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("rechecks case access on focus and discards a root-cause draft when any selected case changes", async () => {
  let sources = ["甲", "乙", "丙"];
  let wait = Promise.resolve();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      await wait;
      return Response.json({
        items: [],
        choices: sources.map((id) => ({ id, title: id, revision: 1 })),
        has_more: false,
        more_choices: false,
      });
    }),
  );
  render(<DeliveryControl {...context} domain="recurrence" />);
  const details = screen.getByText("服务复发问题复盘", { selector: "summary" })
    .parentElement as HTMLDetailsElement;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  for (const checkbox of await screen.findAllByRole("checkbox"))
    fireEvent.click(checkbox);
  fireEvent.change(screen.getByLabelText("已知根因及依据"), {
    target: { value: "三张工单比对的根因草稿" },
  });
  let resume: () => void = () => {};
  wait = new Promise<void>((r) => {
    resume = r;
  });
  fireEvent.focus(window);
  expect(
    screen.queryByRole("button", { name: "建立复发问题复盘" }),
  ).not.toBeInTheDocument();
  await act(async () => {
    resume();
  });
  expect(screen.getByDisplayValue("三张工单比对的根因草稿")).toBeVisible();
  wait = Promise.resolve();
  sources = ["甲", "乙"];
  fireEvent.focus(window);
  const form = await screen.findByRole("button", { name: "建立复发问题复盘" });
  expect(form).toBeVisible();
  expect(screen.getAllByRole("checkbox")).toHaveLength(2);
  expect(screen.getByLabelText("已知根因及依据")).toHaveValue("");
});
