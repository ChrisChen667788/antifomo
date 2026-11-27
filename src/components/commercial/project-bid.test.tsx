import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Opportunity } from "@/lib/api/commercial-business";
import { intelligenceApi, type IntelligenceSignal } from "@/lib/api/intelligence";
import { libraryApi } from "@/lib/api/commercial-library";
import { ProjectBid } from "./project-bid";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("keeps a Beijing deadline and updates the open calendar after saving its correction", async () => {
  const quote = "澄清截止2030年11月30日 12:00（北京时间）";
  const bid = {
    id: "b",
    revision: 1,
    data: {
      package_key: "A",
      title: "采购包",
      rows: [],
      approvals: {},
      corrections: [],
      deadlines: {},
      terminated: false,
    },
  };
  vi.spyOn(intelligenceApi, "signals").mockResolvedValue([
    {
      id: "sig",
      title: "更正公告",
      kind: "procurement",
      revision_id: "s1",
      spans: [{ id: "span", text: quote }],
    } as unknown as IntelligenceSignal,
  ]);
  vi.spyOn(libraryApi, "list").mockResolvedValue({ items: [], total: 0 });
  const requests: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, opt: RequestInit) => {
      if (url.endsWith("/bids/calendar"))
        return Response.json({ packages: [{ ...bid.data, reminders: [] }] });
      if (url.endsWith("/corrections")) {
        requests.push(JSON.parse(String(opt.body)));
        return Response.json({
          ...bid,
          revision: 2,
          data: {
            ...bid.data,
            deadlines: { question: { raw_text: quote, at: "2030-11-30T04:00:00Z" } },
            reminders: [{ actor_id: "me", kind: "question" }],
          },
        });
      }
      return Response.json({ items: url.endsWith("/bids") ? [bid] : [] });
    }),
  );
  render(
    <ProjectBid
      token="t"
      userId="me"
      space={{ space_id: "space", role: "editor", name: "团队" }}
      opportunity={{ id: "opp", signal_id: "sig" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  await screen.findByText(/采购包 · A/);
  fireEvent.click(screen.getByText("查看标包日历和我的提醒"));
  await screen.findByText("关联到本人的更正提醒 0 条");
  fireEvent.click(screen.getByText("登记公告更正"));
  fireEvent.change(screen.getByLabelText("更正类型"), { target: { value: "question" } });
  fireEvent.change(screen.getByLabelText("更正公告原文"), { target: { value: "span" } });
  fireEvent.change(screen.getByLabelText("更正原文"), { target: { value: quote } });
  fireEvent.change(screen.getByLabelText("更正后的时间（北京时间）"), {
    target: { value: "2030-11-30T12:00" },
  });
  fireEvent.click(screen.getByText("核对并登记更正"));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].at).toBe("2030-11-30T12:00+08:00");
  const updated = await screen.findByText("关联到本人的更正提醒 1 条");
  const calendar = within(updated.closest("section")!);
  expect(calendar.getByText("2030-11-30 12:00:00（北京时间）")).toBeInTheDocument();
  fireEvent.click(calendar.getByText("查看期限原文"));
  expect(calendar.getByText(quote)).toBeVisible();
});
