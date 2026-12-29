// Trusted commercial API deliberately ignores the legacy localStorage API-base override.
const COMMERCIAL_API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");

export type SpaceRole = "viewer" | "reviewer" | "editor" | "owner";
export interface CommercialSpace { space_id: string; name: string; role: SpaceRole }
export interface CommercialMe { user_id: string; persona: string; spaces: CommercialSpace[] }
export interface DomainProfile { key: string; name: string; keywords: string[]; negative_examples: string[]; routes: string[] }
export interface OrganizationProfile {
  name: string; domains: DomainProfile[]; industries: string[]; regions: string[];
  capability_scope: string[]; hardware_policy: "research" | "partner" | "in_scope" | "out_of_scope";
  priority_weights: Record<"value" | "timing" | "feasibility" | "fit" | "path", number>;
  data_mode: "synthetic" | "authorized";
  memory_policy?: { memmy_enabled: boolean; memos_enabled: boolean; team_promotion_enabled: boolean };
}
export interface ProfileRecord { space_id: string; revision: number; profile: OrganizationProfile | null; status?: string }
export interface CommercialDraft { id: string; space_id: string; owner_id: string; title: string; kind: string; revision: number; content: Record<string, unknown>; content_digest: string; status: string }
export type ReviewPurpose = "internal" | "customer_facing" | "experience_promotion";
export interface CommercialReview { id: string; space_id: string; draft_id: string; title: string; draft_revision: number; content_digest: string; purpose: ReviewPurpose; status: string; decision: string; effective: boolean; reviewer_id: string; reason: string; external_action_authorized: boolean }
export interface CommercialRun { id: string; space_id: string; actor_id: string; workflow_key: string; status: string; revision: number; error_code?: string | null; stages: unknown[]; tool_calls: unknown[]; budget_minor_units: number; spent_minor_units: number; reserved_minor_units: number; max_tool_calls: number; tool_calls_used: number; created_at?: string; external_write_supported: boolean }
export interface Membership { user_id: string; role: SpaceRole; name?: string }
export interface LoginResult { access_token: string; token_type: string; expires_at: string }
export interface ReviewDecisionInput { expected_revision: number; expected_digest: string; decision: "approved" | "changes_requested" | "rejected"; reason: string }
export interface CommercialApi {
  login(username: string, password: string): Promise<LoginResult>;
  me(token: string): Promise<CommercialMe>;
  logout(token: string): Promise<void>;
  profile(token: string, space: string): Promise<ProfileRecord>;
  saveProfile(token: string, payload: { space_id: string; expected_revision: number; idempotency_key: string; profile: OrganizationProfile }): Promise<ProfileRecord>;
  drafts(token: string, space: string): Promise<CommercialDraft[]>;
  draft(token: string, id: string): Promise<CommercialDraft>;
  createDraft(token: string, payload: { space_id: string; title: string; kind: string; content: Record<string, unknown>; idempotency_key: string }): Promise<CommercialDraft>;
  updateDraft(token: string, id: string, payload: { expected_revision: number; content: Record<string, unknown> }): Promise<CommercialDraft>;
  reviews(token: string, space: string): Promise<CommercialReview[]>;
  requestReview(token: string, payload: { draft_id: string; expected_revision: number; purpose: ReviewPurpose; comment: string }): Promise<CommercialReview>;
  reviewExperience?(token: string, id: string): Promise<import("./commercial-memory").ExperienceReview>;
  decideReview(token: string, id: string, payload: ReviewDecisionInput): Promise<CommercialReview>;
  members(token: string, space: string): Promise<{ space_id: string; members: Membership[] }>;
  setMember(token: string, space: string, user: string, role: Exclude<SpaceRole, "owner">): Promise<Membership>;
  deleteMember(token: string, space: string, user: string): Promise<void>;
  runs(token: string, space: string): Promise<CommercialRun[]>;
  cancelRun(token: string, id: string, reason: string): Promise<CommercialRun>;
}

export class CommercialApiError extends Error {
  constructor(readonly status: number, readonly detail: unknown) {
    super(`Commercial API request failed (${status})`);
    this.name = "CommercialApiError";
  }
  get code(): string {
    const detail = this.detail;
    return typeof detail === "object" && detail !== null && "code" in detail && typeof detail.code === "string"
      ? detail.code : "";
  }
}

