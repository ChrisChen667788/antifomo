import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import type { ProjectProps } from "./project-tools";
import { WaveDelivery } from "./wave-delivery";
import type { Review } from "./wave-delivery-data";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: ProjectProps = {
  space: { space_id: "s", name: "Demo", role: "owner" },
  opportunity: {
    id: "one",
    space_id: "s",
    revision: 1,
  } as ProjectProps["opportunity"],
  assignees: ["Helen", "Lee", "Chau"].map((name, i) => ({
    name,
    user_id: "user" + i,
    role: "editor",
  })),
  userId: "user0",
  token: "token",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const reply: Review = {
  snapshot: "s1",
  items: [
    {
      id: "a",
      title: "Delivery checklist",
      criteria: "Verifiable",
      revision: 1,
      owner: "user1",
      lead: "user2",
      status: "accepted",
      basis: "revision",
      prerequisites: "Source ready",
      next: "measure",
      retest: true,
      test: null,
    },
  ],
  kickoff: { blocked_by: ["acceptor"], network: null },
  exceptions: [],
  cases: [
    {
      id: "c",
      title: "Follow up",
      revision: 1,
      state: "open",
      owner: "user1",
      reasons: ["unclosed"],
      seconds: {},
      owners: {},
      share_date: null,
      route: null,
    },
    {
      id: "d",
      title: "Completed ticket",
      revision: 1,
      state: "closed",
      owner: "user2",
      reasons: [],
      seconds: {},
      owners: {},
      share_date: "2031-04-10",
      route: null,
    },
  ],
  renewal_blockers: 1,
  customer: null,
  can_export: true,
};
afterEach(() => {
  cleanup();
  req.mockReset();
  vi.clearAllMocks();
});
it("binds prerequisites to the read scope and keeps review drafts across panes", async () => {
  req
    .mockResolvedValueOnce(reply)
    .mockResolvedValueOnce({
      ...reply,
      kickoff: { network: null, blocked_by: [] },
    });
  render(<WaveDelivery {...props} language="en" />);
  const select = await screen.findByLabelText("Proposed acceptor");
  fireEvent.change(select, { target: { value: "user0" } });
  fireEvent.click(screen.getByLabelText(/Source ready/));
  fireEvent.click(screen.getByRole("button", { name: "Service & renewal" }));
  fireEvent.click(screen.getByRole("button", { name: "Kickoff & tests" }));
  fireEvent.click(screen.getByText("Review kickoff"));
  expect(await screen.findByText("Ready for human review")).toBeTruthy();
  expect(req.mock.calls[0][0]).toBe(
    "/api/commercial/opportunities/one/review-lab/delivery",
  );
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toEqual({
    acceptor: "user0",
    checked: ["a"],
    snapshot: "s1",
  });
});
it("uses the selected complaint and does not reset the route when switching tabs", async () => {
  req
    .mockResolvedValueOnce(reply)
    .mockResolvedValueOnce({
      ...reply,
      cases: [{ ...reply.cases[0], route: { owner: "user2", role: "lead" } }],
    });
  render(<WaveDelivery {...props} language="en" />);
  fireEvent.click(await screen.findByText("Service & renewal"));
  for (const [label, value] of [
    ["Complaint case", "c"],
    ["Backup", "user0"],
    ["Lead", "user2"],
    ["Team lead availability", "online"],
  ])
    fireEvent.change(
      screen.getByLabelText(label === "Lead" ? "Team lead" : label),
      { target: { value } },
    );
  fireEvent.click(screen.getByText("Find available cover"));
  expect(await screen.findByText("Team lead · Chau")).toBeTruthy();
  expect(JSON.parse(String(req.mock.calls[1][2]?.body)).complaints[0]).toEqual({
    case: "c",
    backup: "user0",
    lead: "user2",
    primary_state: "unknown",
    backup_state: "unknown",
    lead_state: "online",
  });
});
it("clears confirmation on changes and discards stale scopes without echoing private data", async () => {
  const report = {
    ...reply,
    customer: { counts: [["2031-04-10", 1]], confirmation: "check", csv: null },
  };
  req
    .mockResolvedValueOnce(reply)
    .mockResolvedValueOnce(report)
    .mockResolvedValueOnce(report)
    .mockRejectedValueOnce(new CommercialApiError(409, { code: "secret" }));
  render(<WaveDelivery {...props} />);
  fireEvent.click(await screen.findByText("客户版"));
  const box = screen.getByLabelText(/Completed ticket/);
  fireEvent.click(box);
  fireEvent.click(screen.getByText(/预览客户版/));
  await screen.findByText(/确认范围并下载/);
  fireEvent.click(box);
  expect(screen.queryByText(/确认范围并下载/)).toBeNull();
  fireEvent.click(box);
  fireEvent.click(screen.getByText(/预览客户版/));
  fireEvent.click(await screen.findByText(/确认范围并下载/));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(document.body.textContent).not.toContain("secret");
  expect(screen.queryByText(/Completed ticket/)).toBeNull();
  expect(JSON.parse(String(req.mock.calls[3][2]?.body))).toEqual({
    share: ["d"],
    confirm: "check",
    snapshot: "s1",
  });
});
it("avoids loading viewer data and cancels pending requests on scope change", async () => {
  req
    .mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValueOnce(reply);
  const { rerender } = render(
    <WaveDelivery {...props} space={{ ...props.space, role: "viewer" }} />,
  );
  expect(req).not.toHaveBeenCalled();
  rerender(<WaveDelivery {...props} />);
  await waitFor(() => expect(req).toHaveBeenCalledTimes(1));
  rerender(
    <WaveDelivery
      {...props}
      opportunity={{ ...props.opportunity, id: "two" }}
    />,
  );
  await screen.findByText("启动与验收");
  expect(req.mock.calls[0][2]?.signal?.aborted).toBe(true);
});
