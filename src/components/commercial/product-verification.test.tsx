import {cleanup, render, screen} from "@testing-library/react";
import {afterEach,expect,it} from "vitest";
import {VerificationSummary,type Verification} from "./product-verification";

afterEach(cleanup);
it("keeps two independent source locations and labels mismatched loads",()=>{
  const row={version:"V1",environment:"合成",sample:"A",load:"200",metric:"响应",unit:"ms",value:"8",
    statistic:"p95",evidence:{quote:"报告甲",span_id:"abc"}};
  const item={id:"one",revision:1,blockers:["统一负载"],differences:["load"],state:"verify",
    data:{question:"响应时间",rows:[{...row,side:"ours"},{...row,side:"competitor",load:"400",evidence:{quote:"报告乙",span_id:"def"}}]}} as Verification;
  render(<VerificationSummary item={item}/>);
  expect(screen.getByText("报告甲")).toBeInTheDocument();
  expect(screen.getByText("报告乙")).toBeInTheDocument();
  expect(screen.getByText("负载 · 400")).toHaveClass("bg-amber-100");
  expect(screen.queryByText(/销售转述预览/)).not.toBeInTheDocument();
});
it("withholds old content and customer preview after a policy change",()=>{
  render(<VerificationSummary item={{id:"old",revision:2,state:"stale",blockers:["重取依据"]}}/>);
  expect(screen.getByText("重取依据")).toBeInTheDocument();
  expect(screen.queryByText(/销售转述预览/)).not.toBeInTheDocument();
});
