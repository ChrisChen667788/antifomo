import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { businessApi, type Opportunity } from "@/lib/api/commercial-business";
import { Transfer, OpportunityWork } from "./r21-work";
import { FollowupSession, useFollowupRoster } from "./use-followup-session";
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

it("restores an edited next action without saving and keeps focus in the field", async () => {
  vi.spyOn(businessApi, "assignees").mockResolvedValue([]);
  const save = vi.spyOn(businessApi, "updateOpportunity");
  render(
    <OpportunityWork
      {...p}
      zone="Asia/Singapore"
      saved={vi.fn()}
      next={vi.fn()}
    />,
  );
  const input = screen.getByLabelText("Next action");
  expect(screen.getByText("Save next action")).toBeDisabled();
  fireEvent.change(input, { target: { value: "Review after lunch" } });
  expect(screen.getByText("Not saved")).toBeVisible();
  fireEvent.keyDown(input, { key: "Enter", ctrlKey: true, isComposing: true });
  fireEvent.click(screen.getByText("Reset"));
  expect(input).toHaveValue(o.next_action);
  expect(input).toHaveFocus();
  expect(save).not.toHaveBeenCalled();
});

function RosterAction() {
  const reconcile = useFollowupRoster();
  return <button onClick={() => reconcile([])}>Revoke project</button>;
}
function fixture() {
  vi.spyOn(businessApi, "assignees").mockResolvedValue([]);
  const me = vi
    .fn()
    .mockResolvedValue({ user_id: p.userId, spaces: [p.space] });
  const read = vi.spyOn(businessApi, "opportunity").mockResolvedValue(o);
  const update = vi.spyOn(businessApi, "updateOpportunity");
  const options = {
    ...p,
    zone: "Asia/Singapore" as const,
    saved: vi.fn(),
    next: vi.fn(),
    onForbidden: vi.fn(),
    onExpired: vi.fn(),
  };
  const guard = { current: null } as { current: (() => boolean) | null };
  const tree = (row: Opportunity | null = o, generation = 1) => (
    <FollowupSession api={{ me }} hasDrafts={guard} key={generation}>
      <RosterAction />
      {row && <OpportunityWork {...options} opportunity={row} />}
    </FollowupSession>
  );
  const view = render(tree());
  const type = (text: string) =>
    fireEvent.change(screen.getByLabelText("Next action"), {
      target: { value: text },
    });
  type("Local changes");
  return {
    me,
    read,
    update,
    options,
    type,
    guard,
    screenFor: (row: Opportunity | null, generation?: number) =>
      view.rerender(tree(row, generation)),
  };
}

it("rechecks a parked draft, never writes it to browser storage, and only restores after explicit choice", async () => {
  const storage = vi.spyOn(Storage.prototype, "setItem");
  const { me, read, update, screenFor } = fixture();
  screenFor(null);
  screenFor({ ...o, id: "unrelated", next_action: "Other account" });
  expect(screen.getByLabelText("Next action")).toHaveValue("Other account");
  screenFor(o);
  expect(screen.queryByText("Local changes")).toBeNull();
  await screen.findByText("Local changes");
  expect(me).toHaveBeenCalledTimes(1);
  expect(read).toHaveBeenCalledWith(p.token, o.id);
  expect(screen.queryByRole("textbox")).toBeNull();
  fireEvent.click(screen.getByText("Continue with my draft"));
  await waitFor(() =>
    expect(screen.getByLabelText("Next action")).toHaveFocus(),
  );
  expect(screen.getByLabelText("Next action")).toHaveValue("Local changes");
  expect(storage).not.toHaveBeenCalled();
  expect(update).not.toHaveBeenCalled();
});

it("detects another tab's update before a save and allows a non-writing discard", async () => {
  const { read, update } = fixture();
  read.mockResolvedValue({
    ...o,
    revision: 4,
    next_action: "Other tab version",
  });
  fireEvent.click(screen.getByText("Check version"));
  expect(await screen.findByText("Other tab version")).toBeVisible();
  expect(screen.getByText("Local changes")).toBeVisible();
  fireEvent.click(screen.getByText("Discard draft"));
  expect(screen.getByLabelText("Next action")).toHaveValue("Other tab version");
  expect(screen.getByText("Save next action")).toBeDisabled();
  expect(update).not.toHaveBeenCalled();
});

it("handles a stale edit without silently rebasing and submits only the reviewed revision", async () => {
  const { read, update } = fixture();
  update
    .mockRejectedValueOnce(new CommercialApiError(409, null))
    .mockResolvedValueOnce({ ...o, revision: 5, next_action: "Local changes" });
  read.mockResolvedValue({
    ...o,
    revision: 4,
    next_action: "Changed remotely",
  });
  fireEvent.click(screen.getByText("Save next action"));
  await screen.findByText("Changed remotely");
  expect(screen.queryByText("Save next action")).toBeNull();
  expect(update).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Continue with my draft"));
  expect(update).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Save next action"));
  await screen.findByText("Saved");
  expect(update.mock.calls.map((args) => args[2])).toEqual([
    { expected_revision: 3, next_action: "Local changes" },
    { expected_revision: 4, next_action: "Local changes" },
  ]);
});

it("reconciles a lost response when another tab has already committed the requested text", async () => {
  const { read, update, screenFor } = fixture();
  update.mockRejectedValueOnce(new Error("lost response"));
  read.mockResolvedValue({ ...o, revision: 4, next_action: "Local changes" });
  fireEvent.click(screen.getByText("Save next action"));
  await screen.findByText("Matches current project");
  expect(update).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Save next action")).toBeDisabled();
  screenFor(null);
  screenFor(o);
  expect(screen.getByLabelText("Next action")).toHaveValue(o.next_action);
});

