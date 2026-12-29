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
