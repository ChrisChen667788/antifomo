"use client";

import { useState } from "react";

export type DealTab = "overview" | "coach" | "bid" | "delivery" | "service";
type Props = {
  tab: DealTab;
  onTab: (tab: DealTab) => void;
  notify: (message: string) => void;
  onEvidence: (id: string) => void;
  queueAction: (id: string) => void;
  queued: string[];
};

const tabs: { id: DealTab; label: string; caption: string }[] = [
  { id: "overview", label: "商机总览", caption: "判断与行动" },
  { id: "coach", label: "新人作战手册", caption: "会问 · 会讲 · 会跟" },
  { id: "bid", label: "投标策略", caption: "资格与竞争" },
  { id: "delivery", label: "交付与验收", caption: "承诺到结果" },
  { id: "service", label: "服务与复盘", caption: "问题到经验" },
];

const cards: { no: string; title: string; detail: string; output: string; tab: DealTab; label: string }[] = [
  { no: "01", title: "甲方建联", detail: "先联系业务负责人，再联合信息中心确认采购路径。", output: "三类干系人 · 建联问题", tab: "coach", label: "查看拜访顺序" },
  { no: "02", title: "差异化方案", detail: "围绕知识可信、流程嵌入与责任边界形成可验证差异。", output: "价值主张 · 反证与验证", tab: "bid", label: "查看差异化打法" },
  { no: "03", title: "入场时钟与投标节奏", detail: "先补齐资格与附件，再按最新更正公告倒排推进。", output: "更正记录 · T+5 / 10 / 15", tab: "bid", label: "查看投标节奏" },
  { no: "04", title: "新人拜访顺序", detail: "把要问谁、怎么问、带什么、达到什么结果说清楚。", output: "三步拜访 · 会前准备", tab: "coach", label: "打开新人手册" },
  { no: "05", title: "生态牵线", detail: "已有集成商可作为接口协同候选，关系与资质需核实。", output: "伙伴角色 · 边界与缺口", tab: "delivery", label: "查看协同责任" },
  { no: "06", title: "两周推进作战", detail: "将发现问题、方案验证、资格补证落实到人和日期。", output: "负责人 · 完成标准", tab: "overview", label: "查看两周行动" },
];

const visits = {
  sales: [
    { title: "先找业务发起人", person: "售后服务负责人", goal: "确认值得解决的问题，而非先演示功能", questions: ["最近一个月，哪些工单最依赖资深同事？", "现在从接单到找到可用答案，具体要经过哪些人？", "如果只能先改善一个环节，您会选哪一个？"], material: "一页业务问题清单、现状流程草图", done: "拿到一个具体业务样例、现状基线和下一位联系人", warning: "不承诺效率提升比例；先确认统计口径。" },
    { title: "再与信息中心对齐", person: "信息化负责人 + 数据管理员", goal: "确认数据、接口、权限与部署约束", questions: ["知识文档由谁维护，哪些内容允许用于试点？", "现有工单系统可提供哪些接口？", "试点需要经过哪些安全与数据授权审批？"], material: "数据清单、系统接口表、权限边界示意", done: "明确样本负责人、接口核实人和授权待办", warning: "有文档不等于已有使用授权，有接口不等于已获接入许可。" },
    { title: "最后共同约定推进路径", person: "业务发起人 + 采购 / 项目负责人", goal: "确认价值验证与采购节奏", questions: ["谁来判断试点是否值得继续？", "预算、采购方式和下一次决策节点分别是什么？", "我们能否在同一份验收草案上确认分工？"], material: "试点范围、验收草案、两周计划", done: "形成双方可复核的下一步、负责人和时间", warning: "预算与决策权未确认时保留未知，不写成客户承诺。" },
  ],
  presales: [
    { title: "先还原真实工作流", person: "一线服务专员 + 业务负责人", goal: "把泛泛的“知识问答”拆成输入、决策和输出", questions: ["请用一张真实脱敏工单走一遍处理过程。", "什么时候必须升级给专家，错误答案会造成什么影响？", "答案需要引用哪些原文，哪些内容会过期？"], material: "流程泳道草图、输入输出样例、异常清单", done: "固定一个端到端场景和需要人工接管的环节", warning: "先明确流程改造是否足够，再选择 RAG、Agent 或其他路线。" },
    { title: "再验证数据与技术边界", person: "架构师 + 系统与安全负责人", goal: "确认可交付条件及必要依赖", questions: ["文档版本、租户权限和更新频率如何管理？", "工单读写接口是否有测试环境、限流与审计？", "并发、时延、数据量和网络约束如何测量？"], material: "接口责任矩阵、数据抽样表、部署草图", done: "记录待核接口、授权范围和基准测量方法", warning: "演示环境结果不能直接当生产容量承诺。" },
    { title: "最后冻结验证与验收口径", person: "业务验收人 + 交付负责人", goal: "让方案可验证、可交接", questions: ["哪些样例必须正确引用，哪些必须拒答或升级？", "谁提供金标，谁复核，如何处理有争议的样本？", "上线范围、回退条件和服务边界是什么？"], material: "POC 计划、金标样本清单、验收与回退草案", done: "明确样本、测试方法、责任人及待确认阈值", warning: "阈值是待协商建议，未经确认不生成已接受承诺。" },
  ],
};

