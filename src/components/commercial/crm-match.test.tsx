import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, vi, expect } from "vitest";
import { CrmMatch } from "./crm-match";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("opens only on request, discards a timed-out owner and keeps local followup", async () => {
  const local = { id: "1", owner: "admin", name: "合成", created_at: "2026-05-01", revision: 1 };
  const net = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        status: "ready",
        local: { account: local, opportunity: local, lots: ["A"] },
        items: [
          {
            external_id: "1",
            name: "项目甲",
            owner: "责任甲",
            external_revision: 1,
            object_type: "opportunity",
            state: "candidate",
            difference: "similar",
            lot_id: "A",
            updated_at: "2026-05-01",
            needs_ops: true,
            can_confirm: true,
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ status: "timeout", last_checked: "2026-05-01", items: [] }),
    );
  vi.stubGlobal("fetch", net);
  render(
    <CrmMatch
      path="/api/commercial/opportunities/1"
      token="sample"
      assignees={[]}
      operator={false}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(net).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("核对 CRM"));
  await screen.findByText(/责任甲/);
  expect(screen.queryByText("确认本地关联")).toBeNull();
  fireEvent.click(screen.getByText("核对 CRM"));
  await screen.findByText(/查询超时/);
  expect(screen.queryByText(/责任甲/)).toBeNull();
  fireEvent.click(screen.getByText("继续本地跟进"));
  expect(net).toHaveBeenCalledTimes(2);
});
