import { render, screen, fireEvent, cleanup, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FirstVisitSheet } from "./first-visit-sheet";
import type {ProjectProps} from "./project-tools";

afterEach(()=>{cleanup(); vi.unstubAllGlobals()});
const props:ProjectProps={
  token:"synthetic",persona:"sa",space:{space_id:"space",role:"editor",name:"试点"},
  opportunity:{id:"op",space_id:"space",account_id:"ac",signal_id:"sg",title:"测试",
    owner_id:"sa",stage:"lead",next_action:"取件",deadline:null,revision:1,stage_events:[],actions:[],latest_assessment:null},
  assignees:[{user_id:"sa",name:"合成售前",role:"editor"}],onExpired:vi.fn(),onForbidden:vi.fn(),
};

it("读回分派，使用北京时间，切岗位保留工作摘记，失权后清除隐藏表单",async()=>{
  const notes:unknown[]=[];
  let denied=false;
  let posted:Record<string,string>={};
  vi.stubGlobal("fetch",vi.fn(async(input:string,init:RequestInit)=>{
    if(denied) return new Response("{}",{status:403});
    if(init.method==="POST"){
      posted=JSON.parse(String(init.body));
      const item={id:"visit-a",data:{...posted,bid_context_ref:{revision:3},assignment_id:"task-1"}};
      notes.push(item);
      return new Response(JSON.stringify(item));
    }
    return new Response(JSON.stringify({revision:3,clause:{package:"02",label:"授权书",quote:"可见原件",ended:false},
      questions:[new URL(String(input),"http://localhost").searchParams.get("role")==="sa"?"核对哪个产品？":"谁能签发？"],follow_up:"核实有效期",items:notes}));
  }));
  render(<FirstVisitSheet {...props} bidId="bid" rowId="row"/>);
  const note=await screen.findByLabelText("工作摘记");
  fireEvent.change(note,{target:{value:"工作摘记保密"}});
  fireEvent.click(screen.getByRole("button",{name:"销售首访"}));
  await screen.findByText("谁能签发？");
  fireEvent.click(screen.getByRole("button",{name:"售前首访"}));
  await waitFor(()=>expect(screen.getByLabelText("工作摘记")).toBeVisible());
  expect(screen.getByLabelText("工作摘记")).toHaveValue("工作摘记保密");
  fireEvent.change(screen.getByLabelText("跟进经办人"),{target:{value:"sa"}});
  fireEvent.change(screen.getByLabelText("办理期限（北京时间）"),{target:{value:"2028-11-29T12:00"}});
  fireEvent.click(screen.getByRole("button",{name:"登记跟进事项"}));
  await screen.findByText("已登记的首访事项");
  expect(posted).toMatchObject({role:"sa",bid_id:"bid",row_id:"row",bid_revision:3,due_at:"2028-11-29T04:00:00.000Z"});
  await waitFor(()=>expect(document.activeElement?.id).toBe("visit-visit-a"));
  denied=true;fireEvent.focus(window);
  await screen.findByText("当前无法读取这份工作单。",{exact:false});
  expect(document.body.innerHTML).not.toContain("工作摘记保密");
  expect(document.body.innerHTML).not.toContain("可见原件");
});
