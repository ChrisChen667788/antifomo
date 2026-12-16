import {cleanup, render, screen, fireEvent} from "@testing-library/react";
import {afterEach,expect,it,vi} from "vitest";
import {MethodCopies} from "./method-copies";

afterEach(()=>{cleanup();vi.unstubAllGlobals()});
it("only offers reviewed steps and recheck notices to a recipient",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>new Response(JSON.stringify({items:[{copy_id:"c",revision:1,status:"approve",title:"接班",steps:{sales:"核实接班人"},stop:"先核原件"}],uses:[{receipt:"x",task:"t",status:"recheck"}]}))));
  render(<MethodCopies token="unit" space={{space_id:"t",role:"reviewer",name:"接收方"}} onExpired={vi.fn()} onForbidden={vi.fn()} signals={[]}/>);
  fireEvent.click(screen.getByText("核对方法与引用"));
  expect(await screen.findByText(/核实接班人/)).toBeInTheDocument();
  expect(screen.getByText(/引用已停用/)).toBeInTheDocument();
  expect(screen.queryByText("审阅材料并提供方法")).toBeNull();
  fireEvent.blur(window);
  expect(screen.queryByText(/核实接班人/)).toBeNull()
});
