import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import {
  CommercialApiError,
  commercialRequest,
  commercialResponse,
} from "@/lib/api/commercial";
import { SlidesStudio } from "./slides-studio";
import { sketchBrief } from "./slides-brief";
import type { ReviewProps } from "./wave-lab";
import type { SlideDeck } from "./slides-types";
import { changedSlides, reviewSlides, samplePage } from "./slides-workflow";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
  commercialResponse: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const response = vi.mocked(commercialResponse);
const props: ReviewProps = {
  language: "zh",
  space: { space_id: "s", name: "Team", role: "owner" },
  opportunity: {
    id: "p",
    space_id: "s",
    revision: 4,
    title: "机密项目",
    next_action: "内部事项",
  } as ReviewProps["opportunity"],
  assignees: [],
  userId: "u",
  token: "test",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const deck: SlideDeck = {
  title: "门店",
  theme: "jade",
  warnings: [],
  slides: [samplePage(false), { ...samplePage(false), title: "试点" }],
};
const created = {
  deck,
  engine: "fallback",
  message: "模型未响应，使用本地规则",
  route: "试点",
};
const click = async (name: string) =>
  fireEvent.click(await screen.findByRole("button", { name }));
async function create() {
  req
    .mockResolvedValueOnce({ model: "tiny:1", revision: 4 })
    .mockResolvedValueOnce(created);
  render(<SlidesStudio {...props} />);
  await click("试用门店案例");
  await click("AI 生成初稿");
  await screen.findByText(/试点 · 模型未响应/);
}
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("keeps project fields opt-in, preserves source in-session, and reviews model edits before accepting", async () => {
  await create();
  const payload = String(req.mock.calls[1][2]?.body);
  expect(payload).not.toMatch(/机密项目|内部事项/);
  expect(JSON.parse(payload)).toMatchObject({
    mode: "create",
    revision: 4,
    use_ai: true,
  });
  fireEvent.click(screen.getByText("核对原始要求与材料"));
  expect(screen.getByText(/首轮建议只在两家门店试用/)).toBeTruthy();
  req.mockResolvedValueOnce({
    ...created,
    deck: {
      ...deck,
      slides: deck.slides.map((p) => ({ ...p, title: "改写建议" })),
    },
  });
  await click("预览优化稿");
  await click("仅采用本页");
  expect(screen.getByRole("textbox", { name: "本页标题" })).toHaveProperty(
    "value",
    "改写建议",
  );
  expect(screen.getByRole("button", { name: /试点/ })).toBeTruthy();
  await click("撤销");
  expect(screen.getByRole("textbox", { name: "本页标题" })).toHaveProperty(
    "value",
    deck.slides[0].title,
  );
});

it("does not carry internal note consent between export reviews", async () => {
  await create();
  await click("检查与导出");
  fireEvent.click(screen.getByLabelText(/包含演讲备注/));
  await click("检查与导出");
  await click("检查与导出");
  expect(screen.getByLabelText(/包含演讲备注/)).toHaveProperty(
    "checked",
    false,
  );
  response.mockRejectedValueOnce(new CommercialApiError(429, {}));
  await click("下载可编辑 PPTX");
  expect(JSON.parse(String(response.mock.calls[0][2]?.body))).toMatchObject({
    include_notes: false,
  });
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByDisplayValue("门店")).toBeTruthy();
});

it("on conflict rechecks access and limits recovery to a working copy", async () => {
  await create();
  req
    .mockRejectedValueOnce(new CommercialApiError(409, {}))
    .mockResolvedValueOnce({ model: null, revision: 5 });
  await click("预览优化稿");
  expect(await screen.findByText(/商机已更新/)).toBeTruthy();
  expect(screen.queryByText("检查与导出")).toBeNull();
  req.mockRejectedValueOnce(new CommercialApiError(403, {}));
  await click("另存工作稿");
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalled());
  expect(JSON.parse(String(req.mock.calls.at(-1)?.[2]?.body))).toMatchObject({
    revision: 5,
  });
  expect(screen.queryByText("另存工作稿")).toBeNull();
});

