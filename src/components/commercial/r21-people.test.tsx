import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { OrganizationPanel, PeoplePanel } from "./r21-people";
vi.mock("@/lib/api/commercial", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const send = vi.mocked(commercialRequest);
const props: TeamPanelProps = {
  space: { space_id: "same", name: "demo", role: "owner" },
  userId: "mgr",
  token: "t",
  lang: "en",
  persona: "sales",
  opportunity: { id: "aa" } as TeamPanelProps["opportunity"],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const value = {
  revision: 1,
  as_of: "2026-12-20T09:00:00Z",
  admin: true,
  units: {
    north: { name: "North", parent_id: null },
    desk: { name: "Desk", parent_id: "north" },
  },
  history: [],
  members_only: ["sa"],
  my_roles: ["sales"],
  members: [
    {
      user_id: "mgr",
      name: "Owner",
      persona: "sales",
      roles: ["sales"],
      unit_id: null,
      assignments: {},
    },
    {
      user_id: "tech",
      name: "Engineer",
      persona: "sa",
      roles: ["sa"],
      unit_id: "desk",
      assignments: { sa: { action: "grant" } },
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
it("submits only the specific project rule and revision, showing the server's actual permissions", async () => {
  send.mockResolvedValueOnce(value).mockResolvedValueOnce({
    ...value,
    revision: 2,
    my_roles: ["sales", "finance"],
  });
  render(<PeoplePanel {...props} />);
  expect(await screen.findByText("North / Desk")).toBeVisible();
  fireEvent.click(screen.getByText("Edit project roles and coverage"));
  fireEvent.change(screen.getByLabelText("Role"), {
    target: { value: "finance" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(await screen.findByText(/Sales · Finance/)).toBeVisible();
  const [url, , init] = send.mock.calls[1];
  expect(url).toBe("/api/commercial/opportunities/aa/staffing");
  expect(JSON.parse(String(init?.body))).toMatchObject({
    expected_revision: 1,
    action: "grant",
    user_id: "mgr",
    role: "finance",
  });
});
it("uses the workspace without any project, and localizes server validation", async () => {
  send
    .mockResolvedValueOnce(value)
    .mockRejectedValueOnce(new CommercialApiError(422, "cyclic_unit"));
  render(<OrganizationPanel {...props} lang="zh" />);
  fireEvent.click(await screen.findByText("维护部门、岗位和临时代岗"));
  fireEvent.change(screen.getByLabelText("部门"), {
    target: { value: "north" },
  });
  fireEvent.change(screen.getByLabelText("上级部门"), {
    target: { value: "desk" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "请勿将部门移入自身或下级",
  );
  expect(send.mock.calls[1][0]).toBe("/api/commercial/spaces/same/people");
});
it("hides editing for a non-owner and clears the old list when access is revoked", async () => {
  send
    .mockResolvedValueOnce({ ...value, admin: false })
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<PeoplePanel {...props} />);
  await screen.findByText("Engineer");
  expect(
    screen.queryByText("Edit project roles and coverage"),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByText("Reload team"));
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText("Engineer")).not.toBeInTheDocument();
});

it("edits a single member's working hours, skills and duty capacity", async () => {
  send.mockResolvedValueOnce(value).mockResolvedValueOnce({
    ...value,
    revision: 2,
    history: [
      {
        revision: 2,
        action: "shift",
        actor_id: "mgr",
        user_id: "tech",
        at: value.as_of,
      },
    ],
  });
  render(<OrganizationPanel {...props} />);
  fireEvent.click(await screen.findByText("Presales shifts and escalation"));
  const input = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  input("Choose a rule or team member", "tech");
  input("Member time zone", "Asia/Singapore");
  input("Skills", "AI，CRM");
  input("Languages", "en, zh");
  input("Open booking limit", "3");
  fireEvent.click(screen.getByRole("button", { name: "Save shift" }));
  await screen.findByText(/Saved. Check/);
  expect(JSON.parse(String(send.mock.calls[1][2]?.body))).toMatchObject({
    action: "shift",
    user_id: "tech",
    timezone: "Asia/Singapore",
    max_load: 3,
    skills: ["AI", "CRM"],
    languages: ["en", "zh"],
    days: [1, 2, 3, 4, 5],
  });
});

it("requests a qualified slot only after matching, preserving signal and booking versions", async () => {
  const base = {
    shared: true,
    ready: true,
    revision: 3,
    signal_revision: "sig",
    rows: [],
  };
  const candidate = {
    name: "Engineer",
    user_id: "tech",
    reasons: [],
    skills: ["ai"],
    languages: ["en"],
    load: 1,
    limit: 4,
    timezone: "UTC",
  };
  send
    .mockResolvedValueOnce(value)
    .mockResolvedValueOnce(base)
    .mockResolvedValueOnce({ ...base, rows: [candidate] })
    .mockResolvedValueOnce({})
    .mockResolvedValueOnce({
      ...base,
      revision: 4,
      live: true,
      slot: {
        start: "2029-02-01T10:00Z",
        end: "2029-02-01T11:00Z",
        state: "request",
        requester: "mgr",
        deliverable: "Validate solution",
        assignee: "tech",
      },
    });
  render(<PeoplePanel {...props} />);
  fireEvent.click(await screen.findByText("Check availability"));
  fireEvent.change(await screen.findByLabelText("Start (local time)"), {
    target: { value: "2029-02-01T10:00" },
  });
  fireEvent.change(screen.getByLabelText("Required skill"), {
    target: { value: "AI" },
  });
  fireEvent.click(screen.getByText("Find specialists"));
  expect(await screen.findByText("Available")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Assign to"), {
    target: { value: "tech" },
  });
  fireEvent.change(screen.getByLabelText("Expected deliverable"), {
    target: { value: "Validate solution" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Request booking" }));
  await screen.findByText("Awaiting acceptance");
  expect(send.mock.calls[3][0]).toBe(
    "/api/commercial/opportunities/aa/sales-development/pursuit",
  );
  expect(JSON.parse(String(send.mock.calls[3][2]?.body))).toMatchObject({
    action: "offer",
    expected_revision: 3,
    signal_revision: "sig",
    assignee: "tech",
    minutes: 60,
    skill: "AI",
  });
});

const empty = {
  revision: 0,
  signal_revision: "signal",
  closed: false,
  meetings: [],
  questions: [],
};
const pain = "We spend three days on checks.";
const metric = "Acceptance requires 95% accuracy.";
const call = {
  id: "call",
  at: "2026-01-10T10:00:00Z",
  facts: pain + " " + metric,
};
const withCall = { ...empty, meetings: [call] };
const impact = { topic: "pain", fact: { meeting_id: "call", quote: pain } };
const verified = { ...withCall, revision: 1, questions: [impact] };
it("records an English first visit and separately pins two manually checked facts before booking", async () => {
  send
    .mockResolvedValueOnce(value)
    .mockResolvedValueOnce(empty)
    .mockResolvedValueOnce({ id: call.id })
    .mockResolvedValueOnce(withCall)
    .mockResolvedValueOnce(verified)
    .mockResolvedValueOnce({
      ...verified,
      revision: 2,
      questions: [
        impact,
        { topic: "metric", fact: { meeting_id: call.id, quote: metric } },
      ],
    });
  render(<PeoplePanel {...props} />);
  fireEvent.click(await screen.findByText("First visit and discovery"));
  const facts = await screen.findByLabelText("Confirmed customer facts");
  fireEvent.change(facts, { target: { value: call.facts } });
  fireEvent.change(screen.getByLabelText("Open questions"), {
    target: { value: "Unconfirmed budget" },
  });
  fireEvent.change(screen.getByLabelText("Follow-up action"), {
    target: { value: "Schedule a technical review" },
  });
  const post = screen.getByRole("button", { name: "Save visit and assign" });
  expect(post).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/I separated confirmed/));
  fireEvent.click(post);
  await screen.findByText(/Visit and follow-up saved/);
  expect(send.mock.calls[2][0]).toBe(
    "/api/commercial/opportunities/aa/meetings",
  );
  const body = (n: number) => JSON.parse(String(send.mock.calls[n][2]?.body));
  expect(body(2)).toMatchObject({
    role: "sales",
    customer_facts: call.facts,
    owner_id: "mgr",
    next_action: "Schedule a technical review",
  });
  function submit(v: string) {
    fireEvent.change(screen.getByLabelText("Exact excerpt"), {
      target: { value: v },
    });
    fireEvent.click(screen.getByLabelText(/I checked the excerpt/));
    fireEvent.click(screen.getByRole("button", { name: "Confirm excerpt" }));
  }
  submit("Unconfirmed budget");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "consecutive characters",
  );
  expect(send).toHaveBeenCalledTimes(4);
  submit(pain);
  await waitFor(() =>
    expect(screen.getByLabelText("Discovery topic")).toHaveValue("metric"),
  );
  expect(body(4)).toMatchObject({
    action: "fact",
    signal_revision: "signal",
    expected_revision: 0,
    meeting_id: "call",
    quote: pain,
    topic: "pain",
  });
  submit(metric);
  await screen.findByText(/Discovery complete/);
  expect(body(5)).toMatchObject({
    expected_revision: 1,
    topic: "metric",
    quote: metric,
  });
});
it("reuses an existing meeting for a constraint and purges it on revoked access", async () => {
  send
    .mockResolvedValueOnce(value)
    .mockResolvedValueOnce(verified)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<PeoplePanel {...props} lang="zh" />);
  fireEvent.click(await screen.findByText("首访与需求核实"));
  fireEvent.change(await screen.findByLabelText("核实事项"), {
    target: { value: "constraint" },
  });
  fireEvent.change(screen.getByLabelText("原文摘录"), {
    target: { value: metric },
  });
  fireEvent.click(screen.getByLabelText(/我已核对原文/));
  fireEvent.click(screen.getByRole("button", { name: "确认摘录" }));
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalledWith("source"));
  expect(send.mock.calls[2][0]).toBe(
    "/api/commercial/opportunities/aa/sales-development/pursuit",
  );
  expect(JSON.parse(String(send.mock.calls[2][2]?.body))).toMatchObject({
    topic: "constraint",
    meeting_id: "call",
  });
  expect(screen.queryByDisplayValue(call.facts)).not.toBeInTheDocument();
});

it("filters visible team members locally and returns from a section with the filter intact", async () => {
  send.mockResolvedValueOnce(value);
  render(<PeoplePanel {...props} />);
  const filter = await screen.findByLabelText("Filter members");
  fireEvent.change(filter, { target: { value: "Ｎorth engineer" } });
  expect(screen.getByText("Engineer")).toBeVisible();
  expect(screen.queryByText("Owner")).toBeNull();
  const edit = screen.getByRole("button", { name: "Edit roles" });
  fireEvent.click(edit);
  const summary = screen.getByText("Edit project roles and coverage");
  expect(summary).toHaveFocus();
  expect(summary.closest("details")?.open).toBe(true);
  fireEvent.keyDown(summary, { key: "Escape" });
  expect(summary.closest("details")?.open).toBe(false);
  expect(edit).toHaveFocus();
  expect(filter).toHaveValue("Ｎorth engineer");
  fireEvent.change(filter, { target: { value: "No such role" } });
  fireEvent.click(screen.getByText("Clear filter"));
  expect(filter).toHaveFocus();
  expect(filter).toHaveValue("");
  expect(send).toHaveBeenCalledTimes(1);
});
