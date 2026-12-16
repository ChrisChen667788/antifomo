import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { MemoryApi, MemoryRecord, SkillLedger } from "@/lib/api/commercial-memory";
import { SkillActivity } from "./skill-activity";

afterEach(cleanup);
const card = {id:"m",revision:2,audience:"project",skill_fields:{},content_digest:"a".repeat(64),
  space_id:"s",status:"approved"} as MemoryRecord;
const receipt = {
  actor_id:"me", kind:"adopt", event_id:"used", memory_id:"m", card_revision:2, task_ref:"task", position:1,
  target_kind:"meeting", target:"t", field:"next_action", revision:1, current_revision:2, needs_review:false,
  edited:true, record_id:"record",
};
const data:SkillLedger = {
  viewer_id:"me", references:[receipt], votes:[{...receipt, event_id:"vote", outcome:"useful",reason:"verified"}],
  counts:{adopted_tasks:1, pending:0, handover:0, votes:1},
};
function mount() {
  const api = { uses:vi.fn().mockResolvedValue(data), reviewUse:vi.fn().mockResolvedValue({}),
    feedback:vi.fn().mockRejectedValueOnce(new Error("conflict")) } as unknown as MemoryApi;
  render(<SkillActivity api={api} token="token" space={{space_id:"s",name:"合成项目",role:"editor"}}
    record={card} onExpired={vi.fn()} onForbidden={vi.fn()}/>);
  fireEvent.click(screen.getByText("查看采用记录与评价"));
  return api;
}
it("separates voting from adoption and preserves a transfer reason after a conflict",async()=>{
  const api = mount();
  fireEvent.click(await screen.findByRole("button",{name:/会谈下一步/}));
  expect(screen.getByText(/上次评价为有帮助/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("任务评价"), {target:{value:"irrelevant"}});
  fireEvent.change(screen.getByLabelText("本次理由"), {target:{value:"handover"}});
  fireEvent.change(screen.getByLabelText("接手岗位"), {target:{value:"delivery"}});
  fireEvent.click(screen.getByText("确认改评"));
  await waitFor(()=>expect(api.uses).toHaveBeenCalledTimes(2));
  expect(api.feedback).toHaveBeenCalledWith("token","s","m",expect.objectContaining({
    task_ref:"task",prev_event_id:"vote",reference_id:"used",outcome:"irrelevant",
    reason:"handover",stop_reason:"permission",handover_to:"delivery",
  }));
  expect(screen.getByLabelText("接手岗位")).toHaveValue("delivery");
  expect(api.reviewUse).not.toHaveBeenCalled();
});
it("submits a field review against the current object revision, without a vote",async()=>{
  const api = mount();
  fireEvent.click(await screen.findByText("发起复核"));
  await waitFor(()=>expect(api.reviewUse).toHaveBeenCalledWith("token",expect.objectContaining({
    action:"review",prev_event_id:"used",expected_revision:2,
  })));
  expect(api.feedback).not.toHaveBeenCalled();
});
