import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { WavePartner } from "./wave-partner";
import type { ProjectProps } from "./project-tools";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props = {
  space: { role: "reviewer", space_id: "s" },
  opportunity: { space_id: "s", id: "opp", revision: 1 },
  token: "t",
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
} as unknown as ProjectProps;
const invite = {
  invite: "inv",
  lot: "Lot-A",
  issuer: "Host",
  enterprise: "Vendor",
  until: "2026-10-03T00:00:00Z",
  host: false,
  status: "pending",
  can_bind: false,
  template: "joint_bid",
  host_registration: "GB:123",
};
function snapshot(row: object, revision = 1) {
  return {
    revision,
    as_of: "2026-10-01T00:00:00Z",
    items: [{ ...invite, ...row }],
  };
}
function mock(...responses: unknown[]) {
  const f = vi.fn<(url: string, options: RequestInit) => Promise<Response>>(
    async () => Response.json(responses.shift()),
  );
  vi.stubGlobal("fetch", f);
  return f;
}
function input(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function button(name: string) {
  return screen.getByRole("button", { name }) as HTMLButtonElement;
}
it("only accepts a pending binding with an explicitly entered registration", async () => {
  const f = mock(
    snapshot({}),
    snapshot({ status: "active", actions: ["read"] }, 2),
  );
  render(<WavePartner {...props} />);
  await screen.findByText(/待本人确认/);
  expect(f.mock.calls[0][0]).toContain(
    "/api/commercial/opportunities/opp/review-lab/partner",
  );
  expect(button("本人确认加入此标包").disabled).toBe(true);
  input("确认本企业登记标识", "gb:456");
  fireEvent.click(button("本人确认加入此标包"));
  await screen.findByText(/协作中/);
  expect(JSON.parse(String(f.mock.calls[1][1].body))).toMatchObject({
    action: "accept",
    revision: 1,
    params: { registration: "GB:456", invite: "inv", confirmed: true },
  });
});
it("does not reveal content from a list or allow an unexamined attachment to be acknowledged", async () => {
  const row = {
    status: "active",
    actions: ["read"],
    file: { version: 2, link: "v2", acknowledged: false },
  };
  const f = mock(
    snapshot(row),
    { body: "Authorised text", checksum: "abc", version: 2 },
    snapshot({ ...row, file: { ...row.file, acknowledged: true } }, 2),
  );
  render(<WavePartner {...props} language="en" />);
  await screen.findByText("Verify and open");
  expect(button("Acknowledge version").disabled).toBe(true);
  fireEvent.click(button("Verify and open"));
  await screen.findByText("Authorised text");
  fireEvent.click(button("Acknowledge version"));
  await screen.findByText(/Acknowledged/);
  expect(screen.queryByText("Authorised text")).toBeNull();
  expect(JSON.parse(String(f.mock.calls[2][1].body))).toMatchObject({
    action: "ack",
    params: { version: 2, link: "v2", invite: "inv" },
  });
});
it("prevents same-registration approval and resets the operator check on role edits", async () => {
  mock(
    snapshot({
      host: true,
      can_bind: true,
      status: "unbound",
      native: ["read", "claim"],
    }),
  );
  render(<WavePartner {...props} />);
  await screen.findByText("绑定此邀请");
  input("主办方登记标识", "GB:123");
  input("伙伴登记标识", "GB:123");
  input("核验凭据编号", "ticket");
  fireEvent.click(screen.getByRole("checkbox"));
  expect(button("绑定此邀请").disabled).toBe(true);
  input("伙伴登记标识", "GB:456");
  fireEvent.click(screen.getByRole("checkbox"));
  expect(button("绑定此邀请").disabled).toBe(false);
  input("协作模板", "subcontract");
  expect(button("绑定此邀请").disabled).toBe(true);
});
it("wipes previous partner data if the invitation has been revoked when visibility returns", async () => {
  mock(snapshot({}), { items: [], revision: 0 });
  render(<WavePartner {...props} />);
  await screen.findByText(/待本人确认/);
  fireEvent(document, new Event("visibilitychange"));
  await screen.findByText(/当前没有可用邀请/);
  await waitFor(() => expect(screen.queryByText(/待本人确认/)).toBeNull());
});
it("skips requests if space and project do not match", () => {
  const f = mock();
  render(
    <WavePartner
      {...props}
      opportunity={{ ...props.opportunity, space_id: "wrong" }}
    />,
  );
  expect(f).not.toHaveBeenCalled();
});

it("distinguishes an identity pause from explicit revocation, without revealing text", async () => {
  mock(
    snapshot({
      host: true,
      status: "revoked",
      audit: { audience: "host", lot: "Lot-A", events: [] },
    }),
  );
  render(<WavePartner {...props} />);
  await screen.findByText(/暂停，待复核身份与授权/);
  expect(screen.getByText(/原绑定与签收可能重新生效/)).toBeTruthy();
  expect(screen.getByText("确认回收")).toBeTruthy();
});
it("only shows a permanent revocation after an explicit audit event", async () => {
  mock(
    snapshot({
      host: true,
      status: "revoked",
      audit: {
        audience: "host",
        lot: "Lot-A",
        events: [{ kind: "revoke", side: "host", at: "2026-10-01T01:00:00Z" }],
      },
    }),
  );
  render(<WavePartner {...props} />);
  await screen.findByText(/已回收/);
  expect(screen.queryByText("确认回收")).toBeNull();
});
