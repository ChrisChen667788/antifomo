import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProjectFieldError, ProjectForm, type ProjectField } from "./project-form";

vi.mock("./workspace-navigation", async (original) => ({
  ...(await original<typeof import("./workspace-navigation")>()),
  useWorkspaceNavigation: () => ({ modern: true }),
}));
afterEach(cleanup);

const fields: ProjectField[] = [
  { key: "version", label: "版本", initial: "2.20", required: true },
  { key: "cost", label: "费用上限", kind: "number", required: true },
  { key: "reason", label: "依据", kind: "textarea", required: true },
  { key: "note", label: "备注" },
];

it("counts zero but not blank text and locates the next field inside the correct form", () => {
  const send = vi.fn();
  const editor = <ProjectForm fields={fields} busy={false} send={send} submit="保存" />;
  render(<>{editor}{editor}</>);
  const secondCost = screen.getAllByLabelText("费用上限")[1];
  const jump = screen.getAllByRole("button", {name: "定位待填项 · 费用上限"})[1];
  expect(jump.getAttribute("aria-controls")).toBe(secondCost.id);
  fireEvent.click(jump);
  expect(document.activeElement).toBe(secondCost);
  fireEvent.change(secondCost, {target: {value: "0"}});
  const reason = screen.getAllByLabelText("依据")[1];
  fireEvent.change(reason, {target: {value: "  "}});
  const progress = screen.getAllByRole("progressbar", {name: "已填写必填项"})[1];
  expect(progress.getAttribute("aria-valuetext")).toBe("已填写 2 项，共 3 项");
  fireEvent.click(screen.getByRole("button", {name: "定位待填项 · 依据"}));
  expect(document.activeElement).toBe(reason);
  fireEvent.change(reason, {target: {value: "已核对"}});
  expect(screen.getByRole("status").textContent).toContain("必填项已填齐");
  expect(send).not.toHaveBeenCalled();
});

it("points back to a returned field without clearing the draft", async () => {
  const send = vi.fn().mockRejectedValue(new ProjectFieldError("version", "版本已登记"));
  render(<ProjectForm fields={fields} busy={false} send={send} submit="保存" />);
  fireEvent.change(screen.getByLabelText("费用上限"), {target: {value: "5"}});
  fireEvent.change(screen.getByLabelText("依据"), {target: {value: "已核对"}});
  fireEvent.click(screen.getByRole("button", {name: "保存"}));
  const version = screen.getByLabelText("版本");
  await waitFor(() => expect(document.activeElement).toBe(version));
  expect(screen.queryByText("必填项已填齐")).toBeNull();
  screen.getByLabelText("备注").focus();
  fireEvent.click(screen.getByRole("button", {name: "定位待修改项 · 版本"}));
  expect(document.activeElement).toBe(version);
  expect(screen.getByDisplayValue("已核对")).toBeTruthy();
  fireEvent.change(version, {target: {value: "2.21"}});
  expect(screen.getByText("必填项已填齐")).toBeTruthy();
  expect(send).toHaveBeenCalledTimes(1);
});
