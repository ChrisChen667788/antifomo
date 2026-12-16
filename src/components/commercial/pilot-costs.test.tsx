import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { commercialRequest } from "@/lib/api/commercial";
import { PilotCosts } from "./pilot-costs";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...await original<typeof import("@/lib/api/commercial")>(), commercialRequest: vi.fn(),
}));
afterEach(cleanup);
it("shows missing price and zero denominator without displaying speculative savings",async()=>{
  const summary = {minutes:20,waiting:20,tasks:1,qualified:0,known_fen:0,unit_fen:null,
    reason:"没有合格件",unpriced:15,overlap:0,first_pass:null};
  vi.mocked(commercialRequest).mockResolvedValue({
    digest:"abc",revision:3,provenance:"rehearsal",rows:[],tasks:[],pairs:[],
    coverage:{active_rows:4,history_rows:5,missing_pairs:1},arms:{local:summary},
  });
  render(<PilotCosts path="/trial" token="a" revision={3} busy={false} editable={false}
    start="2026-12-13" projects={[]} submit={vi.fn()} onExpired={vi.fn()} onForbidden={vi.fn()}/>);
  fireEvent.click(screen.getByText("工时与每份合格产出成本"));
  fireEvent.click(screen.getByText("复算第 3 版"));
  expect(await screen.findByText(/待核（没有合格件）/)).toBeInTheDocument();
  expect(screen.getByText(/人工 20 人分钟 · 等待 20 分钟/)).toBeInTheDocument();
  expect(screen.getByText(/缺价 15 人分钟/)).toBeInTheDocument();
  expect(screen.queryByText(/Infinity|NaN/)).not.toBeInTheDocument();
  expect(commercialRequest).toHaveBeenCalledWith("/trial/costs?revision=3","a");
});

it("shows conflicting time as unresolved and distinguishes additional effort",async()=>{
  vi.mocked(commercialRequest).mockResolvedValue({
    digest:"efg",revision:4,provenance:"rehearsal",rows:[],
    tasks:[{pair_id:"m",arm:"local",task_ref:"T",outcome:"qualified",known_fen:8000,time_conflict:true,people:[]}],
    pairs:[{pair_id:"n",arm:"local",missing:null,released_minutes:-2}],
    coverage:{active_rows:3,history_rows:3,missing_pairs:0},
    arms:{local:{minutes:24,waiting:0,tasks:2,qualified:2,known_fen:0,unit_fen:null,
      reason:"同人跨任务时段待分摊",unpriced:0,overlap:0,conflicting:5,first_pass:null}},
  });
  render(<PilotCosts path="/trial" token="a" revision={4} busy={false} editable={false}
    start="2026-12-13" projects={[]} submit={vi.fn()} onExpired={vi.fn()} onForbidden={vi.fn()}/>);
  fireEvent.click(screen.getByText("工时与每份合格产出成本"));
  fireEvent.click(screen.getByText("复算第 4 版"));
  expect(await screen.findByText(/同一人跨任务重叠 5 人分钟/)).toBeInTheDocument();
  expect(screen.getByText(/额外投入 2 人分钟/)).toBeInTheDocument();
  expect(screen.queryByText(/80\.00 元|释放 -/)).not.toBeInTheDocument();
});
