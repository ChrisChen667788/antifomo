import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { intelligenceApi, type IntelligenceSource } from "@/lib/api/intelligence";
import { SourcePanel, WatchlistPanel } from "./source-panels";

afterEach(() => vi.unstubAllGlobals());

function source(i: number): IntelligenceSource {
  return {
    id: String(i), space_id: "space", name: i === 101 ? "旧来源" : `来源 ${i}`, owner_id: "owner",
    revision: 1, status: "active", access_revoked: false, health: {},
    config: { entry_url: "https://fixture.invalid/notice", approved_domains: ["fixture.invalid"],
      kind: "procurement", parser_key: "html", audience: "space", authorization_ref: "演练",
      max_pages: 1, max_items: 10, max_bytes: 1024, interval_minutes: 60 },
  };
}

it.each(["registry", "watchlist"] as const)("selects a second-page source in the %s panel", async (panel) => {
  const requests: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const { pathname, search } = new URL(url, "http://localhost");
    requests.push(pathname + search);
    let data: unknown;
    if (pathname.endsWith("/watchlists")) data = [];
    else if (pathname.endsWith("/101/health")) data = { last_status: "never_fetched" };
    else if (search.endsWith("&after=100")) data = [source(101)];
    else data = Array.from({ length: 100 }, (_, i) => source(i + 1));
    return { ok: true, status: 200, json: async () => data };
  }));
  const props = { api: intelligenceApi, token: "t", space: { space_id: "space", name: "演练", role: "owner" as const },
    onExpired: vi.fn(), onForbidden: vi.fn() };
  if (panel === "registry") {
    render(<SourcePanel {...props} />);
    fireEvent.click(await screen.findByRole("button", { name: /旧来源/ }));
    expect(screen.getByDisplayValue("旧来源")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "查看采集回执" }));
    expect(await screen.findByText(/来源状态：never_fetched/)).toBeInTheDocument();
  } else {
    render(<WatchlistPanel {...props} />);
    const choice = await screen.findByRole("checkbox", { name: /旧来源/ });
    fireEvent.click(choice);
    expect(choice).toBeChecked();
    expect(screen.getByRole("button", { name: "创建订阅" })).toBeEnabled();
  }
  expect(requests.filter(path => path.startsWith("/api/intelligence/sources?"))).toEqual([
    "/api/intelligence/sources?space_id=space&limit=100",
    "/api/intelligence/sources?space_id=space&limit=100&after=100",
  ]);
});
