import { renderToString } from "react-dom/server";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TeamLogin } from "./r20-login";

afterEach(cleanup);
it("keeps the server form inert until hydration and handles the first toggle", () => {
  const form = (
    <TeamLogin
      brand="示例工作区"
      user=""
      password=""
      setPassword={vi.fn()}
      setUser={vi.fn()}
      busy={false}
      error=""
      onLogin={vi.fn()}
    />
  );
  const container = document.createElement("div");
  container.innerHTML = renderToString(form);
  document.body.append(container);
  const fields = container.querySelectorAll("input,button");
  expect(fields.length).toBe(4);
  fields.forEach((el) => expect(el).toBeDisabled());
  render(form, { container, hydrate: true });
  fields.forEach((el) => expect(el).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "显示密码" }));
  expect(screen.getByLabelText("密码")).toHaveAttribute("type", "text");
  fireEvent.click(screen.getByRole("button", { name: "隐藏密码" }));
  expect(screen.getByLabelText("密码")).toHaveAttribute("type", "password");
});
