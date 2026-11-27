"use client";

import { useRef, useState } from "react";
import { CommercialIcon, CommercialIconName } from "../icons";
import { DealTab, DealWorkspace } from "./deal-workspace";
import "./r4.css";
import { WorkList, type Followup } from "./work-list";
import { VisitRecord } from "./visit-record";

type Page = "today" | "radar" | "deal" | "knowledge" | "review";
type KnowledgeTab = "library" | "council" | "memory";
const names: Record<Page, string> = { today: "今日推进", radar: "机会雷达", deal: "商机作战室", knowledge: "知识与智囊", review: "审阅中心" };
const evidence: Record<string, { title: string; source: string; date: string; quote: string; limit: string }> = {
  notice: { title: "采购需求摘要", source: "E-01 · 合成采购需求 · 第 2 节", date: "2026-11-01 · 修订 1", quote: "拟建设企业知识与服务协同平台，首期覆盖设备服务知识检索与工单辅助。供应方应明确数据接入范围、权限隔离和试点验收方法。", limit: "本样例没有确认预算、评分细则或投标资格，不可据此判断具备可投条件。" },
  interview: { title: "首次需求访谈", source: "E-02 · 合成访谈纪要 · 第 3 段", date: "2026-11-02 · 修订 1", quote: "服务工程师经常需要跨系统查找故障案例。知识管理员与 IT 负责人应共同确认资料授权、更新责任和可提供的接口。", limit: "这是演示访谈。痛点尚未量化，不能直接计算 ROI 或确认预算。" },
  amendment: { title: "采购更正说明", source: "E-03 · 合成更正公告 · 截止条款", date: "2026-11-02 · 修订 2", quote: "澄川制造平台试点采购的澄清截止调整为 2026 年 11 月 10 日 17:00（北京时间）。投标截止仍待采购方正式确认。", limit: "更正仅适用于澄清截止。不能将它当成投标截止或沿用其他项目的日期。" },
  capability: { title: "能力目录与适用边界", source: "E-04 · 合成团队能力目录 · 知识服务条目", date: "2026-10-30 · 修订 3", quote: "可提供文档接入、带来源的检索问答和权限方案设计。客户现有系统适配、数据质量与服务级别须单独评估。", limit: "仅用于设计演示，未证明本公司或伙伴实际具备相应资质与交付能力。" },
  acceptance: { title: "验收讨论记录", source: "E-05 · 合成验收讨论 · 待确认草稿", date: "2026-11-02 · 修订 1", quote: "拟由业务方提供脱敏样本，按正确性、可追溯性、越权拒绝及人工接管逐项确认验收方法。并发与响应时间需结合部署资源测定。", limit: "没有已承诺的性能阈值、验收通过记录或合同约定。" },
  service: { title: "服务回访演练", source: "E-06 · 合成服务阶段支线 · 回访记录", date: "2026-11-02 · 演练支线", quote: "新入库资料未进入当前检索索引。拟核对更新责任、索引任务回执与权限同步，再判断是使用问题还是配置问题。", limit: "服务页面是同一案例的后续阶段演练，不表示当前商机已签约、已交付或发生真实故障。" },
};
const signals = [
  { id: "notice", type: "招采", title: "澄川制造启动知识与服务平台需求征集", body: "与企业知识、服务数字化相关；资格与预算仍待补证。", date: "11 月 01 日", tag: "适合先澄清", owner: "澄川制造", next: "核对原始采购文件，确认采购主体与参与条件。" },
  { id: "amendment", type: "更正", title: "澄川制造更新采购澄清截止", body: "仅变更澄清截止，不自动修改投标时间。", date: "11 月 02 日", tag: "优先核对", owner: "澄川制造", next: "由负责人核对更正关联关系，再确认新的澄清安排。" },
  { id: "policy", type: "政策", title: "某市发布制造业数字化改造申报指引", body: "申报主体与适用条件待核；政策支持不代表采购预算。", date: "11 月 02 日", tag: "研究线索", owner: "合成政策来源", next: "先检查地域、行业、主体与申报条件，再判断客户是否适用。" },
];

