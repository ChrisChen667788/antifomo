import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CommercialApiError } from "@/lib/api/commercial";
import { InboxRow, RadarApi } from "@/lib/api/commercial-radar";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { SignalInbox } from "./signal-inbox";
afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});
it.each(["empty-scope", "legacy-denial"])("keeps signal triage available for a body-only source (%s)", async (response) => {
  const row: InboxRow = {
    signal_id: "s1",
    source_id: "src",
    revision_id: "r",
    title: "招采更正",
    reason: "",
    status: "new",
    opportunity_id: null,
    owner_id: null,
    revision: 0,
    due_at: null,
  };
  const signal = {
    id: "s1",
    revision_id: "r",
    source_id: "src",
    url: "https://example.org/notice",
    spans: [{ text: "条款原文" }],
    attachments: [],
  } as unknown as IntelligenceSignal;
  const radar = {
    inbox: vi.fn().mockResolvedValue({ items: [row] }),
    triage: vi.fn().mockResolvedValue(row),
    attachments: response === "empty-scope"
      ? vi.fn().mockResolvedValue({ items: [], attachments_authorized: false })
      : vi.fn().mockRejectedValue(new CommercialApiError(403, { code: "source_attachments_not_authorized" })),
    duplicates: vi.fn().mockResolvedValue({ items: [] }),
    upload: vi.fn(),
    content: vi.fn(),
    decide: vi.fn(),
  } satisfies RadarApi;
  const forbidden = vi.fn();
  render(
    <SignalInbox
      api={{
        ...intelligenceApi,
        signal: vi.fn().mockResolvedValue(signal),
        assignees: vi
          .fn()
          .mockResolvedValue([{ user_id: "sales", name: "销售甲", role: "reviewer" }]),
      }}
      token="token"
      space={{ space_id: "a", name: "甲", role: "reviewer" }}
      listDeals={vi.fn().mockResolvedValue([])}
      onExpired={vi.fn()}
      onForbidden={forbidden}
      radar={radar}
    />,
  );
  await screen.findByText("条款原文");
  await screen.findByText(/当前来源仅授权正文/);
  expect(forbidden).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("跟进负责人"), { target: { value: "sales" } });
  fireEvent.change(screen.getByLabelText("处理理由"), { target: { value: "请核对条款期限" } });
  fireEvent.click(screen.getByRole("button", { name: "保存处理决定" }));
  await waitFor(() =>
    expect(radar.triage).toHaveBeenCalledWith(
      "token",
      "s1",
      expect.objectContaining({
        expected_revision: 0,
        status: "assigned",
        owner_id: "sales",
        reason: "请核对条款期限",
      }),
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "待我处理" }));
  await waitFor(() => expect(radar.inbox).toHaveBeenCalledWith("token", "a", "mine"));
  expect(window.location.search).toContain("radar_view=mine");
});
