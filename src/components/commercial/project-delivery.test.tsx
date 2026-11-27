import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { PocWorkspace, ServicePacks } from "./project-service-pack";
import { DeliveryContext, Delivery } from "./project-delivery-data";
import { Opportunity } from "@/lib/api/commercial-business";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("builds a customer package only from the frozen customer baseline and drops internal handoff notes", async () => {
  const writes: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_u: string, opt: RequestInit) => {
      const data = JSON.parse(String(opt.body));
      writes.push(data);
      return new Response(JSON.stringify({ id: "pack", revision: 1, data }));
    }),
  );
  const context: DeliveryContext = {
    pocs: [],
    packs: [],
    sources: [],
    signals: [],
    projects: [
      {
        id: "delivery",
        revision: 5,
        data: {
          title: "客户交接",
          freezes: {
            internal: { revision: 3 },
            customer: { revision: 5 },
            service: { revision: 7 },
          },
        },
      } as unknown as Delivery,
    ],
  };
  render(
    <ServicePacks
      onSourceRevoked={vi.fn()}
      context={context}
      onSave={vi.fn()}
      userId="u"
      token="t"
      space={{ space_id: "sp", role: "editor", name: "团队" }}
      opportunity={{ id: "o", signal_id: "sig" } as Opportunity}
      assignees={[{ user_id: "u", name: "甲", role: "editor" }]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("从冻结版本组装交付物"));
  fireEvent.change(screen.getByLabelText("移交用途"), { target: { value: "service" } });
  expect(screen.getByRole("option", { name: /第 7 版/ })).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: /第 3 版/ })).toBeNull();
  fireEvent.change(screen.getByLabelText("已冻结交付基线"), {
    target: { value: "delivery:service" },
  });
  fireEvent.change(screen.getByLabelText("运维回退办法"), { target: { value: "服务回退" } });
  fireEvent.click(screen.getByRole("button", { name: "生成移交包" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toMatchObject({
    purpose: "service",
    delivery_revision: 7,
    rollback: "服务回退",
  });
  fireEvent.change(screen.getByLabelText("移交用途"), { target: { value: "internal" } });
  fireEvent.change(screen.getByLabelText("运维回退办法"), { target: { value: "仅内部回退" } });
  fireEvent.click(screen.getByRole("button", { name: "增加未决事项" }));
  fireEvent.change(screen.getByLabelText("事项内容"), { target: { value: "内部待补" } });
  fireEvent.change(screen.getByLabelText("移交用途"), { target: { value: "customer" } });
  expect(screen.queryByLabelText("运维回退办法")).toBeNull();
  expect(screen.queryByLabelText("附加资料来源")).toBeNull();
  expect(screen.getByRole("option", { name: /第 5 版/ })).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: /第 3 版/ })).toBeNull();
  fireEvent.change(screen.getByLabelText("已冻结交付基线"), {
    target: { value: "delivery:customer" },
  });
  fireEvent.click(screen.getByRole("button", { name: "生成移交包" }));
  await waitFor(() => expect(writes).toHaveLength(2));
  expect(writes[1]).toMatchObject({
    delivery_id: "delivery",
    delivery_revision: 5,
    purpose: "customer",
    open_issues: [],
    attachments: [],
  });
  expect(writes[1]).not.toHaveProperty("rollback");
});

it("records a measured result against the selected POC and stored metric revision", async () => {
  const onSave = vi.fn();
  const send = vi.fn(async () => Response.json({ id: "poc", revision: 3, data: {} }));
  vi.stubGlobal("fetch", send);
  const context: DeliveryContext = {
    projects: [],
    packs: [],
    sources: [],
    signals: [
      {
        id: "signal",
        title: "预发回执",
        revision_id: "revision",
        spans: [{ id: "span", text: "响应时长 10 ms" }],
      } as unknown as DeliveryContext["signals"][number],
    ],
    pocs: [
      {
        id: "poc",
        revision: 2,
        data: {
          title: "验证 A",
          author_id: "me",
          owner_id: "me",
          status: "approved",
          routes: [],
          measurements: [{ metric: "响应时长", unit: "ms", threshold: 15 }],
        },
      } as unknown as DeliveryContext["pocs"][number],
    ],
  };
  render(
    <PocWorkspace
      context={context}
      onSave={onSave}
      userId="me"
      token="t"
      space={{ space_id: "sp", name: "团队", role: "editor" }}
      opportunity={{ id: "deal" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("补录实测结果"));
  fireEvent.change(screen.getByLabelText("实测指标"), { target: { value: "0" } });
  fireEvent.change(screen.getByLabelText("本次实测值"), { target: { value: "10" } });
  fireEvent.change(screen.getByLabelText("含数值和单位的测试原文"), {
    target: { value: "signal:span" },
  });
  fireEvent.click(screen.getByText("保存实测并提交复核"));
  await waitFor(() => expect(onSave).toHaveBeenCalled());
  const [url, options] = vi.mocked(fetch).mock.calls[0];
  expect(String(url)).toContain("/pocs/poc/measurements");
  expect(JSON.parse(String(options?.body))).toMatchObject({
    expected_revision: 2,
    metric_index: 0,
    observed: 10,
    evidence: { span_id: "span" },
  });
});
