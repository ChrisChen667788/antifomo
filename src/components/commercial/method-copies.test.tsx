import {act, cleanup, render, screen, fireEvent} from "@testing-library/react";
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

it("discards late data after blur and lets the user explicitly recheck", async () => {
  let resolve!: (response: Response) => void;
  const pending = new Promise<Response>((done) => { resolve = done; });
  const reply = () => new Response(JSON.stringify({
    items: [{ copy_id: "a", revision: 1, status: "approve", title: "方法", steps: { sales: "确认交接原件" } }],
    uses: [],
  }));
  const request = vi.fn().mockReturnValueOnce(pending).mockImplementation(async () => reply());
  vi.stubGlobal("fetch", request);
  render(<MethodCopies token="unit" space={{space_id:"t",role:"reviewer",name:"接收方"}} onExpired={vi.fn()} onForbidden={vi.fn()} signals={[]}/>);
  const read = screen.getByText("核对方法与引用");
  fireEvent.click(read);
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.blur(window);
  await act(async () => { resolve(reply()); await pending; });
  expect(read).not.toBeDisabled();
  expect(screen.queryByText(/确认交接原件/)).toBeNull();
  fireEvent.click(read);
  expect(await screen.findByText(/确认交接原件/)).toBeInTheDocument();
  fireEvent(window, new Event("pagehide"));
  expect(screen.queryByText(/确认交接原件/)).toBeNull();
});