it("compares semantic values independent of JSON key order and flags claims", () => {
  const copy: SlideDeck = {
    ...deck,
    slides: deck.slides.map(
      (p) =>
        ({
          notes: p.notes,
          source: p.source,
          ...Object.fromEntries(Object.entries(p).reverse()),
        }) as typeof p,
    ),
  };
  expect(changedSlides(deck, copy)).toEqual([]);
  copy.slides[1] = { ...copy.slides[1], source: "", title: "承诺提升 38%" };
  expect(changedSlides(deck, copy)).toEqual([1]);
  expect(reviewSlides(copy, false)).toEqual([
    { index: 1, issues: ["数字缺少出处", "复核对客承诺"] },
  ]);
});

const remoteStatus = {
  revision: 4,
  model: null,
  providers: [
    { id: "byok", label: "试用模型", model: "demo", requires_key: true },
    { id: "org", label: "组织配置", model: "team", requires_key: false },
  ],
};
function chooseProvider(id: string) {
  fireEvent.change(screen.getByRole("combobox", { name: "模型服务" }), {
    target: { value: id },
  });
}
async function startRemote() {
  req.mockResolvedValueOnce(remoteStatus);
  render(<SlidesStudio {...props} />);
  await click("试用门店案例");
  chooseProvider("byok");
  fireEvent.change(screen.getByLabelText("API 密钥"), {
    target: { value: "fake-for-test" },
  });
}

