import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { commercialApi } from "@/lib/api/commercial";
import { BusinessPanel } from "./business-panel";
import { createPreviewApis } from "./preview-fixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("offers an older approved capability and clears the option after its source is revoked on refresh", async () => {
  let withdrawn = false;
  const calls: string[] = [];
  const deps = createPreviewApis();
  const { token, me } = deps.initialSession;
  const space = me.spaces[0];
  const [current] = await deps.businessApi.opportunities(token, space.space_id);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (value: string) => {
      const url = new URL(value);
      const drafts = url.pathname.endsWith("/drafts");
      calls.push(url.pathname + url.search);
      const row = (index: number, kind: string, effective = false) =>
        drafts
          ? { id: "d" + index, kind, title: "证明 " + index }
          : {
              id: "r" + index,
              draft_id: "d" + index,
              effective,
              title:
                index === 101
                  ? "第二页的有效批准"
                  : "过期或不适用的批准 " + index,
            };
      const page = url.searchParams.has("after")
        ? withdrawn
          ? [row(102, "capability", false)]
          : [row(101, "capability", true), row(102, "capability", false)]
        : Array.from({ length: 100 }, (_, i) => row(i + 1, "proposal", true));
      return { ok: true, status: 200, json: async () => page };
    }),
  );
  render(
    <BusinessPanel
      api={deps.businessApi}
      intelligenceApi={deps.intelligenceApi}
      workspaceApi={commercialApi}
      initialOpportunityId={current.id}
      token={token}
      space={space}
      userId={me.user_id}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const choice = await screen.findByLabelText("组织能力批准依据（可留空待核）");
  await waitFor(() => expect(choice).toHaveTextContent("第二页的有效批准"));
  expect(choice).not.toHaveTextContent("过期或不适用的批准");
  fireEvent.change(choice, { target: { value: "r101" } });
  expect(choice).toHaveValue("r101");
  withdrawn = true;
  fireEvent.click(screen.getByRole("button", { name: "刷新客户与商机" }));
  await waitFor(() => expect(choice).not.toHaveTextContent("第二页的有效批准"));
  expect(choice).toHaveValue("");
  for (const [path, after] of [
    ["/api/commercial/drafts", "d100"],
    ["/api/reviews", "r100"],
  ]) {
    expect(
      calls.filter(
        (s) => s.startsWith(path + "?") && s.endsWith("&after=" + after),
      ),
    ).toHaveLength(2);
  }
});
