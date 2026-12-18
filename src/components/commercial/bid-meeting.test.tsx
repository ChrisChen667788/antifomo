import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import type { Book } from "./r12-bid-editor";
import type { ProjectProps } from "./project-tools";
import { R12BidBook } from "./r12-bid";
import { BidMeeting } from "./bid-meeting";
import {
  type Handoff,
  type Timing,
  beijing,
  verifiedClocks,
  duration,
  schedule,
  proofWindow,
  clarificationImpact,
  comparison,
  preread,
  isCurrent,
} from "./bid-meeting-logic";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const project = {
  token: "local",
  space: { space_id: "test", role: "editor" },
  opportunity: { id: "project" },
  assignees: [{ user_id: "me", name: "售前甲" }],
  userId: "me",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const bid = { id: "bid-a", data: { package_key: "A", title: "主包" } };
const peer = { id: "bid-b", data: { package_key: "B", title: "副包" } };
const cutoff = "2030-06-15T02:00:00Z";
const earlier = "2030-06-14T01:00:00Z";
const now = "2030-06-11T04:00:00Z";
const ids = ["a", "b"];
const base: Book = {
  package_key: "A",
  revision: 7,
  bid_revision: 4,
  clock: cutoff,
  sha256: "abc",
  document: "",
  citation_count: 2,
  blockers: [],
  rows: [
    { id: "row", label: "审计", source_keys: ["key"], proof_available: true },
  ],
  sources: { key: { quote: "需提交报告" } },
  coverage: [],
  reply_keys: [],
  questions: [],
  receipts: [],
  queue: [],
  criteria: ids.map((id) => ({
    id,
    row_id: "row",
    status: "verified",
    ready: true,
    pin: { quote: "需提交报告" + id },
    check: "核实报告" + id,
    obligation: "required",
    assessment: {
      result: "full",
      by: "me",
      note: "内部",
      proof: { entry_id: "same" },
    },
    proof_check: {
      valid: true,
      explicit_lot: true,
      expires_at: "2031-04-02T03:00:00Z",
    },
  })),
  sections: ids.map((id) => ({
    id: "section-" + id,
    heading: "正文" + id,
    criteria: [id],
    wording: "提供报告" + id,
    author: "me",
  })),
  impact: {
    bid_id: bid.id,
    package_key: "A",
    manual: false,
    terminated: false,
    rows: ids.map((id) => ({
      criterion_id: id,
      row_id: "row",
      edition: 1,
      reason: "verified",
      changed: false,
      current_quotes: [],
      sections: ["section-" + id],
      proof_digest: "digest",
      dependent_ids: ids,
    })),
  },
};
const receipt = { id: "receipt", at: earlier, sha256: "abc", valid: true };
const signed = { ...base, receipts: [receipt] };
const data: Handoff = {
  bid_id: bid.id,
  bid_revision: 4,
  book_revision: 7,
  receipt_id: receipt.id,
  signed_at: earlier,
  package_key: "A",
  sha256: "abc",
  sections: base.sections.map((s, i) => ({
    id: s.id,
    heading: s.heading,
    wording: s.wording,
    requirements: [{ id: ids[i], quote: base.criteria[i].pin.quote }],
  })),
};
function panel(book = base, edit = true) {
  const props = {
    book,
    project,
    bid,
    bids: [bid, peer],
    selectBid: vi.fn(),
    open: vi.fn(),
    send: vi.fn(async () => true),
    edit,
    busy: false,
  };
  render(<BidMeeting {...props} />);
  return props;
}
function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}
function set(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}

it("2.175 verifies both identities, revisions and timesteps before ranking lots", () => {
  const a: Timing = {
    bid_id: bid.id,
    package_key: "A",
    revision: 7,
    bid_revision: 4,
    clock: cutoff,
    as_of: now,
    state: "confirmed",
  };
  const b: Timing = { ...a, bid_id: peer.id, package_key: "B", clock: earlier };
  const compare = (x: Timing, y: Timing) =>
    verifiedClocks(base, [bid, peer], [x, y]);
  expect(beijing(cutoff)).toContain("10:00:00");
  expect(compare(a, b)?.difference).toEqual(-25 * 3600000);
  expect(duration(-25 * 3600000)).toEqual("1 天 1 小时");
  expect(compare(a, a)).toBeNull();
  expect(compare({ ...a, revision: 5 }, b)).toBeNull();
  expect(compare(a, { ...b, as_of: "invalid" })).toBeNull();
  expect(compare(a, { ...b, state: "check" })?.clocks).toEqual([cutoff, null]);
  expect(compare(a, { ...b, as_of: earlier })?.difference).toBeNull();
});

