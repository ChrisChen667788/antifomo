import type { BidSummary } from "./r7-radar";

export function gapFor(bid: BidSummary) {
  return (
    bid.rows.find((row) => row.state === "failed") ??
    bid.rows.find((row) => row.state === "gap")
  );
}
export function statusFor(bid: BidSummary) {
  if (bid.terminated) return { label: "已终止", tone: "neutral" };
  if (bid.deadline_status === "ended")
    return { label: "采购已结束", tone: "neutral" };
  if (bid.decision_current && bid.decision?.data.outcome === "decline")
    return { label: "不参与", tone: "neutral" };
  if (bid.recommendation_current)
    return { label: "已推荐参与", tone: "success" };
  const gap = gapFor(bid);
  if (gap?.state === "failed") return { label: "资格不满足", tone: "warning" };
  if (gap || bid.blockers.length) return { label: "待补证", tone: "warning" };
  if (bid.decision_current && bid.decision?.data.outcome === "hold")
    return { label: "暂缓决定", tone: "neutral" };
  return { label: "待决策", tone: "neutral" };
}
export function packageName(bid: BidSummary) {
  return bid.package_key.includes("包")
    ? bid.package_key
    : bid.package_key + " 包";
}
