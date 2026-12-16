import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Opportunity } from "@/lib/api/commercial-business";
import type { DeliveryContext, Pack } from "./project-delivery-data";
import { ServicePacks } from "./project-service-pack";
import { ProjectDelivery } from "./project-delivery";
import * as deliveryData from "./project-delivery-data";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("downloads the chosen frozen document in each format without changing another package", async () => {
  const fetchFile = vi.fn(
    async () =>
      new Response("frozen export", {
        headers: { "X-Content-Digest": "proof-digest" },
      }),
  );
  vi.stubGlobal("fetch", fetchFile);
  const downloadNames: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    downloadNames.push(this.download);
  });
  const fakeURL = class extends URL {
    static createObjectURL() {
      return "blob:disposable";
    }
    static revokeObjectURL() {}
  };
  vi.stubGlobal("URL", fakeURL);
  const packs: Pack[] = ["first", "second"].map((id) => ({
    id,
    revision: 2,
    created_at: "2026-01-01T00:00:00Z",
    data: {
      purpose: "internal",
      delivery_id: id,
      delivery_revision: 7,
      open_issues: [],
      rollback: "回退",
    },
  }));
  const context: DeliveryContext = { pocs: [], projects: [], signals: [], sources: [], packs };
  render(
    <ServicePacks
      onSourceRevoked={vi.fn()}
      context={context}
      onSave={vi.fn()}
      userId="reviewer"
      token="fixture"
      space={{ space_id: "space", name: "空间", role: "viewer" }}
      opportunity={{ id: "deal", signal_id: "source" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const [first, second] = screen.getAllByRole("article").map((el) => within(el));
  const choose = first.getByLabelText("导出文档");
  for (const [kind, title] of [
    ["full", "完整移交包"],
    ["solution", "方案说明"],
    ["poc", "POC 验证报告"],
    ["acceptance", "验收报告"],
    ["operations", "运维移交手册"],
  ]) {
    expect(first.getByRole("option", { name: title })).toBeInTheDocument();
    fireEvent.change(choose, { target: { value: kind } });
    for (const [format, button, extension] of [
      ["markdown", "Markdown", "md"],
      ["docx", "Word", "docx"],
      ["pdf", "PDF", "pdf"],
    ]) {
      const previous = downloadNames.length;
      fireEvent.click(first.getByRole("button", { name: (format === "pdf" ? "生成 " : "导出 ") + button }));
      await waitFor(() => expect(downloadNames).toHaveLength(previous + 1));
      expect(fetchFile).toHaveBeenLastCalledWith(
        expect.stringContaining(
          "/deal/service-packs/first/export?revision=2&format=" + format + "&document=" + kind,
        ),
        expect.any(Object),
      );
      const prefix = kind === "full" ? "服务移交" : title;
      expect(downloadNames.at(-1)).toBe(prefix + "-first-r2." + extension);
    }
  }
  fireEvent.change(first.getByLabelText("导出移交包版本"), { target: { value: "1" } });
  fireEvent.click(first.getByRole("button", { name: "导出 Word" }));
  await waitFor(() => expect(downloadNames.at(-1)).toBe("运维移交手册-first-r1.docx"));
  expect(fetchFile).toHaveBeenLastCalledWith(
    expect.stringContaining("/first/export?revision=1&format=docx&document=operations"),
    expect.any(Object),
  );
  expect(second.getByLabelText("导出移交包版本")).toHaveValue("0");
  expect(second.getByLabelText("导出文档")).toHaveValue("full");
  expect(screen.getByText(/proof-digest/)).toBeInTheDocument();
  fetchFile.mockImplementationOnce(async () => Response.json(
    { detail: { code: "commercial_pdf_unavailable", reason: "preview_busy" } }, { status: 503 },
  ));
  fireEvent.click(first.getByRole("button", { name: "生成 PDF" }));
  expect(await first.findByText(/PDF 生成繁忙/)).toBeVisible();
  expect(second.queryByText(/PDF 生成繁忙/)).toBeNull();
  fireEvent.click(first.getByRole("button", { name: "导出 Word" }));
  await waitFor(() => expect(fetchFile).toHaveBeenLastCalledWith(
    expect.stringContaining("/first/export?revision=1&format=docx&document=operations"),
    expect.any(Object),
  ));
  fireEvent.click(first.getByRole("button", { name: "生成 PDF" }));
  await waitFor(() => expect(first.queryByText(/PDF 生成繁忙/)).toBeNull());
  expect(downloadNames.at(-1)).toBe("运维移交手册-first-r1.pdf");
});

it("forgets the revoked package across tab changes and preserves workspace-level denial", async () => {
  const packs = ["局部撤权包", "其他正常包"].map((title, i) => ({
    id: String(i),
    revision: 3,
    created_at: "2026-01-01",
    data: {
      purpose: "service",
      delivery_id: "delivery",
      delivery_revision: 4,
      rollback: "",
      open_issues: [{ title, owner_id: "reviewer" }],
    },
  }));
  vi.spyOn(deliveryData, "deliveryContext").mockResolvedValue({
    projects: [],
    pocs: [],
    signals: [],
    sources: [],
    packs,
  });
  const rejected = vi.fn(async (url: string) =>
    Response.json(
      {
        detail: url.includes("/service-packs/0/")
          ? { code: "commercial_service_pack_source_revoked" }
          : "Space access denied",
      },
      { status: 403 },
    ),
  );
  vi.stubGlobal("fetch", rejected);
  const forbidden = vi.fn();
  render(
    <ProjectDelivery
      token="fixture"
      userId="viewer"
      space={{ space_id: "space", name: "测试空间", role: "viewer" }}
      opportunity={{ id: "deal", signal_id: "source" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={forbidden}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "服务移交" }));
  const article = (label: string) =>
    within(screen.getByText(label, { exact: false }).closest("article")!);
  await screen.findByText(/局部撤权包/);
  fireEvent.change(article("局部撤权包").getByLabelText("导出移交包版本"), {
    target: { value: "1" },
  });
  fireEvent.click(article("局部撤权包").getByRole("button", { name: "导出 Word" }));
  await waitFor(() => expect(screen.queryByText(/局部撤权包/)).toBeNull());
  expect(screen.getByRole("alert")).toBeInTheDocument();
  expect(forbidden).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "架构与 POC" }));
  fireEvent.click(screen.getByRole("button", { name: "服务移交" }));
  expect(screen.queryByText(/局部撤权包/)).toBeNull();
  expect(screen.getAllByRole("article")).toHaveLength(1);
  fireEvent.click(article("其他正常包").getByRole("button", { name: "导出 Markdown" }));
  await waitFor(() => expect(forbidden).toHaveBeenCalledOnce());
});
