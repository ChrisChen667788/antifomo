import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { businessApi, type Opportunity } from "@/lib/api/commercial-business";
import { Transfer, OpportunityWork } from "./r21-work";
import { LearningPanel } from "./r21-learning";
import type { TeamPanelProps } from "./r21-shared";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const o = {
  id: "project",
  space_id: "team",
  stage: "lead",
  owner_id: "me",
  revision: 3,
  next_action: "Customer B",
  deadline: "2027-01-23T18:00:00+00:00",
  title: "Synthetic account",
} as Opportunity;
const p: TeamPanelProps = {
  lang: "en",
  token: "synthetic",
  space: { space_id: "team", name: "Team", role: "owner" },
  opportunity: o,
  userId: "me",
  persona: "sales",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const request = vi.mocked(commercialRequest);
const clipboard = vi.fn();
const descriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  request.mockReset();
  clipboard.mockReset();
  if (descriptor) Object.defineProperty(navigator, "clipboard", descriptor);
  else Reflect.deleteProperty(navigator, "clipboard");
});
const handover = async () => {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: clipboard },
  });
  request.mockResolvedValue({ items: [] });
  render(<Transfer {...p} zone="Asia/Singapore" />);
  await waitFor(() => expect(request).toHaveBeenCalled());
  const action = screen.getByRole("button", { name: "Verify & copy" });
  await waitFor(() => expect(action.hasAttribute("disabled")).toBe(false));
  return action;
};
it("checks a current source before providing a bilingual internal mail template", async () => {
  vi.spyOn(businessApi, "opportunity").mockResolvedValue(o);
  const action = await handover();
  fireEvent.click(screen.getByLabelText("Include internal email template"));
  fireEvent.click(action);
  await screen.findByText("Copied");
  const [body] = clipboard.mock.calls[0];
  expect(body).toMatch(/Subject: Project handoff/);
  expect(body).toContain("2027-01-24");
  expect(body).toContain("仅供内部交接");
  expect(body).not.toContain(o.next_action);
  expect(body).not.toContain(o.title);
});
it("stops copying if the opportunity revision changes", async () => {
  vi.spyOn(businessApi, "opportunity").mockResolvedValue({ ...o, revision: 4 });
  fireEvent.click(await handover());
  expect((await screen.findByRole("alert")).textContent).toContain("Reload");
  expect(clipboard).not.toHaveBeenCalled();
});
it("does not copy after project access was withdrawn", async () => {
  vi.spyOn(businessApi, "opportunity").mockRejectedValue(
    new CommercialApiError(403, null),
  );
  fireEvent.click(await handover());
  expect((await screen.findByRole("alert")).textContent).toContain(
    "permissions",
  );
  expect(clipboard).not.toHaveBeenCalled();
});
it("preserves original user text across changes of display language", async () => {
  vi.spyOn(businessApi, "assignees").mockResolvedValue([]);
  const props = {
    ...p,
    zone: "Asia/Singapore" as const,
    saved: vi.fn(),
    next: vi.fn(),
  };
  const ui = render(<OpportunityWork {...props} />);
  fireEvent.change(screen.getByLabelText("Next action"), {
    target: { value: "Check metrics · 核对口径" },
  });
  ui.rerender(<OpportunityWork {...props} lang="zh" />);
  expect((screen.getByLabelText("下一步") as HTMLTextAreaElement).value).toBe(
    "Check metrics · 核对口径",
  );
});
it("records explicit outcomes against a pinned source without text or project names", async () => {
  const data = {
    jobs: ["sales"],
    revision: 7,
    source_revision: "rev",
    source_version: 3,
    proposal_revision: 4,
    can_record: true,
    patterns: {},
    entries: [],
    result: {
      handoff: "accepted",
      signed: false,
      paid: false,
      service: false,
      issued: true,
    },
  };
  request.mockResolvedValue(data);
  render(<LearningPanel {...p} />);
  fireEvent.change(await screen.findByLabelText("Outcome of this check"), {
    target: { value: "no_change" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Request role review" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  const body = JSON.parse(String(request.mock.calls[1][2]?.body));
  expect(body).toEqual({
    expected_revision: 7,
    action: "observe",
    impact: "no_change",
    job: "sales",
    proposal_revision: 4,
    source_revision: "rev",
    idempotency_key: expect.any(String),
  });
});
