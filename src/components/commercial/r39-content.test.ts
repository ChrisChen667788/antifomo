import { expect, it } from "vitest";
import { proseLanguage } from "./r39-content";
it("identifies Chinese project content on the English desk and English clauses on the Chinese desk", () => {
  expect(proseLanguage("企业 AI 联合评审")).toBe("zh");
  expect(proseLanguage("The supplier shall provide a receipt.")).toBe("en");
});
it("does not assign English to a reference, a name or an unknown script", () => {
  for (const text of [
    undefined,
    "ACME-LT-59",
    "Ana Silva",
    "製品について",
    "승인",
    "ترخيص",
  ])
    expect(proseLanguage(text)).toBeUndefined();
});
