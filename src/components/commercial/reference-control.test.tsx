import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest } from "@/lib/api/commercial";
import { ReferenceControl } from "./reference-control";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  req.mockReset();
});
it("requires explicit confirmation and checks the restored backup before activation", async () => {
  const props = {
    oid: "project",
    token: "test",
    disabled: false,
    english: true,
    invalidate: vi.fn(),
  };
  const base = {
    revision: 0,
    mode: "legacy",
    sources: {},
    ready: false,
    backup_verified: false,
  };
  req
    .mockResolvedValueOnce(base)
    .mockResolvedValueOnce({ ...base, revision: 1, mode: "frozen" })
    .mockResolvedValueOnce({
      ...base,
      revision: 1,
      mode: "frozen",
      backup_verified: true,
      ready: true,
    });
  render(<ReferenceControl {...props} />);
  expect(req).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Check readiness"));
  fireEvent.click(await screen.findByText("Freeze responses"));
  expect(req).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Confirm Freeze responses"));
  expect(await screen.findByText("Enable bound review")).toBeDisabled();
  expect(JSON.parse(req.mock.calls[1][2]!.body as string)).toMatchObject({
    action: "freeze",
    expected_revision: 0,
  });
  fireEvent.click(screen.getByText("Recheck"));
  await screen.findByText("Restored copy matches project history.");
  expect(screen.getByText("Enable bound review")).toBeEnabled();
  fireEvent.click(screen.getByText("Enable bound review"));
  fireEvent.click(screen.getByText("Cancel"));
  expect(req).toHaveBeenCalledTimes(3);
});