export function R4Preview() {
  const [page, setPage] = useState<Page>("today");
  const [dealTab, setDealTab] = useState<DealTab>("overview");
  const [knowledgeTab, setKnowledgeTab] = useState<KnowledgeTab>("library");
  const [queued, setQueued] = useState<string[]>([]);
  const [done, setDone] = useState<string[]>([]);
  const [toast, setToast] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("全部");
  const [selected, setSelected] = useState("notice");
  const [evidenceId, setEvidenceId] = useState("notice");
  const [review, setReview] = useState("待审阅");
  const [reviewNote, setReviewNote] = useState("");
  const [memoryScope, setMemoryScope] = useState("团队经验");
  const [memoryNeedsReview, setMemoryNeedsReview] = useState(false);
  const [researchOnly, setResearchOnly] = useState<string[]>([]);
  const [followups, setFollowups] = useState<Followup[]>([]);
  const dialog = useRef<HTMLDialogElement>(null);
  const evidenceTrigger = useRef<HTMLElement | null>(null);
  function notify(message: string) { setToast(message); }
  function navigate(target: Page, tab?: DealTab) {
    setPage(target); if (tab) setDealTab(tab); setToast("");
    requestAnimationFrame(() => document.getElementById("r4-content")?.focus({ preventScroll: true }));
  }
  function queueAction(id: string) {
    setQueued(old => old.includes(id) ? old : [...old, id]);
    notify("已加入本页今日队列；刷新后恢复演示数据。");
  }
  function onEvidence(id: string) {
    evidenceTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setEvidenceId(id); dialog.current?.showModal();
  }
  const currentEvidence = evidence[evidenceId] ?? { title: "政策适用条件摘录", source: "E-07 · 合成政策 · 申报条件", date: "2026-11-02 · 修订 1", quote: "申报单位应符合属地、行业和项目条件，具体支持范围以正式文件及主管部门解释为准。", limit: "当前为合成条文；未确认客户符合条件，未确认补助额度或获批可能性。" };
  const visibleSignals = signals.filter(item => (filter === "全部" || item.type === filter) && (item.title + item.body).includes(query));
  const activeSignal = visibleSignals.find(item => item.id === selected) ?? visibleSignals[0];
  const nav: [Page, CommercialIconName, string][] = [["today", "today", "今日推进"], ["radar", "radar", "机会雷达"], ["deal", "business", "商机作战室"], ["knowledge", "memory", "知识与智囊"], ["review", "review", "审阅中心"]];

  return <div className="r4-app">
    <a className="r4-skip" href="#r4-content">跳到主要内容</a>
    <aside className="r4-sidebar">
      <a href="/commercial/preview/r5" className="r4-brand"><span><CommercialIcon name="radar" size={24} /></span>Anti-FOMO<span className="r4-brand-dot" /></a>

      <div className="r4-space"><span className="r4-avatar">A</span><div><strong>商业化团队</strong><small>AI 行业 · 企业数字化</small></div><span className="r4-badge">演示</span></div>
      <p className="r4-nav-label">工作空间</p>
      <nav aria-label="R4 工作空间">{nav.map(([id, icon, name]) => <button key={id} aria-current={page === id ? "page" : undefined} className={page === id ? "active" : ""} onClick={() => navigate(id)}><CommercialIcon name={icon} /><span>{name}</span>{id === "review" && review === "待审阅" && <small>1</small>}</button>)}</nav>
      <div className="r4-shortcuts"><p className="r4-nav-label">按角色开始</p>{([["coach", "people", "销售 / 售前新人"], ["bid", "review", "投标策略与节奏"], ["delivery", "business", "交付与验收"], ["service", "runs", "服务与复盘"]] as [DealTab, CommercialIconName, string][]).map(([tab, icon, title]) => <button key={tab} onClick={() => navigate("deal", tab)}><CommercialIcon name={icon} size={16} />{title}<CommercialIcon name="chevron" size={12} /></button>)}</div>
      <div className="r4-sidebar-bottom"><a href="/commercial/preview">查看团队工作台示例 <span>↗</span></a><div className="r4-person"><span className="r4-avatar">林</span><span><strong>林晓 · 演示成员</strong><small>销售与售前协作视角</small></span></div></div>
    </aside>
    <div className="r4-main">
      <header className="r4-topbar"><div><span>工作空间</span><CommercialIcon name="chevron" size={12} /><strong>{names[page]}</strong></div><span className="r4-top-status"><i />示例工作区</span></header>
      <div className="r4-preview-note"><span><strong>示例数据</strong> · 仅保留本次操作，刷新后重置。</span><button onClick={() => window.location.reload()}>重置演示</button></div>
      <main id="r4-content" tabIndex={-1} className="r4-content">
        {page === "today" && <WorkList
          queued={queued} followups={followups} done={done}
          onToggle={id => setDone(previous => previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id])}
          open={tab => navigate("deal", tab)} evidence={onEvidence}
        />}

        {page === "radar" && <>
          <div className="r4-page-title"><div><h1>机会雷达</h1><p>采购公告、采购更正和政策文件</p></div><span className="r4-badge">3 条合成信号</span></div>
          <div className="r4-radar-layout"><section className="r4-card r4-signal-list"><label className="r4-search"><CommercialIcon name="search" /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="搜索客户、项目或政策" aria-label="搜索雷达" /></label><div className="r4-filter" aria-label="信号类型">{["全部", "招采", "更正", "政策"].map(t => <button key={t} aria-pressed={filter === t} onClick={() => setFilter(t)}>{t}</button>)}</div>{visibleSignals.map(item => <button className={activeSignal?.id === item.id ? "r4-signal selected" : "r4-signal"} key={item.id} onClick={() => setSelected(item.id)}><span className="r4-row"><span className={"r4-badge " + (item.type === "更正" ? "amber" : "")}>{item.type}</span><small>{item.date}</small></span><strong>{item.title}</strong><p>{item.body}</p><span className="r4-signal-footer">{item.owner}<span>{researchOnly.includes(item.id) ? "本页 · 仅研究" : item.tag} →</span></span></button>)}{!visibleSignals.length && <div className="r4-empty"><h3>没有匹配信号</h3><p>可以换一个关键词，或清除当前筛选。</p><button className="r4-btn" onClick={() => { setQuery(""); setFilter("全部"); }}>清除筛选</button></div>}</section>
          {activeSignal ? <article className="r4-card r4-signal-detail"><div className="r4-row"><span className="r4-badge blue">{activeSignal.type} · 待人工判断</span><span className="r4-muted">合成来源</span></div><h2>{activeSignal.title}</h2><p>{activeSignal.body}</p><div className="r4-grid-3 r4-facts"><div><small>相关客户</small><strong>{activeSignal.owner}</strong></div><div><small>原始发布时间</small><strong>2026 年 {activeSignal.date}</strong></div><div><small>预算 / 资格</small><strong>待补证</strong></div></div><div className="r4-note amber"><strong>现在可以做什么</strong><p>{activeSignal.next}</p></div><h3 className="r4-spaced">原文与证据</h3><blockquote>{(evidence[activeSignal.id] ?? { quote: "申报单位应符合属地、行业和项目条件；当前信息不足以确认客户适用。" }).quote}</blockquote><button className="r4-text-button" onClick={() => onEvidence(activeSignal.id)}>查看来源修订与适用边界 →</button><div className="r4-divider" /><h3>关联项目</h3><p>{activeSignal.id === "policy" ? "尚未确认适用客户" : "澄川制造 · 企业知识与服务协同平台"}</p><div className="r4-row"><button className="r4-btn primary" disabled={activeSignal.id === "policy"} onClick={() => navigate("deal", "bid")}>查看关联商机 <CommercialIcon name="arrow" size={16} /></button><button className="r4-btn" onClick={() => { setResearchOnly(old => old.includes(activeSignal.id) ? old : [...old, activeSignal.id]); notify("已标记为仅研究。"); }}>{researchOnly.includes(activeSignal.id) ? "本页已标记仅研究" : "标记仅研究"}</button></div></article> : <div className="r4-empty r4-card"><h2>暂无可显示的详情</h2><p>清除筛选后选择一条信号。</p></div>}</div>
        </>}

        <section hidden={page !== "deal"} aria-label="商机作战室内容">
          <div className="r4-page-title r4-deal-title"><div><p className="r4-eyebrow">CC-2026-001</p><h1>澄川制造<span className="r4-badge green">需求发现</span></h1><p>企业知识与服务协同平台 · 销售 林晓 / 售前 周宁</p></div><button className="r4-btn" onClick={() => onEvidence("interview")}><CommercialIcon name="review" size={16} />查看项目依据</button></div>
          <div className="r4-deal-context"><span><strong>下一步</strong> 与业务、IT 共同确认需求与数据条件</span><span><strong>未确认</strong> 预算 · 资格 · 投标截止</span></div>
          <div hidden={dealTab !== "coach"} className="r5-visit-section">
            <VisitRecord onSave={task => {
              setFollowups(previous => [...previous, task]);
              notify("已保存本次拜访记录，可在跟进事项中查看下一步。");
            }} />
          </div>
          <DealWorkspace tab={dealTab} onTab={setDealTab} notify={notify} onEvidence={onEvidence} queueAction={queueAction} queued={queued} />
        </section>

        {page === "knowledge" && <>
          <div className="r4-page-title"><div><h1>项目资料</h1><p>澄川制造 · 企业知识与服务协同平台</p></div></div>
          <div className="r4-tabs" aria-label="知识模块">{([["library", "知识与竞品"], ["council", "项目智囊团"], ["memory", "上下文与经验"]] as [KnowledgeTab, string][]).map(([id, label]) => <button key={id} aria-pressed={knowledgeTab === id} onClick={() => setKnowledgeTab(id)}>{label}</button>)}</div>
          {knowledgeTab === "library" && <><div className="r4-note"><strong>当前围绕 · 澄川制造 / 知识与服务协同</strong><p>按客户问题检索案例、能力与替代路线；下面是设计演示的三类相关资产。</p></div><div className="r4-grid-3 r4-spaced">{[
            ["01", "业务发现问题库", "先明确服务工程师查找资料的时间、失败后果和现行流程。", "推荐用途 · 首次拜访", "interview"],
            ["02", "方案与能力边界", "先评估流程优化、检索问答和工单自动化，按数据与接口条件做选择。", "推荐用途 · 方案澄清", "capability"],
            ["03", "竞品与替代方案", "比较客户自建、现有系统扩展与外部服务；不把候选厂商当成已入围竞对。", "推荐用途 · 差异化准备", "notice"],
          ].map(([n, title, body, use, id]) => <article className="r4-card" key={n}><h2>{title}</h2><p>{body}</p><span className="r4-badge">{use}</span><div className="r4-divider" /><button className="r4-text-button" onClick={() => onEvidence(id)}>查看适用条件与来源 →</button></article>)}</div><section className="r4-card r4-spaced"><h2>方案比较</h2><div className="r4-table-wrap" tabIndex={0} role="region" aria-label="可横向滚动的数据表"><table className="r4-table"><thead><tr><th>比较维度</th><th>我方 / 伙伴方案</th><th>替代路径</th><th>待验证</th></tr></thead><tbody><tr><td>知识更新</td><td>明确资料、索引与维护责任</td><td>先整理现有知识库</td><td>更新频率与人工成本</td></tr><tr><td>权限与接口</td><td>按客户系统做适配评估</td><td>现有服务系统扩展</td><td>接口授权和部署限制</td></tr><tr><td>业务价值</td><td>按同一组样本验证收益</td><td>人工流程优化 / 检索</td><td>真实基线与验收方法</td></tr></tbody></table></div></section></>}
          {knowledgeTab === "council" && <><div className="r4-note amber"><strong>评审议题 · 是否启动试点</strong><p>本次评审采用示例意见，待项目负责人决定。</p></div><div className="r4-grid-3 r4-spaced">{[["销售视角", "先确认业务发起人与下一次会议", "有痛点线索，但预算与决策链尚不明确。"], ["售前视角", "先验证数据与接口，再冻结 POC", "检索问答可作为候选；流程优化也应保留。"], ["交付视角", "先明确范围与验收责任", "不要将性能假设写成客户承诺。"]].map(([role, conclusion, reason]) => <article className="r4-card" key={role}><span className="r4-badge blue">{role}</span><h2>{conclusion}</h2><p>{reason}</p><button className="r4-text-button" onClick={() => onEvidence(role === "交付视角" ? "acceptance" : "interview")}>依据与反证 →</button></article>)}</div><div className="r4-card r4-spaced"><h2>待决事项 · 数据授权与试点范围</h2><p>下一次拜访核实业务基线、资料授权与 IT 参与；条件满足后，由项目负责人决定是否进入 POC。</p><button className="r4-btn primary" onClick={() => navigate("review")}>进入人工审阅 <CommercialIcon name="arrow" size={16} /></button></div></>}
          {knowledgeTab === "memory" && <><div className="r4-filter">{["团队经验", "我的上下文"].map(t => <button key={t} aria-pressed={memoryScope === t} onClick={() => setMemoryScope(t)}>{t}</button>)}</div><div className="r4-grid-2"><article className="r4-card"><span className="r4-badge">{memoryScope === "团队经验" ? (memoryNeedsReview ? "本页已标记 · 待复核" : "团队可见 · 合成已审阅样例") : "仅个人可见 · 合成样例"}</span><h2>{memoryScope === "团队经验" ? "知识服务试点交接清单" : "个人工作偏好与待办约束"}</h2><p>{memoryScope === "团队经验" ? "适用条件：知识服务试点。接口权限、内容更新责任与业务验收应在 POC 前共同确认。案例不能替代本项目验证。" : "演示偏好：拜访前优先准备三条发现问题，会议后整理下一步。个人正文不自动进入团队报告。"}</p><div className="r4-divider" /><button className="r4-btn" onClick={() => { if (memoryScope === "团队经验") setMemoryNeedsReview(true); notify(memoryScope === "团队经验" ? "已在本页标记为待复核；没有调用或删除外部记忆。" : "个人上下文仅自己可见；如需共享，需创建脱敏候选并重新审阅。"); }}>{memoryScope === "团队经验" ? "标记需要复核" : "查看共享边界"}</button></article><article className="r4-card"><h2>MemOS / Memmy 接入设计</h2><div className="r4-memory-row"><strong>MemOS</strong><span className="r4-badge">本预览未连接</span><p>团队项目经验的可选存储与检索，继承来源权限、有效期与撤回状态。</p></div><div className="r4-memory-row"><strong>Memmy</strong><span className="r4-badge">本预览未连接</span><p>个人跨会话工作上下文；默认不复制个人正文到共享项目。</p></div><p className="r4-muted"></p></article></div></>}
        </>}

        {page === "review" && <>
          <div className="r4-page-title"><div><h1>审阅记录</h1><p>会前策略简报 · 版本 1 · 内部准备</p></div><span className={"r4-badge " + (review === "待审阅" ? "amber" : "blue")}>{review}</span></div>
          <div className="r4-grid-2"><section className="r4-card"><div className="r4-panel-head"><h2>澄川制造 · 会前策略简报</h2><span className="r4-badge">仅内部准备</span></div><div className="r4-review-line"><span className="r4-badge green">来源陈述</span><p>客户希望改善跨系统资料查找与服务协同。</p><button className="r4-text-button" onClick={() => onEvidence("interview")}>E-02 查看依据</button></div><div className="r4-review-line"><span className="r4-badge blue">分析建议</span><p>先访谈业务与 IT，再决定 POC 范围；保留非 AI 流程改进路线。</p></div><div className="r4-review-line"><span className="r4-badge amber">尚未确认</span><p>预算、采购资格、资料授权、接口可用性和性能指标。</p></div><div className="r4-note amber">未确认项不可转写为客户承诺；内部接受也不代表允许对外发送。</div></section><section className="r4-card"><h2>记录审阅意见</h2><p>当前为本页交互演示，审阅记录不写入真实后端。</p><label className="r4-form-label">意见或需要补充的证据<textarea value={reviewNote} onChange={event => setReviewNote(event.target.value)} placeholder="例如：补齐 IT 联系人与资料授权范围后，再确认 POC。" rows={5} /></label><div className="r4-row"><button className="r4-btn primary" onClick={() => { setReview("本页已接受 · 内部准备"); notify("已记录本页内部用途意见；未批准对客发送。"); }}>接受用于内部准备</button><button className="r4-btn" disabled={!reviewNote.trim()} onClick={() => { setReview("本页已退回"); notify("已记录退回理由，真实草稿未改变。"); }}>退回补证</button></div><p className="r4-muted r4-spaced">退回时请写明缺少的材料。</p></section></div>
        </>}

      </main>
    </div>
    {toast && <div className="r4-toast" role="status"><CommercialIcon name="check" /><span>{toast}</span><button aria-label="关闭操作提示" onClick={() => setToast("")}>×</button></div>}
    <dialog ref={dialog} onClose={() => evidenceTrigger.current?.focus()} onKeyDown={event => {
      if (event.key !== "Tab") return;
      const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input, textarea, [tabindex="0"]')).filter(node => node.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (!first) { event.preventDefault(); return; }
      if (event.shiftKey && (document.activeElement === first || !event.currentTarget.contains(document.activeElement))) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && (document.activeElement === last || !event.currentTarget.contains(document.activeElement))) { event.preventDefault(); first.focus(); }
    }} className="r4-evidence" aria-labelledby="r4-evidence-title"><div className="r4-panel-head"><button className="r4-btn small" onClick={() => dialog.current?.close()} aria-label="关闭证据">关闭 ×</button></div><h2 id="r4-evidence-title">{currentEvidence.title}</h2><p>{currentEvidence.source}</p><span className="r4-badge">{currentEvidence.date}</span><blockquote>{currentEvidence.quote}</blockquote><div className="r4-note amber"><strong>适用边界</strong><p>{currentEvidence.limit}</p></div><p className="r4-muted r4-spaced">来源定位、时间与未知项一起传递；不把报告摘录当作独立核验证据。</p></dialog>
  </div>;
}
