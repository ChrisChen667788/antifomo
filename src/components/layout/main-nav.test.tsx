import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getMessage } from "@/lib/i18n";
import { MainNav } from "./main-nav";
import { PageShell } from "./page-shell";

const route = vi.hoisted(() => ({ pathname: "/", language: "zh-CN" as "zh-CN" | "en" }));
vi.mock("next/navigation", () => ({ usePathname: () => route.pathname }));
vi.mock("@/components/settings/app-preferences-provider", () => ({
  useAppPreferences: () => ({
    preferences: { language: route.language },
    t: (key: string, fallback: string) => getMessage(route.language, key, fallback),
  }),
}));

describe("Classic navigation", () => {
  beforeEach(() => {
    route.pathname = "/";
    route.language = "zh-CN";
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
  });
  afterEach(cleanup);

  it("keeps twelve destinations available and identifies the current parent", () => {
    route.pathname = "/knowledge/accounts/sample";
    render(<MainNav />);
    const links = within(screen.getByRole("navigation")).getAllByRole("link");
    expect(links).toHaveLength(12);
    expect(links.filter((link) => link.getAttribute("aria-current") === "page")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "知识库" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "商业工作台" })).toHaveAttribute("href", "/commercial");
  });

  it("passes keyboard focus between search and the filtered links and resets it on reopen", () => {
    route.language = "en";
    render(<MainNav />);
    fireEvent.keyDown(document, { key: "k", metaKey: true });
    const dialog = screen.getByRole("dialog");
    const search = within(dialog).getByRole("searchbox");
    expect(search).toHaveFocus();
    fireEvent.keyDown(search, { key: "ArrowDown" });
    const destinations = within(dialog).getAllByRole("link");
    fireEvent.keyDown(destinations[0], {key: "End"});
    expect(destinations.at(-1)).toHaveFocus();
    fireEvent.keyDown(destinations[destinations.length - 1], {key: "Home"});
    expect(destinations[0]).toHaveFocus();
    fireEvent.keyDown(destinations[0], {key: "ArrowUp"});
    expect(search).toHaveFocus();
    fireEvent.change(search, { target: { value: "NONSENSE" } });
    expect(within(dialog).getByRole("status")).toHaveTextContent("No pages found");
    fireEvent.change(search, { target: { value: "STUDIO" } });
    fireEvent.keyDown(search, { key: "ArrowDown" });
    const link = within(dialog).getByRole("link");
    expect(link).toHaveFocus();
    expect(link).toHaveAttribute("href", "/studio");
    fireEvent.keyDown(link, { key: "ArrowUp" });
    expect(search).toHaveFocus();
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(dialog).not.toHaveAttribute("open");
    fireEvent.click(screen.getByRole("button", { name: /Find a page/ }));
    expect(within(dialog).getAllByRole("link")).toHaveLength(12);
  });

  it("matches task words across languages and previews the Enter destination", () => {
    render(<MainNav />);
    fireEvent.keyDown(document, { key: "k", ctrlKey: true });
    const panel = within(screen.getByRole("dialog"));
    const input = panel.getByRole("searchbox");
    for (const [query, href] of [
      ["决策　ＮＯＴＥＢＯＯＫ", "/studio"],
      ["  客户   账户  ", "/knowledge"],
      ["交付 sales", "/commercial"],
      ["主题", "/settings"],
    ]) {
      fireEvent.change(input, { target: { value: query } });
      const result = panel.getByRole("link");
      expect(result).toHaveAttribute("href", href);
      expect(result).toHaveAttribute("data-enter");
    }
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(screen.getByRole("dialog")).toHaveAttribute("open");
    fireEvent.change(input, { target: { value: "xxx yyy" } });
    expect(panel.queryByRole("link")).toBeNull();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByRole("dialog")).toHaveAttribute("open");
  });

  it("leaves editor shortcuts alone and provides a meaningful target for the skip link", () => {
    render(
      <>
        <MainNav />
        <PageShell title="项目详情">
          <textarea />
        </PageShell>
      </>,
    );
    fireEvent.keyDown(screen.getByRole("textbox"), { key: "k", ctrlKey: true });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("link", { name: "跳到正文" })).toHaveAttribute(
      "href",
      "#" + screen.getByRole("main").id,
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("项目详情");
  });

  it.each(["/commercial", "/commercial/preview/r5"])("does not mount on %s", (path) => {
    route.pathname = path;
    const { container } = render(<MainNav />);
    expect(container).toBeEmptyDOMElement();
  });
});