it("probes with sample data only and consumes consent once, even if the model falls back", async () => {
  await startRemote();
  req
    .mockResolvedValueOnce({ ready: true, model: "demo" })
    .mockResolvedValueOnce(created);
  await click("AI 生成初稿");
  expect(req).toHaveBeenCalledTimes(1);
  await click("检测模型");
  const consent = await screen.findByLabelText("同意本次发送");
  const [path, , probe] = req.mock.calls[1];
  expect(path).toMatch(/slides\/probe$/);
  expect(JSON.parse(String(probe?.body))).toEqual({
    revision: 4,
    provider_id: "byok",
  });
  expect(probe?.headers).toEqual({ "X-Slides-Api-Key": "fake-for-test" });
  expect(screen.getByRole("button", { name: "AI 生成初稿" })).toBeDisabled();
  fireEvent.click(consent);
  await click("AI 生成初稿");
  await screen.findByText(/试点 · 模型未响应/);
  const plan = req.mock.calls[2][2];
  expect(plan?.headers).toEqual(probe?.headers);
  expect(String(plan?.body)).not.toContain("fake-for-test");
  expect(JSON.parse(String(plan?.body))).toMatchObject({
    provider_id: "byok",
    external_consent: true,
    use_ai: true,
  });
  expect(screen.getByLabelText("同意本次发送")).not.toBeChecked();
  expect(screen.getByRole("button", { name: "预览优化稿" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("单页修改意见"), {
    target: { value: "请补充讲稿" },
  });
  await click("只改本页");
  expect(req).toHaveBeenCalledTimes(3);
  req.mockResolvedValueOnce({ ...created, engine: "local" });
  await click("只美化版式");
  await waitFor(() => expect(req).toHaveBeenCalledTimes(4));
  const visual = req.mock.calls[3][2];
  expect(visual?.headers).toBeUndefined();
  const payload = JSON.parse(String(visual?.body));
  expect(payload).toMatchObject({ mode: "beautify", use_ai: false });
  expect(payload).not.toHaveProperty("provider_id");
  expect(payload).not.toHaveProperty("external_consent");
  expect(document.body.textContent).not.toContain("fake-for-test");
});

it("binds approval to the selected slide, edited deck and both instructions without probing again", async () => {
  await startRemote();
  req
    .mockResolvedValueOnce({ ready: true, model: "demo" })
    .mockResolvedValueOnce(created);
  await click("检测模型");
  const consent = () => screen.getByLabelText("同意本次发送");
  fireEvent.click(await screen.findByLabelText("同意本次发送"));
  await click("AI 生成初稿");
  await screen.findByText(/试点 · 模型未响应/);
  const approve = () => {
    expect(consent()).not.toBeChecked();
    fireEvent.click(consent());
    expect(consent()).toBeChecked();
  };
  approve();
  await click("第 2 页 · 试点");
  approve();
  fireEvent.change(screen.getByLabelText("要点 1"), {
    target: { value: "重新核对门店范围" },
  });
  approve();
  await click("撤销");
  approve();
  await click("重做");
  approve();
  fireEvent.change(screen.getByLabelText("整稿修改要求"), {
    target: { value: "精简标题" },
  });
  expect(screen.getByRole("button", { name: "预览优化稿" })).toBeDisabled();
  await click("前往确认本次发送");
  expect(consent()).toHaveFocus();
  approve();
  fireEvent.change(screen.getByLabelText("单页修改意见"), {
    target: { value: "补充负责人" },
  });
  expect(consent()).not.toBeChecked();
  await click("只改本页");
  expect(consent()).toHaveFocus();
  expect(req).toHaveBeenCalledTimes(3);
  approve();
  req.mockResolvedValueOnce({
    ...created,
    engine: "api",
    deck: {
      ...deck,
      slides: [
        deck.slides[0],
        { ...deck.slides[1], title: "请门店负责人核对范围" },
      ],
    },
  });
  await click("只改本页");
  await screen.findByRole("button", { name: "采用全部修改" });
  expect(req).toHaveBeenCalledTimes(4);
  expect(JSON.parse(String(req.mock.calls[3][2]?.body))).toMatchObject({
    mode: "revise",
    index: 1,
    prompt: "补充负责人",
    external_consent: true,
  });
  await click("采用全部修改");
  expect(screen.getByLabelText("本页标题")).toHaveValue("请门店负责人核对范围");
  expect(consent()).not.toBeChecked();
});

it("invalidates a probe on a key change and forgets the key when switching providers", async () => {
  await startRemote();
  req
    .mockResolvedValueOnce({ ready: true, model: "demo" })
    .mockResolvedValueOnce({ ready: true, model: "team" });
  await click("检测模型");
  fireEvent.click(await screen.findByLabelText("同意本次发送"));
  fireEvent.change(screen.getByLabelText("API 密钥"), {
    target: { value: "replacement" },
  });
  expect(screen.queryByLabelText("同意本次发送")).toBeNull();
  chooseProvider("org");
  expect(screen.queryByLabelText("API 密钥")).toBeNull();
  await click("检测模型");
  await screen.findByLabelText("同意本次发送");
  expect(req.mock.calls[2][2]?.headers).toBeUndefined();
  chooseProvider("byok");
  expect(screen.queryByLabelText("同意本次发送")).toBeNull();
  expect(screen.getByLabelText("API 密钥")).toHaveValue("");
  expect(screen.getByRole("button", { name: "检测模型" })).toBeDisabled();
  chooseProvider("");
  expect(screen.getByRole("button", { name: "生成初稿" })).toBeEnabled();
});

it("does not echo provider errors or accept a mismatched probe and lets users retry", async () => {
  await startRemote();
  req
    .mockRejectedValueOnce(
      new CommercialApiError(502, { error: "fake-for-test" }),
    )
    .mockResolvedValueOnce({ ready: true, model: "wrong" })
    .mockResolvedValueOnce({ ready: true, model: "demo" });
  await click("检测模型");
  expect(await screen.findByRole("alert")).not.toHaveTextContent(
    "fake-for-test",
  );
  await click("检测模型");
  await screen.findByRole("alert");
  expect(screen.queryByLabelText("同意本次发送")).toBeNull();
  await click("检测模型");
  expect(await screen.findByLabelText("同意本次发送")).not.toBeChecked();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("previews single-slide options locally, binds consent to the brief and shows missing lines", async () => {
  req
    .mockResolvedValueOnce(remoteStatus)
    .mockResolvedValueOnce({ ready: true, model: "team" })
    .mockResolvedValueOnce({
      ...created,
      engine: "api",
      model_pages: [1],
      message: "试用模型参与第 1 页。",
      deck: { ...deck, slides: [{ ...samplePage(false), layout: "evidence" }] },
      craft: {
        layout: "evidence",
        covered: [1, 2],
        missing: [3],
        flags: ["请复核授权主体"],
        citations: [{ label: "授权期限参考", lines: [2] }],
      },
    });
  render(<SlidesStudio {...props} />);
  await click("单页精作");
  expect(screen.queryByRole("combobox", { name: "页数" })).toBeNull();
  expect(screen.getByRole("button", { name: "自动选择" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await click("试用投标案例");
  const source = screen.getByRole("textbox", { name: "参考材料" });
  const text = (source as HTMLTextAreaElement).value;
  expect(text).toContain("7 月 5 日");
  await click("流程推演");
  expect(source).toHaveValue(text);
  expect(req).toHaveBeenCalledTimes(1);
  chooseProvider("org");
  await click("检测模型");
  const consent = await screen.findByLabelText("同意本次发送");
  fireEvent.click(consent);
  await click("证据对照");
  expect(consent).not.toBeChecked();
  fireEvent.click(consent);
  fireEvent.change(source, { target: { value: text + "\n仍需核实" } });
  expect(consent).not.toBeChecked();
  await click("AI 生成初稿");
  expect(req).toHaveBeenCalledTimes(2);
  fireEvent.click(consent);
  await click("AI 生成初稿");
  const raw = String(req.mock.calls[2][2]?.body);
  expect(JSON.parse(raw)).toMatchObject({
    count: 1,
    mode: "create",
    composition: "evidence",
    material: text + "\n仍需核实",
    external_consent: true,
    provider_id: "org",
  });
  expect(raw).not.toMatch(/机密项目|内部事项/);
  expect(await screen.findByText("请复核授权主体")).toBeVisible();
  expect(screen.getByText(/第 3 行未标注引用/)).toBeVisible();
  const entry = screen.getByText("授权期限参考");
  fireEvent.click(entry);
  expect(entry.closest("details")).toHaveTextContent("6 月 30 日");
  expect(entry.closest("details")).not.toHaveTextContent("7 月 5 日");
  expect(screen.getByLabelText("同意本次发送")).not.toBeChecked();
  await click("用原材料重新编排");
  expect(screen.getByRole("button", { name: "证据对照" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("textbox", { name: "参考材料" })).toHaveValue(
    text + "\n仍需核实",
  );
  expect(screen.getByRole("combobox", { name: "模型服务" })).toHaveValue("");
});

it("retains the full deck request and slide count when switching back, with no single-slide metadata", async () => {
  req
    .mockResolvedValueOnce({ model: null, revision: 4 })
    .mockResolvedValueOnce(created);
  render(<SlidesStudio {...props} language="en" />);
  await click("Try a store pilot");
  const original = screen.getByRole("textbox", {
    name: "Source material",
  }) as HTMLTextAreaElement;
  const text = original.value;
  await click("Single slide");
  await click("Layers");
  expect(screen.getByRole("textbox", { name: "Source material" })).toHaveValue(
    text,
  );
  await click("Full deck");
  expect(screen.getByRole("combobox", { name: "Slide count" })).toHaveValue(
    "5",
  );
  await click("Create draft");
  await screen.findByRole("textbox", { name: "Deck title" });
  const body = JSON.parse(String(req.mock.calls[1][2]?.body));
  expect(body).toMatchObject({ count: 5, material: text, use_ai: false });
  expect(body).not.toHaveProperty("composition");
});

it("switches empty examples without using the sample in a custom brief", async () => {
  req
    .mockResolvedValueOnce({ model: null, revision: 4 })
    .mockResolvedValueOnce(created);
  render(<SlidesStudio {...props} />);
  await click("单页精作");
  await click("分层架构");
  await click("试用架构案例");
  expect(
    (screen.getByLabelText("参考材料") as HTMLTextAreaElement).value,
  ).toContain("应用层");
  await click("清空案例");
  expect(screen.getByLabelText("参考材料")).toHaveValue("");
  fireEvent.change(screen.getByRole("textbox", { name: /这次给谁讲/ }), {
    target: { value: "给产品负责人讲系统设计" },
  });
  await click("生成初稿");
  await screen.findByRole("textbox", { name: "文稿名称" });
  const body = JSON.parse(String(req.mock.calls[1][2]?.body));
  expect(body).toMatchObject({
    composition: "layers",
    count: 1,
    prompt: "给产品负责人讲系统设计",
    material: "",
    use_ai: false,
  });
});

it("preserves explicit structure, routes by brief first and keeps preview clipping local", () => {
  const raw = {
    prompt: "《试点流程》",
    material: "第一层架构\n第二行\n第三行\n第四行\n第五行\n第六行\n第七行",
  };
  const auto = sketchBrief(raw, "auto", false);
  expect(auto.layout).toBe("journey");
  expect(auto.count).toBe(7);
  expect(auto.page.title).toBe("试点流程");
  expect(auto.page.body).toHaveLength(6);
  expect(auto.page.body.at(-1)).toBe("第七行");
  expect(raw.material).toContain("第六行");
  expect(sketchBrief({ ...raw, prompt: "开会" }, "auto", false).layout).toBe(
    "layers",
  );
  expect(sketchBrief(raw, "evidence", false).layout).toBe("evidence");
});

it("undoes and redoes local rework, then retries quick export without any notes", async () => {
  const page = {
    ...deck.slides[0],
    notes: "INTERNAL NOTE",
    transition: "wipe",
  };
  req
    .mockResolvedValueOnce({ model: null, revision: 4 })
    .mockResolvedValueOnce({
      ...created,
      deck: { ...deck, slides: [page, { ...deck.slides[1], locked: true }] },
    });
  render(<SlidesStudio {...props} />);
  await click("试用门店案例");
  await click("生成初稿");
  await click("本页返工");
  await click("并列三栏");
  await click("仅采用本页");
  const active = () => document.querySelector('[data-scene="columns-3-0"]');
  expect(active()).not.toBeNull();
  await click("撤销");
  expect(active()).toBeNull();
  await click("重做");
  expect(active()).not.toBeNull();
  await click("检查与导出");
  fireEvent.click(screen.getByLabelText(/包含演讲备注/));
  response.mockRejectedValueOnce(new CommercialApiError(429, {}));
  await click("一键导出 PPTX");
  expect(await screen.findByRole("alert")).toHaveTextContent("工作台忙");
  expect(active()).not.toBeNull();
  const first = String(response.mock.calls[0][2]?.body);
  expect(first).not.toContain("INTERNAL NOTE");
  expect(JSON.parse(first)).toMatchObject({
    revision: 4,
    include_notes: false,
    deck: {
      slides: [
        { ...page, layout: "evidence", treatment: "columns", notes: "" },
        { ...deck.slides[1], locked: true, notes: "" },
      ],
    },
  });
  const download = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  const url = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:example");
  try {
    response.mockResolvedValueOnce(
      new Response("PPTX", {
        headers: {
          "Content-Type":
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        },
      }),
    );
    await click("一键导出 PPTX");
    expect(await screen.findByText(/不含讲稿/)).toBeVisible();
    expect(response.mock.calls[1][2]?.body).toBe(first);
    expect(download).toHaveBeenCalledTimes(1);
    await click("讲稿与依据");
    expect(screen.getByDisplayValue("INTERNAL NOTE")).toBeVisible();
  } finally {
    download.mockRestore();
    url.mockRestore();
  }
});

it("gates icon inspection on capability and sends no notes, deck or model credentials", async () => {
  const page = {
    ...deck.slides[0],
    title: "Unclear",
    image: "data:image/jpeg;base64,AAAA",
    notes: "PRIVATE",
  };
  req
    .mockResolvedValueOnce({ ...remoteStatus, icon_review: true })
    .mockResolvedValueOnce({ ...created, deck: { ...deck, slides: [page] } })
    .mockResolvedValueOnce({
      status: "review",
      observed: null,
      intent: null,
      issues: ["unrecognized", "unclear_intent"],
    })
    .mockResolvedValueOnce({
      status: "pass",
      observed: "gate",
      intent: "gate",
      issues: [],
    });
  render(<SlidesStudio {...props} language="en" />);
  await click("Try a store pilot");
  await click("Create draft");
  await click("Check icon");
  expect(await screen.findByText("Review the icon")).toBeVisible();
  expect(screen.getByText(/The title is ambiguous/)).toBeVisible();
  const [path, , request] = req.mock.calls[2];
  expect(path).toMatch(/\/slides\/icon-review$/);
  expect(request?.headers).toBeUndefined();
  expect(JSON.parse(String(request?.body))).toEqual({
    revision: 4,
    title: page.title,
    image: page.image,
  });
  await click("Check icon");
  expect(await screen.findByText("Icon matches the title")).toBeVisible();
  expect(screen.queryByText("Review the icon")).toBeNull();
});