it("2.176 separates shared proof dependencies from direct quotations and blocks stale replies", () => {
  const altered = structuredClone(base);
  const q = {
    id: "q",
    target: "a",
    question: "验收条件？",
    reply: { quote: "旧条件" },
  };
  altered.questions = [q, { ...q, id: "discarded", superseded: true }];
  altered.blockers.push({ code: "question", label: "待复核", target: q.id });
  const [impact] = clarificationImpact(altered);
  expect(impact.state).toEqual("答复已变更");
  expect(impact.direct.map((s) => s.heading)).toEqual(["正文a"]);
  expect(impact.indirect.map((s) => s.heading)).toEqual(["正文b"]);
  altered.impact!.rows[1].proof_digest = "other";
  expect(clarificationImpact(altered)[0].indirect).toEqual([]);
  const props = panel(altered);
  click("澄清影响");
  expect(screen.queryByText(/旧条件/)).toBeNull();
  click("查看问题与正式答复");
  expect(props.open).toHaveBeenCalledWith("evidence", "a");
});

it("2.177 orders work by urgency, excludes optional accepted deviations and identifies the assignee", () => {
  const b = structuredClone(base);
  const assignment = (due_at: string) => ({
    owner_id: "me",
    reason: "补证",
    due_at,
  });
  const item = { ...base.criteria[0], ready: false, status: "returned" };
  b.criteria = [
    { ...item, id: "late", assignment: assignment(cutoff) },
    item,
    { ...item, id: "past", assignment: assignment(now) },
    {
      ...item,
      id: "later",
      assignment: assignment(earlier),
      status: "submitted",
    },
    { ...item, id: "ex", status: "deviation", obligation: "optional" },
    base.criteria[1],
  ];
  const result = schedule(b, Date.parse(now));
  expect(result.map((r) => r.label)).toEqual([
    "已逾期",
    "待分派",
    "不早于截标",
    "已排期",
  ]);
  expect(result.at(-1)).toMatchObject({
    stage: "独立复核",
    buffer: 25 * 3600000,
  });
  b.blockers.push({ code: "clock", target: null, label: "待核时间" });
  expect(schedule(b, Date.parse(now)).every((r) => r.buffer === null)).toBe(
    true,
  );
  const props = panel(b);
  click("补证排期");
  click("待复核 1");
  click("查看待复核证明");
  expect(props.open).toHaveBeenCalledWith("evidence", "later");
});

it("2.178 groups only the same proof and flags uncovered, ambiguous or cross-lot dates", () => {
  const b = structuredClone(base);
  expect(proofWindow(b)).toHaveLength(1);
  b.criteria[0].proof_check = {
    valid: true,
    explicit_lot: true,
    expires_at: cutoff,
  };
  b.criteria[1].proof_check = { valid: false, reason: "lot_conflict" };
  expect(proofWindow(b)[0].notes).toEqual(
    new Set([
      "有效期未覆盖截标",
      "包号冲突",
      "未明确限定本包",
      "未提取到有效期",
    ]),
  );
  b.impact!.rows[1].proof_digest = null;
  expect(proofWindow(b)).toHaveLength(2);
});

it("2.179 normalizes rate and latency units, refusing impossible or mismatched evidence", () => {
  const rate = { ref: "A", value: "30", unit: "rps" };
  const reference = { ref: "B", value: "1200", unit: "rpm" };
  const checks = Array(4).fill(true);
  expect(comparison("throughput", rate, reference, checks)).toMatchObject({
    preferred: "本方案样本占优",
    pct: 50,
  });
  for (const patch of [
    { value: "0" },
    { value: "1.2s" },
    { ref: " Ａ " },
    { unit: "ms" },
  ])
    expect(
      comparison("throughput", rate, { ...reference, ...patch }, checks),
    ).toHaveProperty("error");
  expect(comparison("throughput", rate, reference, [true])).toHaveProperty(
    "error",
  );
  const props = panel();
  click("竞品复测");
  set("本方案报告与页码", "甲");
  set("竞品报告与页码", "乙");
  set("本方案实测值", "300");
  set("竞品实测值", "0.4");
  set("竞品单位", "s");
  for (const field of screen.getAllByRole("checkbox")) fireEvent.click(field);
  expect(screen.getByRole("status")).toHaveTextContent("低 25%");
  set("本方案实测值", "400");
  expect(screen.getByRole("status")).toHaveTextContent("暂不比较");
  expect(props.send).not.toHaveBeenCalled();
});

