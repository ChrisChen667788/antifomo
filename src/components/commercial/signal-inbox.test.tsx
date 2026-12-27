import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CommercialApiError } from "@/lib/api/commercial";
import { InboxRow, RadarApi } from "@/lib/api/commercial-radar";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { SignalInbox } from "./signal-inbox";
afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});
it.each(["empty-scope", "legacy-denial"])(
  "keeps signal triage available for a body-only source (%s)",
  async (response) => {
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
      attachments:
        response === "empty-scope"
          ? vi
              .fn()
              .mockResolvedValue({ items: [], attachments_authorized: false })
          : vi.fn().mockRejectedValue(
              new CommercialApiError(403, {
                code: "source_attachments_not_authorized",
              }),
            ),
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
            .mockResolvedValue([
              { user_id: "sales", name: "销售甲", role: "reviewer" },
            ]),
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
    fireEvent.change(screen.getByLabelText("跟进负责人"), {
      target: { value: "sales" },
    });
    fireEvent.change(screen.getByLabelText("处理理由"), {
      target: { value: "请核对条款期限" },
    });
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
    await waitFor(() =>
      expect(radar.inbox).toHaveBeenCalledWith("token", "a", "mine"),
    );
    expect(window.location.search).toContain("radar_view=mine");
  },
);

it("opens the chosen record, preserves its unsaved decision on close and returns keyboard focus to its row", async () => {
  const first: InboxRow = {
    signal_id: "s1",
    source_id: "src",
    revision_id: "r1",
    title: "数字校园",
    status: "new",
    revision: 0,
    reason: null,
    due_at: null,
    owner_id: null,
    opportunity_id: null,
  };
  const second = {
    ...first,
    signal_id: "s2",
    revision_id: "r2",
    title: "工业知识服务",
    notice_closed: true,
  };
  const signal = (id: string) =>
    ({
      id,
      space_id: "space",
      revision_id: id === "s1" ? "r1" : "r3",
      source_id: "src",
      spans: [{ text: "仅在最新修订出现" }],
      url: "https://example.org/" + id,
      attachments: [],
    }) as unknown as IntelligenceSignal;
  const radar = {
    inbox: vi.fn().mockResolvedValue({ items: [first, second] }),
    triage: vi.fn(),
    attachments: vi
      .fn()
      .mockResolvedValue({ items: [], attachments_authorized: false }),
    duplicates: vi.fn().mockResolvedValue({ items: [] }),
    upload: vi.fn(),
    content: vi.fn(),
    decide: vi.fn(),
  } satisfies RadarApi;
  render(
    <SignalInbox
      api={{
        ...intelligenceApi,
        signal: vi.fn().mockImplementation(async (_, id) => signal(id)),
        assignees: vi.fn().mockResolvedValue([]),
      }}
      token="token"
      space={{ space_id: "space", name: "内部", role: "reviewer" }}
      listDeals={vi.fn().mockResolvedValue([])}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
      radar={radar}
    />,
  );
  const list = await screen.findByRole("table", { name: "机会记录" });
  const record = within(list).getByRole("button", { name: "工业知识服务" });
  fireEvent.click(record);
  const detail = screen.getByRole("region", { name: "机会记录详情" });
  await within(detail).findByText(
    "来源已有新修订，请核对这条记录绑定的原文版本。",
  );
  expect(within(detail).queryByText("仅在最新修订出现")).toBeNull();
  expect(
    within(detail).getByRole("button", { name: "核对原文版本" }),
  ).toBeDefined();
  const reason = within(detail).getByLabelText("处理理由");
  fireEvent.change(reason, { target: { value: "等待发布正式公告" } });
  fireEvent.click(within(detail).getByRole("button", { name: "返回列表" }));
  await waitFor(() => expect(document.activeElement).toBe(record));
  expect(screen.queryByRole("region", { name: "机会记录详情" })).toBeNull();
  fireEvent.click(record);
  const reopened = screen.getByRole("region", { name: "机会记录详情" });
  expect(
    (within(reopened).getByLabelText("处理理由") as HTMLTextAreaElement).value,
  ).toBe("等待发布正式公告");
  expect(radar.triage).not.toHaveBeenCalled();
});

it.each([
  { supported: true, expected: "投标人须提供同类项目材料。", paragraph: 3 },
  { supported: false, expected: "采购需求：建设知识图谱。", paragraph: 2 },
])(
  "pins the same revision's relevant paragraph (eligibility=$supported)",
  async ({ supported, expected, paragraph }) => {
    const row: InboxRow = {
      signal_id: "s1",
      source_id: "src",
      revision_id: "r1",
      title: "知识图谱采购公告",
      status: "new",
      revision: 0,
      reason: null,
      due_at: null,
      owner_id: null,
      opportunity_id: null,
    };
    const signal = {
      id: "s1",
      space_id: "a",
      revision_id: "r1",
      version: 1,
      title: row.title,
      source_id: "src",
      url: "https://example.org/notice",
      attachments: [],
      changed_fields: [],
      facts: {
        eligibility: {
          status: supported ? "supported" : "unknown",
          span_ids: ["stale", "s3"],
        },
      },
      spans: [
        { id: "stale", revision_id: "r0", text: "旧版要求。" },
        { id: "s1", revision_id: "r1", text: "采购人：甲。" },
        { id: "s2", revision_id: "r1", text: "采购需求：建设知识图谱。" },
        { id: "s3", revision_id: "r1", text: "投标人须提供同类项目材料。" },
      ],
    } as unknown as IntelligenceSignal;
    const radar = {
      inbox: vi.fn().mockResolvedValue({ items: [row] }),
      triage: vi.fn(),
      attachments: vi
        .fn()
        .mockResolvedValue({ items: [], attachments_authorized: false }),
      duplicates: vi.fn().mockResolvedValue({ items: [] }),
      upload: vi.fn(),
      content: vi.fn(),
      decide: vi.fn(),
    } satisfies RadarApi;
    render(
      <SignalInbox
        api={{
          ...intelligenceApi,
          signal: vi.fn().mockResolvedValue(signal),
          signalRevisions: vi.fn().mockResolvedValue([signal]),
        }}
        token="token"
        space={{ space_id: "a", name: "内部", role: "viewer" }}
        onExpired={vi.fn()}
        onForbidden={vi.fn()}
        radar={radar}
      />,
    );
    await screen.findByText(expected);
    expect(screen.queryByText("旧版要求。")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "核对原文版本" }));
    const reader = screen.getByRole("complementary", { name: "证据侧阅" });
    await within(reader).findByText(expected);
    expect(
      within(reader).getByText(new RegExp("第 " + paragraph + " 段")),
    ).toBeDefined();
  },
);
