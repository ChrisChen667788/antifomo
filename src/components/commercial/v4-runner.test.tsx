import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LocalRunner } from "./v4-runner";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("requires a fresh preview, sends only line indexes and hides the result on blur", async () => {
  const status = {
    revision: 1,
    signal_revision: "a",
    owner: false,
    profile_revision: 2,
    enabled: true,
    health: {},
    model: "demo",
    lines: ["First sentence", "Only selected"],
    queue: [],
    previous: [],
    verified: {
      at: "2028-01-02",
      version: "0",
      required_mib: 1,
      available_mib: 3,
    },
  };
  const fetcher = vi.fn(async (_: RequestInfo | URL, init?: RequestInit) =>
    Response.json(
      init?.method === "POST"
        ? { manifest: { budget: { capacity: 1000, total: 1, fits: true } } }
        : status,
    ),
  );
  vi.stubGlobal("fetch", fetcher);
  render(
    <LocalRunner
      path="/local"
      signal="a"
      revision={1}
      token="fixture"
      onAccessError={vi.fn()}
      en={false}
      onMode={vi.fn()}
    />,
  );
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("本机核查 · 配置与队列"));
  fireEvent.click(await screen.findByLabelText("2. Only selected"));
  expect(screen.getByText("加入本机队列")).toBeDisabled();
  fireEvent.click(screen.getByText("预估选段容量"));
  await screen.findByText(/UTF-8/);
  const body = String(
    fetcher.mock.calls.find(([, opts]) => opts?.method === "POST")?.[1]?.body,
  );
  expect(body).not.toContain("Only selected");
  expect(JSON.parse(body)).toMatchObject({
    action: "preview",
    selected: [2],
    tools: [],
  });
  fireEvent.blur(window);
  expect(screen.queryByText(/Only selected/)).toBeNull();
});
