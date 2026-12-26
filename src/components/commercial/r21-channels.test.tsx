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
import { ChannelsPanel } from "./r21-channels";
import { timeAt, money } from "./r21-channels-data";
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
const board = {
  market: "SG",
  revision: 1,
  markets: {
    SG: { currency: "SGD", zone: "Asia/Singapore" },
    GB: { currency: "GBP", zone: "Europe/London" },
  },
  roles: ["sales"],
  signal_revision: "rev",
  referrals: [],
  events: [],
  uk: null,
  checked_at: null,
};
afterEach(() => {
  cleanup();
  send.mockReset();
  vi.clearAllMocks();
});
it("records only a reference, selected disclosure and offset, without external action", async () => {
  send.mockResolvedValue(board);
  render(<ChannelsPanel {...props} />);
  fireEvent.change(await screen.findByLabelText("Partner code"), {
    target: { value: "PT-12" },
  });
  fireEvent.change(screen.getByLabelText("Invitation reference"), {
    target: { value: "REF-12" },
  });
  fireEvent.change(screen.getByLabelText("Expires locally"), {
    target: { value: "2030-08-01T10:30" },
  });
  fireEvent.click(screen.getByText("Record invitation"));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(send.mock.calls[1][2]?.body))).toEqual({
    action: "invite",
    expected_revision: 1,
    signal_revision: "rev",
    idempotency_key: expect.any(String),
    network: "direct",
    partner: "PT-12",
    reference: "REF-12",
    expires: "2030-08-01T10:30+08:00",
    lot: null,
    permission: "internal",
  });
});
it("requires a separate link confirmation after reading the public process", async () => {
  const ocid = "ocds-h6vhtk-060303";
  const market = { ...board, market: "GB" };
  send
    .mockResolvedValueOnce(market)
    .mockResolvedValueOnce({
      ocid,
      fingerprint: "sig",
      notices: [
        {
          notice: "001234-2026",
          title: "Example",
          stage: "withdrawn",
          published: "2026-08-01T01:30:00+01:00",
          lots: [],
          budget: null,
        },
      ],
      current: [],
    })
    .mockResolvedValueOnce(market);
  render(<ChannelsPanel {...props} lang="zh" />);
  fireEvent.change(await screen.findByLabelText("公开采购过程编号（OCID）"), {
    target: { value: ocid },
  });
  fireEvent.click(screen.getByText("预览公开公告"));
  const link = await screen.findByText("确认关联");
  expect(send.mock.calls[1][0]).toBe(
    "/api/commercial/opportunities/aa/channels/uk/" + ocid,
  );
  expect(send.mock.calls[1][2]?.method).toBeUndefined();
  fireEvent.click(link);
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3));
  expect(JSON.parse(String(send.mock.calls[2][2]?.body))).toMatchObject({
    action: "link",
    ocid,
    fingerprint: "sig",
  });
});
it("does not let an author self-approve, confirms withdrawal, clears on source loss", async () => {
  send
    .mockResolvedValueOnce({
      ...board,
      roles: ["sales", "legal"],
      referrals: [
        {
          id: "x",
          creator: "mgr",
          state: "taken",
          partner: "P1",
          reference: "R1",
          expires: "2030-10-23T12:00Z",
          lot: null,
          permission: "internal",
          network: "direct",
        },
      ],
    })
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<ChannelsPanel {...props} />);
  expect(await screen.findByText(/independent legal reviewer/)).toBeTruthy();
  expect(screen.queryByText("Check contract holder")).toBeNull();
  fireEvent.click(screen.getByText("Withdraw"));
  expect(send).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Confirm withdrawal"));
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText(/P1/)).toBeNull();
});
it("keeps currency and disambiguates both London 01:30 values", () => {
  expect(
    money({ amount: "100", amount_gross: null, currency: "EUR" }, "en"),
  ).toContain("EUR 100 · VAT basis unconfirmed");
  expect(timeAt("2026-10-25T01:30", "Europe/London", "zh")).toBe("待核");
  expect(timeAt("2026-10-25T01:30+01:00", "Europe/London", "en")).not.toBe(
    timeAt("2026-10-25T01:30+00:00", "Europe/London", "en"),
  );
});

it("keeps the original ID and returns focus when dismissing a preview", async () => {
  const ocid = "ocds-h6vhtk-060303";
  send.mockResolvedValueOnce({ ...board, market: "GB" }).mockResolvedValueOnce({
    ocid,
    fingerprint: "sig",
    notices: [],
    current: [],
  });
  render(<ChannelsPanel {...props} />);
  const input = await screen.findByLabelText("Public procurement ID (OCID)");
  fireEvent.change(input, { target: { value: ocid } });
  const open = screen.getByText("Preview public notices");
  fireEvent.click(open);
  const panel = await screen.findByLabelText("Public notice preview");
  expect(panel).toHaveFocus();
  expect(screen.getByText("Confirm and link")).toBeDisabled();
  fireEvent.keyDown(panel, { key: "Escape" });
  expect(open).toHaveFocus();
  expect(input).toHaveValue(ocid);
  expect(send).toHaveBeenCalledTimes(2);
});
