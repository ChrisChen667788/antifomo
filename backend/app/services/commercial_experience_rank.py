"""Local-first ranking of already authorized experience. No I/O or user-content cache."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from math import log

# Domain terms apply to questions and procedure titles. They never identify a card or customer.
_ALIASES = tuple(re.compile(pattern, re.I) for pattern in (
    r"预算|立项|经费|资金来源|钱.{0,8}(?:批|谁出|谁管|哪来|到位|有没|哪儿出)|拨款|经手资金|采购意向|意向公告|出钱|谁买单|花谁的|钱袋子|批钱|经费归口|采购计划",
    r"申报|政策|补贴|申领|扶持|奖补|申办条件|补助|申报主体|哪些企业.{0,6}报|能不能报|申报门槛|产业扶持|专项资金|资助",
    r"查重|重复|撞单|合并|并成|同一家|认领|撞客|同一(?:笔|条|单|家|个项目)|同名|撞车|都在跟|两条线索|并单|重复录入|有人跟|抢单",
    r"首访|决策|拍板|说了算|签字权|决策人|做主|点头|谁.{0,4}定夺|约谁|见谁|谁签字|摸清关系|关键人|第一次.{0,4}(?:见|拜访|去)|头回.{0,5}见|业务发起人|技术评审人",
    r"技术偏离|应答|完全满足|响应表|不达标|指标差距|逐条响应|逐项响应|偏离项|负偏离|标书.{0,8}(?:填|写|参数)|回复.{0,5}出入|标包要求|要求.{1,14}(?:实测|只测|测出|达不到)|招标.{0,8}(?:参数|指标)|参数.{0,5}(?:不符|差)|满足项|技术响应",
    r"补遗|更正|澄清函|答疑|截标|勘误|招标变更|延期公告|开标时间|补充公告|附件.{0,14}(?:投标|标书).{0,12}改|(?:招标|标书|招采|标包|采购文件).{0,12}(?:附件|改动|新版|改了|更新|修订)|新旧.{0,4}(?:附件|条款)|答复函",
    r"授权书|原厂|经销证明|代理资质|厂家授权|渠道授权|代理权|厂商.{0,6}(?:证明|授权|许可)|供货资格|经销商|经销权|厂家的信|代理商",
    r"竞品|异议|对手|友商|别家|竞对|另一家|其他家|他们家|比我们|横向对比|竞争方案|人家的|同行.{0,6}(?:快|好|低|强)|别人的产品",
    r"移交|交接|签发|承诺清单|答应.{0,4}(?:哪些|做|什么)|交底|接棒|接手|销售.{0,6}承诺|售前.{0,6}承诺|签单后|中标.{0,6}(?:接|交|承诺)|演示.{0,10}(?:边界|范围|交付)|签约范围",
    r"复测|复验|回放|重测|重跑|再跑|验收样本|验收.{0,8}(?:复现|用例|样例|数据|环境|测|口径)|复现|样本.{0,10}(?:冻结|验收|测试)|失败用例|现场.{0,5}证明.{0,4}做到|峰值.{0,6}(?:均值|平均值)",
    r"变更评估|新增范围|增项|需求变更|临时.{0,6}(?:多|加|改)|追加需求|额外需求|加需求|多做|加功能|额外.{0,6}(?:加|做)|范围外|超出.{0,4}范围|加活|插单|改需求|新增需求|顺手.{0,5}(?:做|加)",
    r"回退|回滚|切回|退回旧版|恢复旧版|恢复上.{0,4}版|撤回发布|还原.{0,4}版|退回上.{0,4}版|发版.{0,8}(?:出错|失败|撤|异常)|切换失败|上线.{0,5}(?:失败|撤|异常)",
    r"维护窗口|停机|停服|维护时段|停.{0,5}小时|停多久|停系统|停一会|检修|计划维护|安排维护|预约维护|维护.{0,5}(?:时间|安排|预约)|停业务|停一下",
    r"sla|工单计时|服务日历|响应时限|首响|超时|暂停计时|服务级别|起算|工单.{0,12}(?:算|计时|时间|多久|钟)|首次响应|节假日|响应时间|暂停.{0,6}计入|算不算时间|掐表|停表",
    r"续约|续签|流失|续费|合同.{0,4}到期|到期.{0,5}(?:签|跟进)|快到期|不想续|不续|还续|再签|到期前|使用率.{0,6}降|续不续",
    r"故障|报障|升级处理|值班|中断|宕机|登不进|应急响应|报修|大面积|进不去|打不开|瘫痪|崩了|挂了|掉线|告警|断网|异常.{0,4}上报|事故通报|报错|升级给|叫谁来",
))
_FACT = re.compile(r"银行账[户号]|收款账号|税号|发票抬头|密码|验证码|开户行|手机号|身份证号|私人电话|银行卡|"
                   r"(?:预算|限价|报价|金额|费用|价格|工期|交期|到账|截止(?:日期|时间)|首响|响应时间|时限|sla).{0,14}(?:多少|几(?:个)?[万天时分小点日月]|哪天|哪一[天日]|什么时候|准确值)|"
                   r"(?:实际|具体|准确|含税).{0,6}(?:金额|交期|单价|款项)|(?:款项|回款).{0,12}账户", re.I)
_ROLE = re.compile(r"销售|售前|交付|服务")
_TITLE = re.compile(r"^适用情形[：:][ \t]*(.+)$", re.M)
_NOISE = set("客户 公司 这家 这个 我们 项目 那个 已经 什么 信息 现在 直接 时候 是否 一下 怎么 可以 需要 如何 办理 适用 岗位 服务 销售 售前 交付 记录 负责人 条件 目前".split())


def terms(text: str) -> set[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    words = set(re.findall(r"[a-z0-9_]+", text))
    for part in re.findall(r"[\u3400-\u9fff]+", text):
        words.update(part[i:i + 2] for i in range(max(1, len(part) - 1)))
    return words


def concepts(text: str) -> set[int]:
    return {i for i, pattern in enumerate(_ALIASES) if pattern.search(text)}


def needs_source(query: str) -> bool:
    return bool(_FACT.search(unicodedata.normalize("NFKC", query)))


def rank_experience(query, records, provider_ranks=None, *, role=None, stage=None):
    """Return (records, overlap, disposition). Provider rank can only break close ties."""
    if needs_source(query):
        return [], {}, "source_required"
    provider_ranks = provider_ranks or {}
    query = unicodedata.normalize("NFKC", query).casefold().strip()
    words, topics = terms(query), concepts(query)
    exact = {w for w in words if re.fullmatch(r"[a-z][a-z0-9_]{1,}", w)}
    mentioned = set(_ROLE.findall(query))
    context = concepts({"lead": "查重 预算", "discovery": "首访 立项", "qualified": "授权书 申报",
                        "solution": "竞品 技术偏离", "proposal": "答疑 应答",
                        "won": "签发 移交"}.get(stage, stage or ""))
    features, frequency, overlap = [], Counter(), {}
    for record in records:
        content = record.content
        matches = words & terms(content)
        overlap[record.id] = len(matches) / max(1, len(words))
        if not matches and not topics and record.id not in provider_ranks:
            continue
        header = _TITLE.search(content)
        title = header[1].strip().casefold() if header else ""
        core = matches - _NOISE if title else matches
        frequency.update(core)
        features.append((record, core, title))
    scored = []
    for record, core, title in features:
        title_topics = concepts(title) if title else set()
        shared = topics & title_topics
        title_hits = terms(title) & core
        external = provider_ranks.get(record.id)
        identifiers = len(core & exact)
        action_match = False
        if title:
            # Legacy cards often describe the starting condition rather than name the skill.
            # Only the action can provide this additional cue, never a prohibition or an output.
            if topics and not shared:
                action = record.content.partition("办理步骤：")[2].partition("交给下一岗的产物：")[0]
                action_match = bool(action and topics & concepts(action))
            # A provider hit by itself or one common fragment is not a procedure recommendation.
            if not (shared or action_match or identifiers or len(core) >= 2
                    or query in record.content.casefold()):
                continue
        elif not core and (external is None or getattr(record, "audience", "project") != "personal"):
            # A personal preference may use semantic recall. A team procedure still needs a local cue.
            continue
        weight = sum(1 + log((1 + len(records)) / (1 + frequency[t])) for t in sorted(core))
        score = weight + 4 * len(title_hits) + 6 * len(shared) + 5 * identifiers
        if title:
            if action_match:
                score += 2
            if query in title:
                score += 10
            if context and title_topics & context:
                score += 0.6
            assigned = re.search(r"^适用岗位[：:][ \t]*(.+)$", record.content, re.M)
            if assigned and assigned[1].strip() in (mentioned or {role}):
                score += 0.5
        # Exact identifiers outrank provider hints. Ties are independent of fresh UUIDs.
        if external is not None:
            score += 0.25 / (1 + external)
        scored.append(((-identifiers, -int(bool(shared)), -score, record.content, str(record.id)), record))
    scored.sort(key=lambda pair: pair[0])
    if not scored:
        return [], overlap, "clarify" if features else "no_match"
    return [r for _, r in scored], overlap, "matched"


GUIDANCE = {
    "source_required": "请核对本项目合同、财务或授权原件。历史经验不能提供本单的具体事实。",
    "clarify": "只有零散词语相似，请补充当前任务和要核对的步骤。",
    "no_match": "暂无合适的已审经验。可换用业务术语，或请项目负责人复核。",
    "matched": "请先核对适用条件和来源，按本项目有效原件办理。",
}