it("leaves an unconfirmed conflict hidden until a successful retry reads the newer action", async () => {
  const { read, update } = fixture();
  update.mockRejectedValueOnce(new CommercialApiError(409, null));
  read
    .mockResolvedValueOnce(o)
    .mockRejectedValueOnce(new Error("temporary"))
    .mockResolvedValueOnce(o)
    .mockResolvedValueOnce({
      ...o,
      revision: 4,
      next_action: "New saved action",
    });
  fireEvent.click(screen.getByText("Save next action"));
  for (let i = 0; i < 3; i++) {
    const button = await screen.findByText("Retry check");
    expect(screen.queryByText("Local changes")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    fireEvent.click(button);
  }
  await screen.findByText("New saved action");
  expect(screen.getByText("Local changes")).toBeVisible();
  expect(update).toHaveBeenCalledTimes(1);
});

it.each([401, 403, 404, 410])(
  "clears inaccessible follow-ups after status %i",
  async (status) => {
    const { read, screenFor, options } = fixture();
    read.mockRejectedValueOnce(new CommercialApiError(status, null));
    fireEvent.click(screen.getByText("Check version"));
    await screen.findByRole("alert");
    expect(
      status === 401 ? options.onExpired : options.onForbidden,
    ).toHaveBeenCalled();
    expect(screen.queryByText("Local changes")).toBeNull();
    screenFor(null);
    screenFor(o);
    expect(screen.getByLabelText("Next action")).toHaveValue(o.next_action);
  },
);

it("discards an unmounted draft on revoked project visibility, logout, or space reset", () => {
  const { screenFor, type } = fixture();
  screenFor(null);
  fireEvent.click(screen.getByText("Revoke project"));
  screenFor(o);
  expect(screen.getByLabelText("Next action")).toHaveValue(o.next_action);
  type("New secret");
  screenFor(o, 2);
  expect(screen.getByLabelText("Next action")).toHaveValue(o.next_action);
});

it("expires parked drafts after thirty minutes even when background timers were suspended", () => {
  const { screenFor } = fixture();
  screenFor(null);
  vi.spyOn(Date, "now").mockReturnValue(Date.now() + 31 * 60 * 1000);
  const unload = new Event("beforeunload", { cancelable: true });
  fireEvent(window, unload);
  expect(unload.defaultPrevented).toBe(false);
  screenFor(o);
  expect(screen.getByLabelText("Next action")).toHaveValue(o.next_action);
});

it("does not reveal parked text when the same user lost the edit role", async () => {
  const { screenFor, me, read } = fixture();
  screenFor(null);
  me.mockResolvedValueOnce({
    user_id: p.userId,
    spaces: [{ ...p.space, role: "viewer" }],
  });
  screenFor(o);
  await screen.findByRole("alert");
  expect(read).not.toHaveBeenCalled();
  expect(screen.queryByText("Local changes")).toBeNull();
});

it("masks draft text while hidden and ignores an earlier visible tab's delayed response", async () => {
  const { read } = fixture();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  const visibility = (value: boolean) => {
    hidden.mockReturnValue(value);
    fireEvent(document, new Event("visibilitychange"));
  };
  let release!: (o: Opportunity) => void;
  read
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          release = resolve;
        }),
    )
    .mockResolvedValueOnce({ ...o, revision: 5, next_action: "Newest" });
  visibility(true);
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByText("Local changes")).toBeNull();
  visibility(false);
  await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
  expect(screen.queryByText("Local changes")).toBeNull();
  visibility(true);
  visibility(false);
  await screen.findByText("Newest");
  await act(async () =>
    release({ ...o, revision: 4, next_action: "Old version" }),
  );
  expect(screen.queryByText("Old version")).toBeNull();
  expect(screen.getByText("Newest")).toBeVisible();
});

it("exposes only a yes/no guard to workspace actions while edits survive ordinary navigation", async () => {
  const { guard, screenFor } = fixture();
  expect(guard.current?.()).toBe(true);
  screenFor(null);
  expect(guard.current?.()).toBe(true);
  const leave = new Event("beforeunload", { cancelable: true });
  fireEvent(window, leave);
  expect(leave.defaultPrevented).toBe(true);
  screenFor(o);
  await screen.findByText("Local changes");
  fireEvent.click(screen.getByText("Discard draft"));
  expect(guard.current?.()).toBe(false);
  cleanup();
  expect(guard.current).toBeNull();
});

it("never replaces a newer project received while reading the server copy", async () => {
  const { read, screenFor, options } = fixture();
  let resolve!: (row: Opportunity) => void;
  read
    .mockImplementationOnce(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    )
    .mockResolvedValueOnce({ ...o, revision: 6, next_action: "Current copy" });
  fireEvent.click(screen.getByText("Check version"));
  await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
  screenFor({ ...o, revision: 6, next_action: "Current copy" });
  await act(async () =>
    resolve({ ...o, revision: 5, next_action: "Obsolete copy" }),
  );
  expect(screen.queryByText("Obsolete copy")).toBeNull();
  expect(options.saved).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Retry check"));
  expect(await screen.findByText("Current copy")).toBeVisible();
  expect(screen.getByText("Local changes")).toBeVisible();
});
