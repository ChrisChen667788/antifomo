import { renderToStaticMarkup } from "react-dom/server";
import { it, expect } from "vitest";
import { TrialAudit } from "./pilot-pairs";
it("does not pronounce a rehearsal a human result", () => {
  const html = renderToStaticMarkup(
    <TrialAudit
      audit={{
        novice: { sa: { people: 4, qualified: 2, meets: false } },
        incidents: { false_signature: 1 },
        blockers: [],
        groups: [],
        handoffs: [{ receiver: "delivery", arm: "local", assigned: 12, submitted: 11, complete: 9 }],
      }}
    />,
  );
  expect(html).toContain("2/4");
  expect(html).toContain("严重错误 1 起");
  expect(html).toContain("完整 9/12");
  expect(html).toContain("真人试用尚无结论");
});
