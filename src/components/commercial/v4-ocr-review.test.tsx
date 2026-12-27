import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { type OcrInspection, RiskNotice, ProofFields } from "./v4-ocr-review";

const check: OcrInspection = {
  flags: ["low", "changed", "date_invalid"],
  required: true,
  source: ["USD", "1", "00", "2026-02-30"],
  corrected: ["USD", "1000", "2026-02-28"],
  proof: "a".repeat(64),
  blocked: [],
  needs_resubmit: false,
};
afterEach(cleanup);
it("requires a matching transcription and explicit page acknowledgement", () => {
  const { container } = render(
    <form>
      <ProofFields t={(_, en) => en} inspection={check} />
    </form>,
  );
  const form = container.querySelector("form")!;
  const facts = screen.getByRole("textbox");
  fireEvent.change(facts, { target: { value: "USD  100 2026-02-28" } });
  fireEvent.click(screen.getByRole("checkbox"));
  expect(form.checkValidity()).toBe(false);
  fireEvent.change(facts, { target: { value: "USD 1000 2026-02-28" } });
  expect(form.checkValidity()).toBe(true);
  expect(new FormData(form).get("source_check")).toBe(check.proof);
  fireEvent.click(screen.getByRole("checkbox"));
  expect(form.checkValidity()).toBe(false);
});
it("reports suspect source values and opens the original page without approving", () => {
  const open = vi.fn();
  render(
    <RiskNotice
      t={(zh) => zh}
      inspection={{ ...check, blocked: ["date_invalid"] }}
      page={12}
      open={open}
    />,
  );
  expect(screen.getByText(/原件物理页 12/)).toBeVisible();
  expect(screen.getByText(/识别值/)).toHaveTextContent("2026-02-30");
  expect(screen.getByText(/修订值/)).toHaveTextContent("2026-02-28");
  expect(screen.getByRole("status")).toHaveTextContent("日期无效");
  fireEvent.click(screen.getByRole("button", { name: "回到原件核对本页" }));
  expect(open).toHaveBeenCalledOnce();
});
it("requires resubmission of a stale review and does not add controls to normal text", () => {
  render(
    <>
      <RiskNotice
        t={(_, en) => en}
        inspection={{ ...check, needs_resubmit: true }}
        page={4}
      />
      <ProofFields
        t={(_, en) => en}
        inspection={{ ...check, required: false, proof: null }}
      />
    </>,
  );
  expect(screen.getByRole("status")).toHaveTextContent(
    /Submit a new correction/,
  );
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
});
