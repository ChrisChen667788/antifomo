import {cleanup, fireEvent, render, screen, waitFor} from "@testing-library/react";
import {afterEach, expect, it, vi} from "vitest";
import {OpportunityFirstVisit} from "./opportunity-first-visit";
import {RunDetails} from "./track-monitor";
import type {ProjectProps} from "./project-tools";

afterEach(()=>{cleanup(); vi.unstubAllGlobals();});
const props:ProjectProps = {
  token:"synthetic",persona:"sales",space:{space_id:"space",role:"editor",name:"试点"},
  opportunity:{id:"op",space_id:"space",account_id:"ac",signal_id:"sg",title:"测试商机",
    owner_id:"sales",stage:"lead",next_action:"复核能力",deadline:null,revision:1,stage_events:[],actions:[],latest_assessment:null},
  assignees:[{user_id:"sa",name:"合成售前",role:"editor"}],onExpired:vi.fn(),onForbidden:vi.fn(),
};
it("以本商机的三个问题和原文开单，按北京时点交给另一岗",async()=>{
  const records:unknown[]=[];
  let payload:Record<string,string>={};
  vi.stubGlobal("fetch",vi.fn(async (url:string, opts:RequestInit={})=>{
    const path=new URL(url).pathname;
    if(path.endsWith("/meeting-guide")) return Response.json({role:"sales",questions:["问题一","问题二","问题三"],
      people:["采购经办"],materials:["客户用例"],completion:[],source_refs:[{quote:"采购人原句"}]});
    if(path.endsWith("/meetings") && opts.method==="POST"){
      payload=JSON.parse(String(opts.body));const note={id:"meet",data:payload};
      records.push(note);return Response.json(note);
    }
    return Response.json({items:records});
  }));
  render(<OpportunityFirstVisit {...props}/>);
  await screen.findByText("问题三");
  expect(screen.getByText("采购人原句")).not.toBeVisible();
  fireEvent.change(screen.getByLabelText("客户答复"),{target:{value:"需要审计报告"}});
  fireEvent.change(screen.getByLabelText("接手经办人"),{target:{value:"sa"}});
  fireEvent.change(screen.getByLabelText("跟进期限（北京时间）"),{target:{value:"2027-03-01T14:30"}});
  fireEvent.click(screen.getByRole("button",{name:"保存首访并分派"}));
  await screen.findByText("已登记的拜访与分派");
  expect(payload).toMatchObject({owner_id:"sa",role:"sales",next_action:"复核能力",due_at:"2027-03-01T06:30:00.000Z"});
  await waitFor(()=>expect(screen.getByText("需要审计报告")).toBeInTheDocument());
});
it("可核查待判原因、首次发现及该来源的未读范围",()=>{
  render(<RunDetails run={{id:"r",status:"succeeded",queries:[],sources:[{source_id:"s",name:"登记采购栏目",
    status:"partial",captured:1,cursor:{pending:["a","b"]}}],candidates:[{candidate_key:"c",title:"采购意向",
    stage:"intention",disposition:"track_intention",reason:"等待正式公告",matched_terms:["智能"],
    term_locations:[{term:"智能",fields:["purchaser","subject"]}],source_id:"s",first_seen_at:"2026-12-11T07:00:00Z",
    stage_basis:"年度采购意向",fit_reason:"",url:"https://example.org/intent",evidence:{level:"source",quote:"原句"}}]}}
    openSignal={vi.fn()} openWork={vi.fn()}/>);
  fireEvent.click(screen.getByText("采购意向",{selector:"strong"}));
  expect(screen.getByText("智能（采购人名称、采购标的）")).toBeVisible();
  expect(screen.getByText("2 条已排队链接")).toBeVisible();
  expect(screen.getByText("首次发现")).toBeVisible();
  expect(screen.getByText("等待正式公告")).toBeVisible();
});
