import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import type { ProjectProps } from "./project-tools";
import { WaveCoach } from "./wave-coach";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: ProjectProps = {
  token: "test",
  space: { space_id: "s", name: "Demo", role: "reviewer" },
  opportunity: {
    space_id: "s",
    id: "o",
    revision: 1,
  } as ProjectProps["opportunity"],
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const practice = {
  question: "预算从哪里来",
  stage: 1,
  hints: ["提示", "停止"],
  role: "销售",
  choices: { S1: "正确", S2: "错误" },
};
const initial = {
  pool: [
    {
      method: "scope",
      revision: 1,
      region: "CN",
      state: "draft",
      job: "sales",
      independent: true,
    },
  ],
  practice,
};
const sent = (n: number) => JSON.parse(String(req.mock.calls[n][2]?.body));
afterEach(() => {
  cleanup();
  req.mockReset();
});
it("retries a wrong stage and only advances on a valid action", async () => {
  req
    .mockResolvedValueOnce(initial)
    .mockResolvedValueOnce({ ...practice, retry: true, review: "不可用" })
    .mockResolvedValueOnce({ ...practice, stage: 2, question: "下一步" });
  render(<WaveCoach {...props} />);
  fireEvent.click(await screen.findByText("错误"));
  await screen.findByText(/请再试一次/);
  fireEvent.click(screen.getByText("正确"));
  expect(await screen.findByText(/下一步/)).toBeTruthy();
  expect(sent(2).answers).toEqual(["S1"]);
});
it("invalidates local mentor checks after source changes", async () => {
  req
    .mockResolvedValueOnce(initial)
    .mockResolvedValueOnce({
      redactions: [],
      blockers: [],
      trace: [],
      fingerprint: "abc",
      reviewed: false,
    })
    .mockRejectedValueOnce(new CommercialApiError(409, { code: "secret" }));
  render(<WaveCoach {...props} language="en" />);
  fireEvent.click(await screen.findByText("Mentor review"));
  fireEvent.click(screen.getByRole("checkbox", { name: "Quotation" }));
  fireEvent.click(screen.getByText("Check scope and redactions"));
  const confirm = (await screen.findByText(
    "Show checked local copy",
  )) as HTMLButtonElement;
  expect(confirm.disabled).toBe(true);
  for (const key of ["People", "Customer", "Project codes"])
    fireEvent.click(screen.getByRole("checkbox", { name: key }));
  fireEvent.click(screen.getAllByRole("checkbox", { name: "Quotation" })[1]);
  fireEvent.click(confirm);
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(sent(2).confirm).toBe("abc");
  expect(document.body.textContent).not.toContain("secret");
  expect(screen.queryByText("Show checked local copy")).toBeNull();
});
it("blocks same-origin blind questions and resets the schedule on edit", async () => {
  req
    .mockResolvedValueOnce(initial)
    .mockResolvedValueOnce({ blocked: [{ reason: "project" }], schedule: [] });
  render(<WaveCoach {...props} />);
  fireEvent.click(await screen.findByText("同题对照"));
  const origin = screen.getAllByLabelText("原项目代号")[1];
  fireEvent.change(origin, { target: { value: "a" } });
  fireEvent.click(screen.getByText("排查污染并排程"));
  await screen.findByText(/同源/);
  expect(sent(1).trial.tasks[1].origin).toBe("a");
  fireEvent.change(origin, { target: { value: "c" } });
  expect(screen.queryByText(/同源/)).toBeNull();
});
it("replays locally with an explicit action and shows misses", async () => {
  req.mockResolvedValueOnce(initial).mockResolvedValueOnce({
    before: "one",
    after: "one",
    unchanged: true,
    rehearsal: { state: "stopped" },
    rows: 52,
    target_hits: 39,
    targeted: 40,
    non_target_with_result: 1,
    misses: [{ question: 1, job: "销售" }],
  });
  render(<WaveCoach {...props} language="en" />);
  fireEvent.click(await screen.findByText("Exit drill"));
  expect(req).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Run local replay"));
  expect(await screen.findByText(/ranking unchanged/)).toBeTruthy();
  expect(screen.getByText(/Sales #1/)).toBeTruthy();
});