it("2.180 an edited question posts once through the existing revision-bound command and keeps the selected target", async () => {
  const posts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/bids")) return Response.json({ items: [bid] });
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        posts.push(body);
        return Response.json({
          ...base,
          revision: 8,
          questions: [
            {
              id: "q",
              question: body.question,
              target: body.target,
              reply: null,
            },
          ],
        });
      }
      return Response.json(base);
    }),
  );
  render(<R12BidBook {...project} />);
  fireEvent.click(await screen.findByRole("button", { name: "会审工作单" }));
  click("新人提问");
  set("澄清子项", "b");
  set("需要确认", "acceptance");
  expect(screen.getByLabelText("澄清问题草稿")).toHaveDisplayValue(
    /标包 A.*核实报告b.*整改期限/,
  );
  set("澄清问题草稿", "请确认复验地点？");
  click("登记到当前标包");
  expect(await screen.findByText(/已登记 1 问/)).toBeInTheDocument();
  expect(posts).toEqual([
    expect.objectContaining({
      target: "b",
      action: "ask",
      expected_revision: 7,
      bid_revision: 4,
      question: "请确认复验地点？",
    }),
  ]);
  click("查看或补录正式答复");
  expect(await screen.findByLabelText("核验子项")).toHaveValue("b");
});
it("2.180 a viewer can read the suggested wording but cannot post", () => {
  panel(base, false);
  click("新人提问");
  expect(screen.getByText(/标包 A.*授权书/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "登记到当前标包" })).toBeNull();
});
it("2.181 flags absolute guarantees alongside stale evidence, omissions and unresolved clarifications", () => {
  const changed = structuredClone(base);
  changed.sections = changed.sections.slice(0, 1);
  changed.sections[0].wording = "保证通过，并承诺 100% 可用";
  changed.blockers = [
    { code: "section_stale", label: "旧", target: "section-a" },
  ];
  changed.questions = [
    { id: "q", question: "待确认", target: "a", reply: null },
  ];
  const checks = preread(changed);
  expect(checks.missing.map((c) => c.id)).toEqual(["b"]);
  expect(checks.sections[0].flags).toEqual([
    "引用已变化",
    "仍有待澄清项",
    "核对承诺用词「保证通过、100%」",
  ]);
  const props = panel(changed);
  click("签发核读");
  fireEvent.click(screen.getByRole("checkbox"));
  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "1");
  click("前往签发检查");
  expect(props.open).toHaveBeenCalledWith("sign");
  expect(props.send).not.toHaveBeenCalled();
});
it("2.182 refuses stale receipts, missing duplicative or substituted references even with an unchanged digest", () => {
  expect(isCurrent(signed, bid, data)).toBe(true);
  for (const patch of [
    { bid_id: "other" },
    { book_revision: 6 },
    { sha256: "x" },
    { bid_revision: 5 },
    { receipt_id: "other" },
    { signed_at: cutoff },
    { sections: data.sections.slice(0, 1) },
    { sections: [data.sections[0], data.sections[0]] },
  ])
    expect(isCurrent(signed, bid, { ...data, ...patch })).toBe(false);
  const other = structuredClone(data);
  other.sections[0].requirements[0].quote = "替换";
  expect(isCurrent(signed, bid, other)).toBe(false);
});

it("2.182 clears on blur, ignores a late response and preserves authorization errors", async () => {
  let resolve!: (response: Response) => void;
  const pending = new Promise<Response>((done) => {
    resolve = done;
  });
  const fetcher = vi
    .fn()
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(Response.json(data))
    .mockResolvedValueOnce(
      Response.json(
        { detail: { code: "source_access_denied" } },
        { status: 403 },
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  panel(signed);
  click("交接清单");
  click("核验回执并查看清单");
  expect(fetcher.mock.calls[0][0]).toContain(
    "/response-book/bid-a?brief=handoff&receipt_id=receipt",
  );
  fireEvent(window, new Event("blur"));
  await act(async () => resolve(Response.json(data)));
  expect(screen.queryByText("提供报告a")).toBeNull();
  click("核验回执并查看清单");
  expect(await screen.findByText("提供报告a")).toBeInTheDocument();
  fireEvent(window, new Event("blur"));
  expect(screen.queryByText("提供报告a")).toBeNull();
  click("核验回执并查看清单");
  await waitFor(() =>
    expect(project.onForbidden).toHaveBeenCalledWith("source"),
  );
  expect(screen.queryByText("提供报告a")).toBeNull();
});
