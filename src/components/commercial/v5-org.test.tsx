import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { OrganizationLedger } from "./v5-org";
import { buildCommand } from "./v5-org-data";

vi.mock("@/lib/api/commercial", async (real) => ({
  ...(await real<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  request.mockReset();
});
const props = {
  token: "isolated",
  lang: "en",
  userId: "admin",
  space: { space_id: "space" },
  opportunity: { id: "deal", title: "Cloud" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as TeamPanelProps;
const view = {
  revision: 4,
  organizations: [{ id: "a", name: "Group A" }],
  organization: "a",
  role: "manager",
  authority_revision: 7,
  owner: true,
  directory: { p: "Alex" },
};
const click = async (name: string) =>
  fireEvent.click(await screen.findByRole("button", { name }));
const input = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
it("never auto-enrols users and submits a preview rather than changing membership", async () => {
  request.mockResolvedValueOnce(view).mockResolvedValueOnce({
    ...view,
    revision: 5,
    proposals: {
      batch: {
        kind: "directory",
        affected: [],
        changes: [
          { display: "Alex", role: "staff", unit: "East", enabled: true },
        ],
      },
    },
  });
  render(<OrganizationLedger {...props} />);
  expect(request).not.toHaveBeenCalled();
  await click("Open organisations");
  await click("Preview directory import");
  input("Directory source", "HR");
  input("Watermark", "1");
  input("Account", "p");
  input("External ID", "x");
  input("Display name", "Alex");
  input("Unit", "East");
  input("Role", "staff");
  await click("Save organisation record");
  expect(JSON.parse(String(request.mock.calls[1][2]?.body))).toMatchObject({
    organization: "a",
    expected_revision: 4,
    authority_revision: 7,
    change: {
      kind: "directory",
      complete: false,
      members: [{ external: "x", account: "p", enabled: true }],
    },
  });
  await screen.findByText(/Alex · East/);
});
it("keeps partner controls separate and clears an expired project on a stale response", async () => {
  const partner = {
    ...view,
    owner: false,
    role: "partner",
    invitations: { one: { lot: "Lot X", actions: ["claim"] } },
  };
  request
    .mockResolvedValueOnce(partner)
    .mockRejectedValueOnce(new CommercialApiError(403, { code: "org_access" }));
  render(<OrganizationLedger {...props} />);
  await click("Open organisations");
  await screen.findByText(/Lot X/);
  expect(screen.getByText(/External partner · Authority v/)).toBeTruthy();
  expect(screen.queryByText(/Partner ID · Authority v/)).toBeNull();
  expect(screen.queryByText("Access review")).toBeNull();
  expect(screen.queryByText("Local exchange")).toBeNull();
  await click("Reload organisations");
  await waitFor(() => expect(screen.queryByText(/Lot X/)).toBeNull());
});
it("preserves a zero amount and leaves absent CRM fields untouched", () => {
  const form = new FormData();
  for (const [key, value] of [
    ["mapping", "a"],
    ["reason", "quote"],
    ["currency", "SGD"],
    ["amount", "0"],
  ])
    form.set(key, value);
  expect(buildCommand("draft", form, "")).toEqual({
    kind: "draft",
    mapping: "a",
    reason: "quote",
    values: { currency: "SGD", amount: "0" },
  });
});
it("builds an allowlist for price disclosure, never copying private fields", () => {
  const form = new FormData();
  form.set("until", "2030-05-01T12:00");
  form.set("invite", "lot");
  form.set("floor", "1");
  form.append("columns", "currency");
  form.append("columns", "high");
  const packet = buildCommand("package", form, "");
  expect(packet.columns).toEqual(["currency", "high"]);
  expect(packet).not.toHaveProperty("floor");
});

it("distinguishes actions from fields and searches only authorised actions without losing drafts", async () => {
  request.mockResolvedValue(view);
  render(<OrganizationLedger {...props} />);
  await click("Open organisations");
  await click("Bind current deal");
  await waitFor(() =>
    expect(
      screen.getByRole("heading", { name: "Bind current deal" }),
    ).toHaveFocus(),
  );
  expect(screen.getByLabelText("Opportunity")).toBeTruthy();
  await click("Cancel edit");
  expect(
    screen.getByRole("button", { name: "Bind current deal" }),
  ).toHaveFocus();
  input("Search permitted actions", "分派补件");
  await click("Assign evidence");
  expect(screen.getByRole("button", { name: "Partnerships" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("form", { name: "Assign evidence" })).toBeVisible();
  await click("Cancel edit");
  await click("Directory & handoffs");
  await click("Preview directory import");
  input("Directory source", "HR");
  input("Search permitted actions", " access ");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    await click("Approve access");
    expect(screen.getByDisplayValue("HR")).toBeVisible();
    expect(confirm).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(screen.getByLabelText("Search permitted actions"), {
      key: "Escape",
    });
    await click("Preview directory import");
    expect(screen.getByDisplayValue("HR")).toBeVisible();
    expect(confirm).toHaveBeenCalledTimes(1);
  } finally {
    confirm.mockRestore();
  }
  expect(request).toHaveBeenCalledTimes(1);
});

it("never exposes an owner-only command via cross-section search", async () => {
  request.mockResolvedValue({ ...view, owner: false });
  render(<OrganizationLedger {...props} />);
  await click("Open organisations");
  await screen.findByLabelText("Search permitted actions");
  input("Search permitted actions", "Snapshot legacy index");
  expect(screen.queryByText("Snapshot legacy index")).toBeNull();
  expect(screen.getByText(/No available action matches/)).toBeVisible();
});
