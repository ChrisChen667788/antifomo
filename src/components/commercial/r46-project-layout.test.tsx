import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { businessApi, type Opportunity } from "@/lib/api/commercial-business";
import { TeamDesk } from "./r21-desk";

// Use the real TeamDesk, sidebar, divider, navigation and search. Keep the
// synthetic workflow uncontrolled to detect remounts that would lose a draft.
vi.mock("./r21-work", () => ({
  OpportunityWork: () => <textarea aria-label="Private notes" />,
}));

const space = { space_id: "space", name: "Lab", role: "owner" } as const;
const props = {
  me: { user_id: "seller", persona: "sales", spaces: [space] },
  space,
  token: "isolated",
  initialProject: "sample",
  busy: false,
  blocked: false,
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onLanguage: vi.fn(),
  onRefresh: vi.fn(),
  onSwitch: vi.fn(),
  onLogout: vi.fn(),
  onExit: vi.fn(),
};

beforeEach(() => {
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(1440);
  vi.spyOn(businessApi, "opportunities").mockResolvedValue([
    { id: "sample", title: "Example", stage: "lead", space_id: "space" } as Opportunity,
  ]);
  localStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

it("keeps the draft, filter, divider preference and focus through a layout round trip", async () => {
  localStorage.setItem("af.project-rail.width.v1", "327");
  render(<TeamDesk {...props} lang="zh" />);
  const select = await screen.findByRole("combobox", { name: "项目布局" });
  const main = screen.getByRole("main");
  const search = screen.getByRole("searchbox");
  const note = screen.getByLabelText("Private notes");
  expect(select).toHaveAccessibleDescription(/恢复原侧栏/);
  fireEvent.change(search, { target: { value: "Ex" } });
  fireEvent.change(note, { target: { value: "draft" } });
  for (const value of ["reading", "wide"]) {
    fireEvent.change(select, { target: { value } });
    expect(main).toHaveAttribute("data-project-layout", value);
    expect(screen.queryByRole("separator")).toBeNull();
    expect(screen.getByLabelText("Private notes")).toBe(note);
  }
  fireEvent.click(screen.getByRole("button", { name: "恢复标准布局" }));
  expect(select).toHaveFocus();
  expect(main).toHaveAttribute("data-project-layout", "standard");
  expect(screen.getByRole("separator")).toHaveAttribute("aria-valuenow", "327");
  expect(screen.getByRole("searchbox")).toHaveValue("Ex");
  expect(screen.getByLabelText("Private notes")).toHaveValue("draft");
  expect(businessApi.opportunities).toHaveBeenCalledOnce();
  expect(localStorage.length).toBe(1);
});

it("restores a manually collapsed sidebar and allows explicit reopening", async () => {
  render(<TeamDesk {...props} lang="en" />);
  const select = await screen.findByRole("combobox", { name: "Project layout" });
  fireEvent.click(screen.getByRole("button", { name: "Hide sidebar" }));
  fireEvent.change(select, { target: { value: "reading" } });
  fireEvent.click(screen.getByRole("button", { name: "Restore standard layout" }));
  expect(screen.queryByRole("separator")).toBeNull();
  fireEvent.change(select, { target: { value: "wide" } });
  fireEvent.click(screen.getByRole("button", { name: "Show sidebar" }));
  expect(select).toHaveValue("standard");
  expect(screen.getByRole("separator")).toBeInTheDocument();
  expect(localStorage.length).toBe(0);
});

it("restores the project list on leaving a focused project", async () => {
  render(<TeamDesk {...props} lang="en" />);
  const select = await screen.findByRole("combobox", { name: "Project layout" });
  fireEvent.change(select, { target: { value: "reading" } });
  fireEvent.click(screen.getByRole("button", { name: "Anti-FOMO · Projects" }));
  expect(screen.getByRole("separator")).toBeInTheDocument();
  expect(screen.getByRole("main")).toHaveAttribute("data-project-layout", "standard");
  expect(screen.queryByRole("combobox", { name: "Project layout" })).toBeNull();
});