export function DealWorkspace({ tab, onTab, notify, onEvidence, queueAction, queued }: Props) {
  const [role, setRole] = useState<"sales" | "presales">("sales");
  const [prepared, setPrepared] = useState<string[]>(["source"]);
  const [revisionOpen, setRevisionOpen] = useState(false);
  const [changeOpen, setChangeOpen] = useState(false);
  const [change, setChange] = useState("");
  const [changes, setChanges] = useState<string[]>([]);
  const [reflection, setReflection] = useState("");
  const [reflectionSaved, setReflectionSaved] = useState(false);
  const [twoWeekOpen, setTwoWeekOpen] = useState(true);

  function addAction(id: string) {
    if (queued.includes(id)) { notify("这项行动已在今日工作中，可从今日工作继续查看。"); return; }
    queueAction(id);
  }

  const queueButton = (id: string, label = "加入今日工作") => <button type="button" className="r4-btn primary" onClick={() => addAction(id)}>{queued.includes(id) ? "已加入今日工作 ✓" : label}</button>;

  return <div className="r4-stack">
    <nav className="r4-tabs r4-deal-tabs" aria-label="商机工作阶段">{tabs.map((item) => <button type="button" key={item.id} className={tab === item.id ? "active" : ""} aria-current={tab === item.id ? "page" : undefined} onClick={() => onTab(item.id)}><span>{item.label}</span></button>)}</nav>

    {tab === "overview" && <>
      <div className="r4-grid-3"><section className="r4-card r4-metric"><p className="r4-eyebrow">客户价值</p><h3>服务知识可复用</h3><p className="r4-muted">减少跨部门找资料与反复询问专家；具体收益待基线采样。</p><button type="button" className="r4-btn small" onClick={() => onEvidence("interview")}>查看访谈依据</button></section><section className="r4-card r4-metric"><p className="r4-eyebrow">推进判断</p><h3>值得继续发现</h3><p className="r4-muted">业务痛点有线索，预算、接口授权与采购资格尚未确认。</p><span className="r4-badge amber">3 项关键待补证</span></section><section className="r4-card r4-metric"><p className="r4-eyebrow">当前最优先</p><h3>完成首次业务访谈</h3><p className="r4-muted">问清业务样例、现状流程与决策参与人。</p>{queueButton("meeting-prep", "安排会前准备")}</section></div>
      <section><div className="r4-panel-head"><div><h2>项目行动卡</h2></div></div><div className="r4-card-grid">{cards.map((card) => <article className="r4-card" key={card.no}><div className="r4-row"><span className="r4-card-number">{card.no}</span><h3>{card.title}</h3></div><p>{card.detail}</p><p className="r4-muted">{card.output}</p><button type="button" className="r4-btn small" onClick={() => { if (card.no === "06") { setTwoWeekOpen(true); document.getElementById("r4-two-week")?.scrollIntoView({ behavior: "smooth", block: "center" }); } else onTab(card.tab); }}>{card.label} →</button></article>)}</div></section>
      <section className="r4-card" id="r4-two-week"><div className="r4-panel-head"><div><h3>两周推进作战</h3></div><button type="button" className="r4-btn small" aria-expanded={twoWeekOpen} onClick={() => setTwoWeekOpen(!twoWeekOpen)}>{twoWeekOpen ? "收起计划" : "展开计划"}</button></div>{twoWeekOpen && <div className="r4-table-scroll" tabIndex={0} role="region" aria-label="可横向滚动的数据表"><table className="r4-table"><thead><tr><th>阶段</th><th>推进动作</th><th>负责人</th><th>完成标准</th></tr></thead><tbody><tr><td>D1–D3</td><td>访谈业务负责人，收集脱敏工单</td><td>林晓 · 销售</td><td>确认问题、样例、下一位联系人</td></tr><tr><td>D4–D7</td><td>核实接口权限与采购附件</td><td>周宁 · 售前</td><td>形成依赖与资格缺口清单</td></tr><tr><td>D8–D10</td><td>比较流程优化与 AI 方案</td><td>销售 + 售前</td><td>记录候选路线和反证</td></tr><tr><td>D11–D14</td><td>评审 POC 范围及验收草案</td><td>售前 + 交付</td><td>明确范围、责任与待确认阈值</td></tr></tbody></table></div>}<p className="r4-muted">相对日程是建议；由负责人结合真实公告和客户安排确认后再落具体日期。</p></section>
    </>}

    {tab === "coach" && <>
      <section className="r4-card"><div className="r4-panel-head"><div><h2>拜访准备</h2><p className="r4-muted">按参会角色查看提问清单与所需材料。</p></div><div className="r4-tabs" aria-label="新人辅导角色"><button type="button" className={role === "sales" ? "active" : ""} aria-pressed={role === "sales"} onClick={() => setRole("sales")}>销售新人</button><button type="button" className={role === "presales" ? "active" : ""} aria-pressed={role === "presales"} onClick={() => setRole("presales")}>售前新人</button></div></div><div className="r4-note"><strong>本次目标</strong><p>{role === "sales" ? "拿到一个真实业务问题、一个可验证样例和一个明确的下一步。" : "把业务诉求拆成可验证场景，明确数据、接口、权限和验收依赖。"}</p></div></section>
      <div className="r4-grid-2 r4-coach-layout"><section className="r4-card"><div className="r4-panel-head"><h3>{role === "sales" ? "新人拜访顺序" : "售前发现与验证顺序"}</h3><span className="r4-badge blue">3 步推进</span></div><div className="r4-timeline">{visits[role].map((visit, index) => <details key={role + visit.title} className="r4-step" open={index === 0}><summary><span className="r4-step-number">0{index + 1}</span><span><strong>{visit.title}</strong><small>{visit.person} · {visit.goal}</small></span></summary><div className="r4-step-body"><p className="r4-eyebrow">可以这样问</p><ol>{visit.questions.map((question) => <li key={question}>{question}</li>)}</ol><dl className="r4-definition-list"><div><dt>带什么</dt><dd>{visit.material}</dd></div><div><dt>做到什么</dt><dd>{visit.done}</dd></div></dl><p className="r4-note amber">{visit.warning}</p></div></details>)}</div></section><aside className="r4-stack"><section className="r4-card"><div className="r4-panel-head"><h3>会前准备清单</h3><span className="r4-badge">{prepared.length} / 4</span></div><div className="r4-checklist">{[{ id: "source", label: "读过采购原文与更正记录", sub: "不要只读 AI 摘要" }, { id: "people", label: "确认访谈对象与角色", sub: "业务发起人 / 信息中心 / 采购" }, { id: "questions", label: "准备 3 个发现问题", sub: "结合客户场景，避免泛泛问需求" }, { id: "exit", label: "写好本次沟通完成标准", sub: "一个样例、一个待办、一位负责人" }].map((item) => <label key={item.id}><input type="checkbox" checked={prepared.includes(item.id)} onChange={() => setPrepared((old) => old.includes(item.id) ? old.filter((id) => id !== item.id) : [...old, item.id])} /><span><strong>{item.label}</strong><small>{item.sub}</small></span></label>)}</div>{queueButton("meeting-prep")}<p className="r4-muted">勾选只保留在本次预览中；加入后可回今日工作查看。</p></section><section className="r4-card"><h3>这份建议基于什么？</h3><p>采购公告显示服务知识协同诉求；访谈片段提示跨部门查找资料问题。预算和决策权仍未知。</p><button type="button" className="r4-btn small" onClick={() => onEvidence("interview")}>打开依据与待补证 →</button></section><section className="r4-card"><h3>遇到异议时</h3><details className="r4-step"><summary>“我们已经有知识库，为什么还需要做？”</summary><p>先问现有知识库在哪个流程里被使用、谁维护、失败时如何处理，再用真实工单比较检索、引用和协同成本。</p><p className="r4-muted">若现有工具足够，优先提出流程或治理改进，不强推 AI。</p></details></section></aside></div>
    </>}

    {tab === "bid" && <>
      <div className="r4-note amber"><strong>当前判断 · 待补证，尚不能确认可投</strong><p>安全资质与同类案例要求未核实；预算口径、附件完整性和供给能力需由负责人确认。</p></div>
      <div className="r4-grid-3"><section className="r4-card r4-metric"><p className="r4-eyebrow">公告状态</p><h3>需求征集 · 线索阶段</h3><p className="r4-muted">采购主体：澄川制造；代理机构未确认。</p><button type="button" className="r4-btn small" onClick={() => onEvidence("notice")}>查原文</button></section><section className="r4-card r4-metric"><p className="r4-eyebrow">澄清截止 · 合成案例</p><h3>11 月 10 日 17:00（北京时间）</h3><p className="r4-muted">来自更正样例，非投标截止。正式投标截止未知。</p><button type="button" className="r4-btn small" aria-expanded={revisionOpen} onClick={() => setRevisionOpen(!revisionOpen)}>更正前后对照 {revisionOpen ? "−" : "+"}</button></section><section className="r4-card r4-metric"><p className="r4-eyebrow">当前下一步</p><h3>核实资格与完整附件</h3><p className="r4-muted">周宁负责整理，林晓确认采购联系人。</p>{queueButton("qualification", "安排资格核查")}</section></div>
      {revisionOpen && <section className="r4-card"><div className="r4-panel-head"><h3>更正记录 · 只更新明确关联字段</h3><button type="button" className="r4-btn small" onClick={() => onEvidence("amendment")}>查看更正依据</button></div><div className="r4-grid-2"><div><p className="r4-eyebrow">旧版 · 已被替代</p><p><s>澄清截止 11 月 8 日 17:00（北京时间）</s></p></div><div><p className="r4-eyebrow">新版 · 待人工复核样例</p><p>澄清截止 11 月 10 日 17:00（北京时间）</p></div></div><p className="r4-muted">正式投标、开标的日期不随此更正自动推断。</p></section>}
      <section className="r4-card"><div className="r4-panel-head"><div><h3>投标资格核查</h3></div><span className="r4-badge amber">未知项不能算满足</span></div><div className="r4-table-scroll" tabIndex={0} role="region" aria-label="可横向滚动的数据表"><table className="r4-table"><thead><tr><th>核查项</th><th>当前判断</th><th>依据 / 缺口</th><th>下一步</th></tr></thead><tbody><tr><td>业务与行业相关性</td><td><span className="r4-badge green">样例有依据</span></td><td>服务知识、跨部门协同</td><td><button type="button" className="r4-btn small" onClick={() => onEvidence("notice")}>查看公告</button></td></tr><tr><td>安全与主体资质</td><td><span className="r4-badge amber">待核实</span></td><td>未取得完整资格附件</td><td>向采购联系人索取附件</td></tr><tr><td>同类业绩要求</td><td><span className="r4-badge amber">待核实</span></td><td>案例数量、金额口径未知</td><td>核对合同与可披露证明</td></tr><tr><td>接口实施与交付能力</td><td><span className="r4-badge amber">需能力评审</span></td><td>集成边界及伙伴职责未批准</td><td><button type="button" className="r4-btn small" onClick={() => onEvidence("capability")}>查看能力缺口</button></td></tr></tbody></table></div></section>
      <div className="r4-grid-2"><section className="r4-card"><h3>项目干系人</h3><div className="r4-stack"><div className="r4-row"><strong>业务发起人</strong><span>工单处理、知识复用、日常采纳</span></div><div className="r4-row"><strong>信息中心</strong><span>权限、接口、安全与维护成本</span></div><div className="r4-row"><strong>采购 / 项目负责人</strong><span>采购流程与条款；决策权待确认</span></div></div><p className="r4-muted">角色图是访谈假设，尚未确认具体决策链。</p></section><section className="r4-card"><h3>方案差异与验证方法</h3><p><strong>建议主张</strong>　把可信知识带进真实服务流程，保留引用、权限与人工升级。</p><p><strong>竞争反证</strong>　现有知识库加流程治理，可能已足够解决问题。</p><p><strong>验证动作</strong>　用同组脱敏工单对比现状与候选路线，记录失败类型与维护投入。</p><span className="r4-badge">未确认任何竞品已入场</span></section></div>
      <section className="r4-card"><h3>入场时钟与投标节奏</h3><div className="r4-grid-3"><div className="r4-step"><strong>T+5 · 补资格</strong><p>核对采购阶段、附件、主体资质和未知条件。</p></div><div className="r4-step"><strong>T+10 · 验差异</strong><p>形成业务价值、竞争反证和小范围验证计划。</p></div><div className="r4-step"><strong>T+15 · 做决策</strong><p>联合销售、售前、交付评审投入与可承诺边界。</p></div></div><p className="r4-muted">T 从负责人确认启动日计算；正式采购期限优先，不能为相对节奏推迟截止。</p></section>
    </>}

    {tab === "delivery" && <>
      <section className="r4-card"><div className="r4-panel-head"><div><h2>试点范围与排除项</h2><p className="r4-muted">让业务目标、方案假设、实施依赖和验收方法随项目一起交接。</p></div><span className="r4-badge amber">交接草案 · 待双方确认</span></div><div className="r4-grid-2"><div><h3>拟纳入试点范围</h3><ul><li>单一服务场景与脱敏知识样本</li><li>带来源引用的辅助检索与人工升级</li><li>经批准的只读工单接口验证</li></ul></div><div><h3>当前排除与未承诺项</h3><ul><li>不默认全量历史数据可用</li><li>不自动写入生产系统或替代人工决策</li><li>容量、时延、节省比例均待测量与确认</li></ul></div></div></section>
      <section className="r4-card"><div className="r4-panel-head"><div><h3>接口、数据与协同责任</h3></div><button type="button" className="r4-btn small" onClick={() => onEvidence("capability")}>查看供给能力依据</button></div><div className="r4-table-scroll" tabIndex={0} role="region" aria-label="可横向滚动的数据表"><table className="r4-table"><thead><tr><th>工作项</th><th>责任角色</th><th>交付输入 / 输出</th><th>当前依赖</th></tr></thead><tbody><tr><td>知识样本与权限</td><td>客户数据管理员</td><td>样本、使用授权、失效规则</td><td><span className="r4-badge amber">待授权</span></td></tr><tr><td>工单只读接口</td><td>客户系统团队 + 集成伙伴候选</td><td>接口文档、测试环境、限流说明</td><td><span className="r4-badge amber">待核实</span></td></tr><tr><td>方案与验证实现</td><td>售前 + 交付负责人</td><td>路线选择、验证结果、限制清单</td><td><span className="r4-badge blue">待范围评审</span></td></tr><tr><td>验收与运维移交</td><td>客户验收人 + 服务负责人</td><td>金标样本、回退条件、运维手册</td><td><span className="r4-badge amber">责任人待确认</span></td></tr></tbody></table></div></section>
      <div className="r4-grid-2"><section className="r4-card"><div className="r4-panel-head"><div><h3>验收清单</h3></div><button type="button" className="r4-btn small" onClick={() => onEvidence("acceptance")}>验收草案依据</button></div><div className="r4-stack"><div><strong>业务效果</strong><p>以同组工单记录查找步骤、人工处理与升级原因；基线和目标待双方确认。</p></div><div><strong>质量与安全</strong><p>核对来源引用、过期内容、越权查询和无法回答时的拒答 / 人工升级。</p></div><div><strong>性能与运维</strong><p>按数据量、业务并发和网络环境测量时延、失败恢复与可观测性。</p></div></div>{queueButton("poc-scope", "安排范围与验收评审")}</section><section className="r4-card"><div className="r4-panel-head"><div><h3>范围变更</h3></div><button type="button" className="r4-btn small" aria-expanded={changeOpen} onClick={() => setChangeOpen(!changeOpen)}>{changeOpen ? "收起" : "+ 记录变更草案"}</button></div><p className="r4-muted">当前基线 v0.1，尚未批准。新增要求不会覆盖原始方案。</p>{changeOpen && <form className="r4-stack" onSubmit={(event) => { event.preventDefault(); if (!change.trim()) return; setChanges((old) => [...old, change.trim()]); setChange(""); notify("变更草案已记录在本次预览，待评审；未修改交付基线。"); }}><label className="r4-field">变更内容与原因<textarea rows={3} required value={change} onChange={(event) => setChange(event.target.value)} placeholder="例如：增加一个工单系统接口，先评估授权与工期影响" /></label><button className="r4-btn primary" type="submit">保存本地变更草案</button></form>}{changes.length > 0 && <ul>{changes.map((item, index) => <li key={index}>{item} <span className="r4-badge amber">待评审</span></li>)}</ul>}<div className="r4-divider" />{queueButton("handover", "安排交付交接")}</section></div>
    </>}

    {tab === "service" && <>
      <div className="r4-note"><strong>服务阶段视图 · 合成的后续阶段演练</strong><p>用于展示成交后的交接方式，不表示当前商机已经成交、上线或取得客户验收。</p></div>
      <div className="r4-grid-3"><section className="r4-card r4-metric"><p className="r4-eyebrow">回访重点</p><h3>知识更新与采纳</h3><p className="r4-muted">观察一线人员是否实际使用，以及失败时是否顺利升级。</p></section><section className="r4-card r4-metric"><p className="r4-eyebrow">待核问题</p><h3>版本与权限变化</h3><p className="r4-muted">过期答案、资料负责人变更、接口权限调整。</p><button type="button" className="r4-btn small" onClick={() => onEvidence("service")}>看回访记录</button></section><section className="r4-card r4-metric"><p className="r4-eyebrow">下一步</p><h3>销售 × 交付 × 服务复盘</h3><p className="r4-muted">将问题与承诺基线、验收记录关联。</p>{queueButton("service-review", "安排跨团队复盘")}</section></div>
      <div className="r4-grid-2"><section className="r4-card"><h3>回访时间线与变化对照</h3><div className="r4-timeline"><div className="r4-step"><strong>交接日 · 固定基线</strong><p>登记项目范围、验收方法、未关闭问题与服务联系人。</p><span className="r4-badge">场景演练</span></div><div className="r4-step"><strong>首次回访 · 收集真实使用</strong><p>记录典型失败工单、人工升级、资料更新责任；不以登录次数代替业务价值。</p></div><div className="r4-step"><strong>月度复盘 · 比较变化</strong><p>区分新增需求、旧问题未解决、人员变更与内容失效，保留原始记录。</p></div></div></section><section className="r4-card"><div className="r4-panel-head"><div><h3>回访记录</h3></div><span className="r4-badge amber">团队经验候选</span></div><form className="r4-stack" onSubmit={(event) => { event.preventDefault(); if (!reflection.trim()) return; setReflectionSaved(true); notify("复盘草稿已保存在本次预览，尚未审阅或写入团队记忆。"); }}><label className="r4-field">发生了什么、依据是什么、下次怎么做<textarea rows={5} required value={reflection} onChange={(event) => { setReflection(event.target.value); setReflectionSaved(false); }} placeholder="例如：接口变更造成回访中断。补充版本通知负责人，并在交接清单中加入接口健康核查。" /></label><button className="r4-btn primary" type="submit">{reflectionSaved ? "草稿已保存 · 待审阅" : "保存复盘草稿"}</button></form><p className="r4-muted">团队经验需复核、标注适用条件与失效时间；个人上下文不自动共享。</p></section></div>
      <section className="r4-card"><div className="r4-panel-head"><div><h3>续约与增购线索</h3></div><span className="r4-badge">候选信号 ≠ 已确认商机</span></div><div className="r4-grid-3"><div><strong>同类场景出现新部门</strong><p>先核实业务负责人、问题是否相同，以及是否需要独立权限。</p></div><div><strong>现有目标已有验收证据</strong><p>确认价值持续、维护投入与客户评价，再讨论扩展范围。</p></div><div><strong>合同与服务节点临近</strong><p>合同日期未知时不生成确定续约提醒，先补证再交给负责人。</p></div></div></section>
    </>}
  </div>;
}
