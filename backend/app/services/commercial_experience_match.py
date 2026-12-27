"""Local task evidence from visible, reviewed procedures only.

There are no card identifiers, corpus lookups, embeddings or user caches here.
A lookup finds a business object and independent work cues. Stop conditions,
counterexamples and outputs can veto, but must not positively select a card.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from app.services.commercial_experience_rank import terms
from app.services import commercial_experience_facets as facets
from app.services.commercial_skill_view import skill_fields


@dataclass(frozen=True)
class Topic:
    label: str
    anchor: re.Pattern
    operation: re.Pattern
    question: str


def topic(label, anchor, operation, question):
    return Topic(label, re.compile(anchor, re.I), re.compile(operation, re.I), question)


TOPICS = (
    topic("线索归属", r"查重|撞单|重复|报备|同[名客]|信用代码|客户名称|法人|主体|分公司|子公司|总公司|别名|简称|归属|并单|合并|认领|商机|线索|老客|机会|项目号|立项号|执照|采购包|法人|校区|分院|同一|同事|跟过|旧单|分支|客户名|一张证",
          r"归属|冲突|合并|并单|认领|登记|报[备过]|谁.{0,4}跟|在跟|重复|冲突|归谁|区分|一[件笔单家]|两[个笔条家]|同一|相同|新增|新建|标[段包]|不同|编号|撞|重叠|跟进|归[属谁我你自他]|归到|算一|询价|串[户单到在]|分开|分[单配]|相似|差.{0,4}字|重招|挂在|再报|抢单|拆分|重开|另立",
          "采购主体、项目编号和标包是否都相同？"),
    topic("首访与预算", r"首访|初访|拜访|决策|预算|立项|经费|拨款|谁.{0,3}批|归口|资金|钱|出资|审批人|拍板|签字权|采购意向|采购计划|决策链|负责人|牵头|走访|访谈|买单",
          r"谁|哪里|哪[位个边]|问|访谈|意向|立项|口径|确认|审批|批复|敲定|拍板|落实|到[位账]|来源|经费|资金|决策|进度|预算|负责|找|部门|流程|区分|判断",
          "业务发起人、预算归口人和最终审批人分别是谁？"),
    topic("政策申报", r"政策|申报|补贴|专项资金|算力券|奖补|补助|补贴券|扶持",
          r"资格|主体|申报|申领|申请|范围|条件|达标|企业|行业|地区|门槛|对象|注册",
          "本期政策覆盖哪个地区、主体和申报窗口？"),
    topic("授权与资质", r"原厂|制造商|厂商|代理商|经销|渠道|供应商|供货商|厂家|生产商|授权书|授权函|代理权|授权证明|资质|授权文件|投标授权|授权.{0,6}标包|证书|投标函|代理函|经销权|授权期|资质函",
          r"授权|证明|资质|盖章|章|许可|期限|有效|过期|失效|签章|原件|补办|缺|补齐|核验|核实|投标|型号|地区|区域|省份|范围|标包|项目名|适用|沿用|失效|作废|开标|续[期办]|补[交齐签发换]|包[一二三四五六七八九十0-9]|[可准能]投",
          "授权的主体、型号、标包、地域和有效期都覆盖本次投标吗？"),
    topic("应答与技术证据", r"应答|响应表|技术响应|技术偏差|偏差表|偏离|参数|标书|招标|技术要求|技术条款|标包|答疑|澄清|补遗|采购要求|更正|规格|检测|技术指标|投标文件|响应文件|招采|实测|评分项|逐项",
          r"达标|满足|应答|逐[条项]|检测|参数|修订|更正|条款|偏离|答疑|补遗|响应|证明|填|写|标注|列|报告|支撑|引用|不[符足]|缺|差|对应|对照|核对|依据|页码|版本|修[改订]|截止|标包",
          "每项要求对应哪一版补遗、哪条原句和哪页有效证明？"),
    topic("竞品比较", r"竞品|友商|同类产品|竞对|同行|对手|竞争方|别家",
          r"对照|测试|优劣|落后|价格|口径|性能|报价|质疑|差距|对比|比较|异议|领先",
          "两侧数据来自同一工作负载、口径和环境吗？"),
    topic("交付范围与变更", r"移交|交接|交底|交付|口头|合同附件|实施|承诺|变更|会签|签发|已签|新增|追加|范围外|多做|边界|售前|方案|演示|答应|签约|工期|排期|改需求|人[天日]|接手|会签|临时增?|额外|签过|变动|改造|追加|签署|签字版",
          r"范围|承诺|边界|附件|签[发字约]|移交|接手|接收|交接|例外|责任|排期|工期|新增|多[做接加]|变更|口头|约定|工时|人[天日]|实施|合同|确认|落地|写入|会签|负责|评估|版本|核对|承接|范围外|答应|追加|多[了加]|改造|扩容|人力|上线日期|签过|接手|交期|部署|留档|工时|成本",
          "签发范围、责任人和例外项能回到哪份生效附件？"),
    topic("验收与复测", r"复[测验]|回放|样本|验收|基线|用例|重[测验跑]|重来|再跑|重做|数据集|压测|峰值|均值|测试集|抽验|复现|评测|脚本|测试环境",
          r"验收|复[验测现]|原始|失败|重[测验跑]|再[跑测验]|保留|冻结|留[痕存]|复盘|基线|环境|版本|样本|记录|还原|更换|换|条件|结果|清单|单位|口径|指标|均值|峰值|对比|对照|变化|比较|相同|一致|不同|备份|上次|对齐|对得上|毫秒|分钟|吞吐|分位|均值|基准|波动|统计|差异",
          "复测样本、脚本、环境版本和指标单位能否与首测逐一对上？"),
    topic("服务计时", r"sla|工单|报修|报障|首响|响应|起算|日历|时限|停表|服务合同|计时|超时|超期|暂停|节假日|工作日|服务等级|恢复时间|客服|晚回|处理时长|违约|服务时间|故障|响应钟|工作时间|答复时间|逾期|时钟|限时|维护协议",
          r"时[限长间]|分钟|小时|几点|多久|回复|恢复|暂停|响应|开始|计入|剔除|计时|起算|停表|超[时期]|等待|扣|算|合同|条款|日历|假期|节假|周末|工作日|约定|证据|记录|报修|受理",
          "本单的服务日历、起算事件、暂停和恢复凭据分别是什么？"),
    topic("维护与回退", r"停机|停服|停业务|中断|断[网开]|窗口|检修|维保|维护|保养|运维|打补丁|割接|回退|回滚|灰度|回切|升级|切换|上线|停一|发布|停运|重启|停产|热更|维护期|倒换|检修单|检修批复|变更窗口",
          r"安排|约|申请|计划|时[间段]|审批|批准|窗口|授权|确认|通知|允许|同意|许可|中断|停|批复|回[退切滚]|备份|预案|倒回|步骤|准备|核对|检查|能否|还原|切换|前提|时长|点头|批文|重启|回切|退回|还原|风险|割接|重做|谁签|谁批|批件|批示|回老|切回",
          "当前维护批件覆盖哪个区间，谁能下达回退决定？"),
    topic("续约与干预", r"续约|续签|续费|流失|到期|续购|合同期满|不续",
          r"风险|客户|用量|销售|反馈|遗留|工单|提醒|投诉|服务|通知|复盘|回访",
          "销售是否已确认通知安排和仍需干预的问题？"),
    topic("故障升级", r"故障|宕机|值班|崩溃|告警|事故|二线|不可用|报错|打不开|卡死",
          r"升级|日志|复盘|影响|排查|求援|转交|应急|通报|收集|首报|上报|通知|处理",
          "影响范围、最近一次变更和升级联系人是否核实？"),
)


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def profile(query: str) -> dict[str, int]:
    """Two non-overlapping signals required, capped to avoid vote stuffing."""
    text = normalize(facets.expand(query))
    result = {}
    for group in TOPICS:
        objects = list(group.anchor.finditer(text))
        if not objects:
            continue
        actions = list(group.operation.finditer(text))
        if not actions:
            continue
        if (objects[0].end() > actions[-1].start() and actions[0].end() > objects[-1].start()):
            continue
        result[group.label] = (
            min(3, len({m[0] for m in objects})) * 2
            + min(3, len({m[0] for m in actions}))
        )
    return result


@dataclass(frozen=True)
class Evidence:
    topic: str
    section: str
    question: str
    tokens: tuple[str, ...]
    markers: tuple[str, ...]
    role_match: str


# Match only affirmative steps. The original stop rules remain independently binding.
_NEGATIVE = re.compile(r"^(?:不应|禁止|不能|不得|不可|无需|切勿|严禁|无权|不把|不要|未获)")
_GENERIC = set("项目 公司 客户 时间 是否 记录 需要 要求 原件 如何 怎么 负责人 申请 交付 服务 文件 处理 确认 核对".split())


def support(row):
    fields = skill_fields(row.kind, row.content)
    if fields == {}:
        return "", ""
    body = fields["steps"] if fields else row.content
    clauses = (s.strip() for s in re.split(r"[，。；;\n]", body))
    positive = " ".join(s for s in clauses if s and not _NEGATIVE.search(s))
    return (fields["applies"] if fields else ""), positive


def recommend(query, rows, original_order, *, focus=None, role=None):
    """Reorder or recover only methods with affirmative task evidence.

    The original lexical rank breaks close ties, but cannot admit a card on
    the basis of a warning or a provider identifier. Only abstract reasons
    derived from the visible method are returned.
    """
    wanted = profile(query)
    active = [t for t in TOPICS if t.label in wanted and (not focus or t.label == focus)]
    if not active:
        return [], {}
    words = terms(normalize(query)) - _GENERIC
    previous = {row.id: n for n, row in enumerate(original_order)}
    ranked, reasons = [], {}
    for row in rows:
        if row.kind != "procedure" or getattr(row, "audience", "project") != "project":
            continue
        title, body = support(row)
        if not body:
            continue
        literal = normalize(title + "。" + body)
        combined = facets.expand(literal, focus=focus)
        matches = []
        for t in active:
            if not t.anchor.search(combined) or facets.conflicting(t.label, literal):
                continue
            objects = list(t.anchor.finditer(combined))
            actions = list(t.operation.finditer(combined))
            if not actions or (
                objects[0].end() > actions[-1].start() and actions[0].end() > objects[-1].start()
            ):
                continue
            weight = min(3, len({m[0] for m in objects})) + min(3, len({m[0] for m in actions}))
            matches.append((3 * wanted[t.label] + weight + 3 * bool(t.anchor.search(title)), t))
        if not matches:
            continue
        score, topic_hit = max(matches, key=lambda p: p[0])
        # Never quote an identifier or user-supplied value as the reason.
        shared = sorted(w for w in words.intersection(terms(literal))
                        if re.fullmatch(r"[\u3400-\u9fff]{2}", w) and
                        (topic_hit.anchor.search(w) or topic_hit.operation.search(w)))
        score += min(5, len(shared)) * 2
        section = "适用情形与步骤" if title and topic_hit.anchor.search(title) else "办理步骤" if title else "方法正文"
        fields = skill_fields(row.kind, row.content) if title else None
        roles = set(re.findall(r"销售|售前|交付|服务", fields["role"])) if fields else set()
        role_match = ("unknown" if not roles or not role else "same" if role in roles else "cross")
        reasons[row.id] = Evidence(topic_hit.label, section, topic_hit.question, tuple(shared[:3]),
                                   facets.markers(topic_hit.label), role_match)
        ranked.append(((-score, role_match != "same", previous.get(row.id, len(previous)), str(row.id)), row))
    ranked.sort(key=lambda pair: pair[0])
    return [r for _, r in ranked], reasons


def combine(ordered, dense):
    """Reciprocal-rank fusion inside the eligible evidence pool only.

    A single offline BGE result has already passed the worker's cosine and
    gap tests. A weak vote can swap the first pair, not promote rank three or
    lower. A vote of 0.025 / 61 lies between (1/61 - 1/62) and (1/61 - 1/63).
    """
    if dense is None or not any(r.id == dense for r in ordered):
        return ordered
    def score(pair):
        rank, row = pair
        return 1 / (60 + rank) + (0.025 / 61 if row.id == dense else 0)
    return [row for _, row in sorted(enumerate(ordered, 1), key=score, reverse=True)]
