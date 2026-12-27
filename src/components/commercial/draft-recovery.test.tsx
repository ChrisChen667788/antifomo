import { webcrypto } from "node:crypto";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, afterEach, it, vi, expect } from "vitest";
import { RecoveryTrial, RecoveryPreview, compare, type Grant } from "../../test/r15-recovery-trial";

const scope = { space: "试点", owner: "甲", project: "演练", draft: "提纲", baseRevision: 5 };
const base = { follow_up_owner: "原跟进人", unknowns: "原问题" };
const local = { ...base, follow_up_owner: "甲" };
let grant: Grant;
let vault: RecoveryTrial;
const makeKey = () =>
  crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
beforeEach(async () => {
  vi.stubGlobal("crypto", webcrypto);
  grant = {
    ...scope,
    verifiedLoss: true,
    consent: true,
    sourceCurrent: true,
    unsigned: true,
    key: await makeKey(),
    keyId: "试验",
    fields: ["follow_up_owner", "unknowns"],
    until: Date.now() + 60000,
  };
  vault = new RecoveryTrial(() => grant);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
it("无真实丢稿或无本人同意，零副本零请求", async () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  for (const [verifiedLoss, consent] of [
    [false, true],
    [true, false],
  ]) {
    grant = { ...grant, verifiedLoss, consent };
    await expect(vault.save(scope, "甲", 0, { unknowns: "演练" })).rejects.toThrow();
  }
  expect(fetchMock).not.toHaveBeenCalled();
  expect(vault.size).toBe(0);
});
it("两端从第5版分别变更，异字段保留，同字段选择并预览后才交本机表单", async () => {
  await vault.save(scope, "A", 0, { follow_up_owner: "甲" });
  await vault.save(scope, "B", 0, { unknowns: "乙核对范围" });
  const first = await vault.read(scope, "B");
  const a = await vault.read(scope, "A");
  expect(compare(base, { ...base, ...a.delta }, first.delta)).toEqual({
    conflicts: [],
    preview: { follow_up_owner: "甲", unknowns: "乙核对范围" },
  });
  await vault.save(scope, "B", 1, { ...first.delta, follow_up_owner: "乙" });
  const updated = await vault.read(scope, "B");
  const restore = vi.fn();
  render(
    <RecoveryPreview
      {...updated}
      base={base}
      local={local}
      valid={() => grant.consent}
      onRestore={restore}
    />,
  );
  expect(screen.getAllByRole("group")).toHaveLength(1);
  const preview = screen.getByRole("button", { name: "预览合并结果" });
  expect(preview).toBeDisabled();
  fireEvent.click(screen.getByLabelText("异端 · 乙"));
  fireEvent.click(preview);
  expect(screen.getByText("乙 · 乙核对范围")).toBeVisible();
  expect(restore).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "仅恢复到本机输入" }));
  expect(restore).toHaveBeenCalledWith({ follow_up_owner: "乙", unknowns: "乙核对范围" });
  expect(local.follow_up_owner).toBe("甲");
});
it("旧副本、跨项目、旧修订、附件、凭据、经验原文、已签发记录或非获准字段一律拒绝", async () => {
  grant.fields = ["unknowns"];
  for (const invalid of [
    { follow_up_owner: "甲" },
    { unknowns: "附件" },
    { unknowns: "经验原文" },
    { unknowns: "token X" },
    { unknowns: "已签发" },
    { unknowns: "范围", extra: "额外数据" },
  ]) {
    await expect(vault.save(scope, "A", 0, invalid)).rejects.toThrow();
  }
  await vault.save(scope, "A", 0, { unknowns: "待核" });
  await expect(vault.save(scope, "A", 0, { unknowns: "替换" })).rejects.toThrow();
  for (const patch of [
    { baseRevision: 4 },
    { owner: "乙" },
    { space: "另" },
    { project: "另" },
    { draft: "另" },
  ]) {
    await expect(vault.read({ ...scope, ...patch }, "A")).rejects.toThrow();
  }
  grant.unsigned = false;
  await expect(vault.read(scope, "A")).rejects.toThrow();
});
it("过期、无密钥、撤权、换人或密钥错误均拒绝，停用后清理", async () => {
  await vault.save(scope, "A", 0, { unknowns: "待核" });
  const original = grant;
  for (const patch of [
    { until: 0 },
    { key: null },
    { sourceCurrent: false },
    { owner: "乙" },
    { key: await makeKey() },
    { consent: false },
  ]) {
    grant = { ...original, ...patch };
    await expect(vault.read(scope, "A")).rejects.toThrow();
  }
  grant = original;
  expect(vault.purge(true)).toEqual({ remaining: 0, removed: 1, stopped: true });
  await expect(vault.read(scope, "A")).rejects.toThrow();
  await expect(vault.save(scope, "A", 0, { unknowns: "待核" })).rejects.toThrow();
});
it("过期不回显输入，到期清理可核销", async () => {
  vi.useFakeTimers();
  await vault.save(scope, "A", 0, { unknowns: "到期机密" });
  const item = await vault.read(scope, "A");
  render(
    <RecoveryPreview {...item} base={base} local={local} valid={() => true} onRestore={vi.fn()} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "预览合并结果" }));
  expect(screen.getByText(/到期机密/)).toBeVisible();
  act(() => {
    vi.advanceTimersByTime(61000);
  });
  expect(screen.queryByText(/到期机密/)).toBeNull();
  expect(screen.getByText(/重新查证/)).toBeVisible();
  expect(vault.purge()).toEqual({ remaining: 0, removed: 1, stopped: false });
});
