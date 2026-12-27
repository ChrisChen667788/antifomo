import {
  caseStates,
  type ServiceCase,
} from "@/lib/api/commercial-service-cases";

// The native API orders events chronologically. Old wait events (pre-target)
// default to the customer in commercial_service_clocks. A summary without a
// wait event is insufficient to infer a party or a contractual pause.
export function activeWait(data: ServiceCase["data"]) {
  if (data.state !== "waiting") return;
  for (let idx = (data.events?.length ?? 0) - 1; idx >= 0; idx--) {
    const event = data.events[idx];
    if (event.action === "wait") return event;
    if (["resume", "resolve", "verify", "reopen"].includes(event.action))
      return;
  }
}
export function serviceState(data: ServiceCase["data"]) {
  if (data.state !== "waiting") return caseStates[data.state] ?? "状态待核";
  const event = activeWait(data);
  if (event?.wait_target === "internal") return "等待内部协作";
  if (event && (!event.wait_target || event.wait_target === "customer"))
    return "等待客户";
  return "等待对象待核";
}
export function pausedForCustomer(
  data: ServiceCase["data"],
  clocks: ServiceCase["clocks"],
) {
  if (
    !data.contract ||
    data.state !== "waiting" ||
    clocks.pending_review ||
    activeWait(data)?.wait_target === "internal"
  )
    return false;
  if (clocks.paused != null) return clocks.paused;
  const rule = data.contract_terms?.pause_rule;
  return (
    serviceState(data) === "等待客户" &&
    data.pause_while_waiting &&
    (!rule || rule === "contract")
  );
}
