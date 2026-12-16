/** Fictional release records for client tests, never imported by application code. */
export const exampleBuild = "a".repeat(64);
export const previousBuild = "b".repeat(64);
export const rolloutGaps = [
  "本人确认不足",
  "缺项目质量样本",
  "目标负载未核",
  "2.20 维持延期",
  "2.21 维持延期",
] as const;
const missing = {
  classic: ["经典线独立凭据未提供"],
  native: [],
  crm: ["缺外写授权"],
  mobile: ["缺现场损失凭证"],
  hybrid: ["未完成检索验证"],
  memos: ["缺净节时证明"],
  rollout: rolloutGaps,
};
const roles = ["sales", "sa", "delivery", "service"] as const;
export const reviewFixture = (build = exampleBuild) => {
  const previous = {
    build_digest: previousBuild,
    revision: 2,
    state: "revoked",
    component: "native",
    role: "sales",
    missing: ["旧版签收已撤销"],
    reviewer: "模拟签收人乙",
    scope: "历史范围码",
    review_on: "2026-12-20",
    expires_at: "2027-01-01",
    rollback_to: "2.132",
    receipt_digests: ["c".repeat(64)],
    provenance: "rehearsal",
    digest: "d".repeat(64),
    product_line: "commercial",
  };
  const items = Object.entries(missing).flatMap(([component, required], i) =>
    roles.map((role, k) => {
      const registered =
        component === "native" && role === "sales" && build === exampleBuild;
      const pending = required.length > 0 || build !== exampleBuild;
      return {
        ...previous,
        build_digest: build,
        role,
        component,
        revision: registered ? 1 : 0,
        product_line: component === "classic" ? "classic" : "commercial",
        state: registered
          ? "limited"
          : pending
            ? component === "rollout"
              ? "hold"
              : "pending"
            : "ready",
        reviewer: registered ? "模拟签收人甲" : "",
        scope: registered ? "内部范围码" : "",
        review_on: registered ? "2026-12-26" : "",
        expires_at: registered ? "2027-01-03" : "",
        rollback_to: registered ? "2.133" : "",
        receipt_digests: registered ? ["e".repeat(64), "f".repeat(64)] : [],
        missing:
          component === "native" && pending ? ["新版请重新核证"] : required,
        digest: (1 + i * 4 + k).toString(16).padStart(64, "0"),
      };
    }),
  );
  return {
    build_digest: build,
    revision: 3,
    items,
    history: [previous],
    external_actions: 0,
  };
};
