import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QualityCitationReview } from "./quality-citation-review";

it("shows the reason for uncertainty and requests the chosen source context on demand", async () => {
  const row = { page: 80, start: 5216, end: 5245 };
  const open = vi.fn().mockResolvedValue("用于控件测试的独立服务条款");
  render(
    <QualityCitationReview
      hint={{
        reason: "overlap_across_pages",
        locations: [{ page: 75, start: 100, end: 131 }, row],
      }}
      open={open}
    />,
  );
  expect(screen.getByLabelText("引用待复核")).toBeTruthy();
  expect(screen.queryByText("用于控件测试的独立服务条款")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "查看第 80 页前后文" }));
  expect(await screen.findByText("用于控件测试的独立服务条款")).toBeTruthy();
  expect(open).toHaveBeenCalledWith(row);
});

it("opens the precise text for an unpaged candidate without a cross-page hint", async () => {
  const row = { page: null, start: 19, end: 28 };
  const open = vi.fn().mockResolvedValue("待核的原文段落");
  render(<QualityCitationReview references={[row]} open={open} />);
  fireEvent.click(screen.getByRole("button", { name: "查看原文位置 19–28" }));
  expect(await screen.findByText("待核的原文段落")).toBeTruthy();
  expect(open).toHaveBeenCalledWith(row);
});