export async function commercialResponse(path: string, token?: string, init: RequestInit = {}): Promise<Response> {
  const extra: Record<string, string> = {};
  // Only these two authenticated endpoints forward an ephemeral provider key.
  // Never let a caller replace the team bearer token through init.headers.
  const key = init.headers && new Headers(init.headers).get("X-Slides-Api-Key");
  if (key) {
    const target = new URL(`${COMMERCIAL_API_BASE}${path}`, globalThis.location?.origin);
    if (!/^\/api\/commercial\/opportunities\/[a-f0-9-]{36}\/review-lab\/slides\/(probe|plan)$/i.test(path) ||
        !token || target.username || target.password || target.search || target.hash || init.method !== "POST" ||
        (target.protocol !== "https:" && !(target.protocol === "http:" &&
          ["localhost", "127.0.0.1", "[::1]"].includes(target.hostname)))) {
      throw new CommercialApiError(400, { code: "slides_insecure_endpoint" });
    }
    extra["X-Slides-Api-Key"] = key;
  }
  const response = await fetch(`${COMMERCIAL_API_BASE}${path}`, {
    ...init,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers: { "Content-Type": "application/json", ...extra, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (!response.ok) {
    let detail: unknown = null;
    try { detail = (await response.json()).detail; } catch { /* Do not render an arbitrary proxy response. */ }
    throw new CommercialApiError(response.status, detail);
  }
  return response;
}
async function request<T>(path: string, token?: string, init: RequestInit = {}): Promise<T> {
  const response = await commercialResponse(path, token, init);
  if (response.status === 204) return undefined as T;
  return await response.json() as T;
}
export const commercialRequest = request;
const body = (method: string, value: unknown): RequestInit => ({ method, body: JSON.stringify(value) });
const id = encodeURIComponent;
export async function readCommercialPages<T extends { id: string }>(path: string, token: string, space: string, pageSize: number): Promise<T[]> {
  const firstPage = `${path}?space_id=${id(space)}&limit=${pageSize}`;
  const items: T[] = [];
  let after = "";
  for (;;) {
    const page = await commercialRequest<T[]>(after ? `${firstPage}&after=${id(after)}` : firstPage, token);
    const last = page.at(-1)?.id;
    if (last && last === after) throw new Error("分页游标未更新，请刷新后重试");
    items.push(...page);
    if (page.length < pageSize || !last) return items;
    after = last;
  }
}

export const commercialApi: CommercialApi = {
  login: (username, password) => request("/api/commercial/auth/login", undefined, body("POST", { username, password })),
  me: (token) => request("/api/me", token),
  logout: (token) => request("/api/commercial/auth/logout", token, { method: "POST" }),
  profile: (token, space) => request(`/api/organization/profile?space_id=${id(space)}`, token),
  saveProfile: (token, value) => request("/api/organization/profile", token, body("PUT", value)),
  drafts: (token, space) => readCommercialPages<CommercialDraft>("/api/commercial/drafts", token, space, 100),
  draft: (token, key) => request(`/api/commercial/drafts/${id(key)}`, token),
  createDraft: (token, value) => request("/api/commercial/drafts", token, body("POST", value)),
  updateDraft: (token, key, value) => request(`/api/commercial/drafts/${id(key)}`, token, body("PUT", value)),
  reviews: (token, space) => readCommercialPages<CommercialReview>("/api/reviews", token, space, 100),
  requestReview: (token, value) => request("/api/reviews", token, body("POST", value)),
  reviewExperience: (token, key) => request(`/api/reviews/${id(key)}/experience`, token),
  decideReview: (token, key, value) => request(`/api/reviews/${id(key)}/decision`, token, body("POST", value)),
  members: (token, space) => request(`/api/commercial/spaces/${id(space)}/members`, token),
  setMember: (token, space, user, role) => request(`/api/commercial/spaces/${id(space)}/members/${id(user)}`, token, body("PUT", { role })),
  deleteMember: (token, space, user) => request(`/api/commercial/spaces/${id(space)}/members/${id(user)}`, token, { method: "DELETE" }),
  runs: (token, space) => request(`/api/commercial/runs?space_id=${id(space)}`, token),
  cancelRun: (token, key, reason) => request(`/api/commercial/runs/${id(key)}/cancel`, token, body("POST", { reason })),
};

export function commercialErrorMessage(error: unknown): string {
  if (error instanceof CommercialApiError) {
    const code = error.code;
    const messages: Record<string, string> = {
      commercial_page_expired: "查询范围已变化，请重新读取首页。",
      bid_gap_changed: "这个子项已有判断、分派或标包定位有变。请刷新后复核。",
      bid_gap_deadline: "请设置晚于当前时间、早于本包截标的补证期限。",
      bid_proof_required: "完全满足须选择独立、已核验的能力证明。",
      bid_supplier_proof_required: "请选择能证明供应商能力的独立材料。",
      bid_team_proof_required: "请选择已授权用于当前项目或团队的证明。",
      bid_qualification_proof_required: "请选择已核验的资质证明。",
      bid_proof_stale: "这份证明需要重新复核，请载入最新的已审核证明。",
      bid_obligation_required: "原句含硬性条件，请选择必选。",
      bid_clause_quote: "请从当前子项对应的采购原句中选择验收原句。",
      bid_reply_revision_changed: "采购方已发布新修订，请重新查找并选取有效答复。",
      bid_reply_quote: "请核对所选答疑段落，并填写其中的答复原句。",
      bid_retire_quote: "请引用本标包更正中明确取消这项要求的原句。",
      bid_revision_changed: "标包或响应稿已有更新，请核对最新版本后重新提交。",
      bid_correction_obsolete_text: "所选内容是更正前的条款。请选择对应标包更正后的原文。",
      bid_correction_date_required: "原文已给出新的时点，请填写对应的北京时间。",
      bid_correction_date_ambiguous: "所选条款里无法确定唯一的新时点。请定位对应标包和期限的更正原文。",
      bid_correction_date_mismatch: "填写的时间与更正原文不一致，请核对新时点和时区。",
      source_access_denied: "资料来源的阅读权限已变化，已关闭相关内容。",
      commercial_space_access_denied: "当前账号已无权读取这个空间。",
      commercial_space_role_insufficient: "当前空间角色无法执行此操作。",
      commercial_service_pack_source_revoked: "移交包的附件阅读权限已撤回，该包已隐藏。请联系来源负责人核对授权。",
      preview_external_action_disabled: "当前预览仅演示此步骤，未执行真实操作。请在已配置的工作空间中完成；预览中的修改仅保留到刷新前。",
      source_kind_change_requires_new_registration: "来源类型不能直接变更，请另行登记来源。",
      source_not_active: "来源尚未启用或已暂停，请先核对来源配置。",
      source_paused_or_changed: "来源已暂停或配置已变化，本次任务没有继续执行。",
      source_domain_not_approved: "网址不在该来源已批准的域名范围内，请核对来源配置。",
      unsafe_source_url: "来源网址不符合允许的公开网址规则。",
      credential_bearing_url_forbidden: "网址不能包含账号、密码或令牌，请使用服务端凭据配置。",
      watchlist_disabled_or_changed: "订阅已暂停或发生变化，本次任务不再继续。",
      handoff_target_not_authorized: "所选成员当前无权读取此来源，请选择有权处理的成员。",
      memory_provider_not_enabled: "外部记忆提供者尚未启用或缺少对应授权，本地记录仍可使用。",
      provider_processing_not_authorized: "提供者处理尚未获授权，未执行发布。",
      memory_reconciliation_required: "远端结果不明确，禁止直接重试；请先完成服务端对账。",
      memory_not_approved_or_source_revoked: "经验尚未有效批准，或其来源/访问权限已失效，请重新核查。",
      memory_already_expired: "经验失效时间已到，请核对有效期。",
      stale_memory_review: "经验审阅已失效或不匹配当前版本，请重新核对内容及用途。",
      memory_authorization_changed: "当前记忆授权已发生变化，本次外部操作已停止。",
      memory_provider_binding_changed: "记忆提供者绑定已变化，请先由管理员核实当前连接。",
    };
    if (messages[code]) return messages[code];
    if (error.status === 401) return "登录已失效，请重新登录。";
    if (error.status === 403) return "当前权限不足或已被撤销。请刷新空间权限；本次操作没有完成。";
    if (error.status === 409) return "内容已被修改，或审阅已失效。请重新载入最新版本后再操作；本地输入尚未覆盖。";
    if (error.status === 422) return "填写内容不符合要求，请检查必填项、编号和权重。";
    if (error.status === 404) return "记录不存在或当前服务不可用，请刷新后确认。";
    if (error.status === 413) return "内容过大，请缩小本次草稿范围。";
  }
  return "请求未完成，当前结果尚未确认。请检查连接后重试。";
}
