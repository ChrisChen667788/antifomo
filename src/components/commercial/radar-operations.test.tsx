import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {radarOperations,RadarDashboard} from "@/lib/api/commercial-radar-operations";
import {IntelligenceApi} from "@/lib/api/intelligence";
import {RadarOperations} from "./radar-operations";

afterEach(()=>{cleanup();vi.restoreAllMocks();});
const clock={raw_text:"2029年04月01日 16:00",at:"2029-04-01T08:00:00Z"};
const fixture:RadarDashboard={
  sources:[{id:"s",name:"演练栏目",column_name:"采购更正",operator_name:"值班同事",
    metrics:{late_documents:1,measured_publications:2,unknown_publication_lag:1,median_publication_lag_seconds:440,
      runs:4,finished:3,success:2,empty:0,failed:1,pending:1,latency_n:3,median_queue_to_finish_seconds:2,
      documents:7,duplicates:2,unknown_document_runs:0,manual_requests:2,manual_repeated_revisions:1,last_http_success:null}}],
  my_updates:[{opportunity_id:"op",title:"港口项目",group:"pkg-01",latest_revision_id:"rev2"}],
  groups:[{key:"pkg-01",events:[{revision_id:"rev2",is_current:true,version:2,kind:"correction",title:"截止时间更正",
    url:"https://test.invalid/ref",published_at:null,project_number:"T-7",package_number:"01",
    deadlines:{submission:clock,question:{...clock,raw_text:"2029年03月28日 10:00"}},missing_attachments:[],
    attachments_authorized:true,eligibility:"须持有合成准入证",attachment_files:[]}]}],
  subscriptions:[{id:"sub",revision:3,name:"按地区关注",source_ids:["s"],enabled:true,industries:[],regions:["上海"],
    capabilities:[],qualifications:["合成准入证"],unavailable_source_count:0,last_refresh:{},matches:[{
      group:"pkg-01",title:"视觉改造",state:"needs_evidence",delivered:false,suppressed_copies:0,
      reasons:{regions:{term:"上海",quote:"实施地区：上海",span_id:"span",revision_id:"rev1"}},
      qualifications:[],gaps:["qualification_unconfirmed:合成准入证"],url:"https://test.invalid/ref",submission:clock}]}],
};
function setup(){
  const read=vi.spyOn(radarOperations,"read").mockResolvedValue(fixture);
  const openSource=vi.fn();const defaultProps={api:{} as IntelligenceApi,token:"token",space:{space_id:"sp",name:"演练",role:"editor" as const},
    onExpired:vi.fn(),onForbidden:vi.fn(),openSource};
  render(<RadarOperations {...defaultProps}/>);
  return {read,openSource};
}
describe("工作台雷达运营",()=>{
  it("按来源核对分母、单独显示投标和澄清时间并定位补录",async()=>{
    const {openSource}=setup();
    expect(await screen.findByText(/成功 2\/3/)).toBeInTheDocument();
    expect(screen.getByText(/重复文档 2\/7/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button",{name:"港口项目 · 查看分配给我的变更"}));
    expect(screen.getByText(/澄清截止.*2029年03月28日/)).toBeInTheDocument();
    expect(screen.getByText(/原文资格条件.*合成准入证/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button",{name:"查看来源与补录入口"}));
    expect(openSource).toHaveBeenCalledWith("s");
  });
  it("显示命中依据、接收去重回执并复用条件修改关注",async()=>{
    const refresh=vi.spyOn(radarOperations,"refresh").mockResolvedValue({new:0,repeated:1});
    const save=vi.spyOn(radarOperations,"save").mockResolvedValue({id:"sub",revision:4});
    setup();
    expect(await screen.findByText(/实施地区：上海/)).toBeInTheDocument();
    expect(screen.getByText(/原文未核实的资格要求/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button",{name:"接收本次提醒"}));
    expect(await screen.findByText("新增 0 条站内提醒，已收过 1 条。")).toBeInTheDocument();
    expect(refresh).toHaveBeenCalledWith("token","sp","sub",3,expect.any(String));
    fireEvent.click(screen.getByRole("button",{name:"修改条件"}));
    fireEvent.change(screen.getByLabelText("地区（多个词用逗号分隔）"),{target:{value:"上海，宁波"}});
    fireEvent.click(screen.getByRole("button",{name:"保存修改"}));
    await waitFor(()=>expect(save).toHaveBeenCalledWith("token","sp",expect.objectContaining({expected_revision:3,regions:["上海","宁波"]}),"sub"));
  });
});
