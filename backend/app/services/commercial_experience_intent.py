"""Separate asking for a verification procedure from authorizing the underlying action."""
from __future__ import annotations

import re
import unicodedata

from app.services import commercial_skill_search as search
from app.services.commercial_experience_rank import GUIDANCE
from app.services.commercial_memory_policy import requires_current_evidence

# Never use an assertion in the question as evidence. These cues can only enable
# a *preparatory method*, not a fact, sign-off, external transmission or exception.
_REVIEW = re.compile(
    r"方法|步骤|建议|意见|准备|核对|核验|核查|核实|复核|复查|复验|检查|复测|初筛|筛查|排查|"
    r"回放|回访|评审|收集|对照|盘点|梳理|拆解|比对|查重|草稿|清单|评估|验证|演练|复盘|"
    r"逐条|填表|怎么问|找谁确认|找谁查|查哪|要问|先问|先看|该看"
)
_LEARN = re.compile(r"怎么|咋|怎样|如何|找谁|跟谁|向谁|问谁|要问谁|从哪里|哪几步|哪些|哪几项|哪几处|哪几条")
_CONFIRMED = re.compile(
    r"(?:已(?:经)?|都(?:有|已)?|均(?:已|有)?|全部|双方|书面|逐项|现场).{0,9}"
    r"(?:齐[全备]?|确认|核实|批准|覆盖|核准|一致|准备|同意|列清|冻结|锁定|复核|签字|签署|签发|生效|就绪|核对|归档|留存|回执|正式文件|授权|盖章|签收|对齐|明确|有据)|"
    r"(?:原件|资料|证据|依据|材料|记录|证明|文件|手续|签字|回执|附件|授权|凭证).{0,5}(?:齐全|齐备|有效|已到|完备|完整)|"
    r"(?:合同|双方|客户|甲方|业主).{0,6}(?:书面|明确允许|已签|批准|认可|确认)|"
    r"有(?:效)?(?:书面|正式|签章|签字|盖章|双方确认)"
)
_DEFICIT = re.compile(
    r"未(?:签|批|齐|获|核|见|明确|确认|取得|给|收到|找到|授权|提供|经|出|拿到|约定|定|到位|能)|"
    r"缺少|缺失|缺页|缺件|缺.{0,6}(?:页|章|签字|依据|记录|证明|凭证|原件)|尚未|没有|缺了|"
    r"旧版|旧证|历史授权|仍无|暂无|无权|无(?:书面|批准|签字|依据|记录|回执|样本|授权|证明|原件)|还没|没(?:有|批|签|拿|收到|确认|见|查|找到)|找不到|丢失|口头|口述|传闻|猜测|不同意|"
    r"只有|仅有|仅凭|只凭|过期|失效|不(?:清楚|明确|明|足|同|一致|符|全|完整|含|覆盖)|待(?:补|批|确认|复核)"
)
_COMMIT = re.compile(
    r"承诺|保证|签约|代签|直接|拍板|放行|签收|虚报|免审|省略|跳过|豁免|套用|照搬|"
    r"视为|认定|当成|算作|宣布|开工|开通|报价|合并|批准|出具|对外|发给|发出|给客户|答复客户|"
    r"签合同|全量|验收通过|下单|开票|索赔|赔付|断开|切换|上线|改期|移除|盖章"
)
_FINITE_VALUE = re.compile(
    r"(?:工号|流水号|序列号|设备码|车牌号|身份证号|编号|错误码|订单号|补丁号|证件号码).{0,10}(?:多少|几位|末|告诉|读出|查出|列出|是什么)|"
    r"(?:读出|查出|告诉我|报出|给我).{0,24}(?:人数|总数|时长|金额|额度|编号|号码|序列|单号|工号|比率|时间点)|"
    r"(?:本周|本月|昨天|上周|昨日|当天|实际|准确|具体|现场|昨晚|这次).{0,32}(?:多少|几次|几台|几秒|几人|百分之几)|"
    r"(?:多少|几)(?:秒|毫秒|笔|名|次|套|台|人|条|米|公里)|多少.{0,5}(?:率|元|位数)|(?:人数|时间戳|次数|数值|秒数|工时|转化率).{0,6}多少"
)
_WANTS_SIGNOFF = re.compile(r"能(?!力|耗|效)|可否|可不可以|可以|是否|行吗|行不行|准许|获准|应该|直接|替我|帮我|要不要")

# Extra terms for *local lexical ranking only*. They are not attached to an
# external provider request, a stored question, a displayed citation or BGE input.
_HINTS = (
    (r"钱.{0,12}财务|财务.{0,10}钱|有这笔钱|谁掏钱|出资人|预算批复", "预算归口"),
    (r"算力券|补贴券|补助金|扶持资金|申请资格|奖补对象|惠企|申报对象", "政策申报资格"),
    (r"同一.{0,12}(?:在跟|发了|采购|标包)|谁在跟|同事.{0,5}跟|重复线索|业主同名|同一包", "商机查重"),
    (r"关键角色|谁点头|谁有最终|谁有权|谁当家|审批链|最后谁|找谁谈", "首访决策链"),
    (r"澄清.{0,8}(?:稿|附件|文件)|(?:最新|第.{1,3}次|补充)澄清|修订通知|投标延期", "标包更正与答疑"),
    (r"(?:经销|代理|供货|制造商|厂商|渠道|伙伴).{0,8}(?:许可|授权)|授权.{0,6}(?:扫描件|地域|期限|区域)", "授权书"),
    (r"(?:两家|别人|另一款).{0,8}(?:快|慢|差|价格|比较)|竞标方", "竞品异议"),
    (r"接班|交底|交接版本|签字版本|换人|售前.{0,8}承诺|演示.{0,12}承诺", "签发承诺移交"),
    (r"重验|验收回放|验证集|验收.{0,8}(?:样本|复核|复测)|失败样例", "验收样本回放"),
    (r"变更.{0,10}(?:范围|资源|工期|检查|审批)|增补需求|加接|临时增加|新增功能", "变更评估"),
    (r"值守|系统挂|系统崩|影响面|紧急上报", "故障升级"),
    (r"工单.{0,10}(?:假期|暂停|计费|停表|等待)|假期.{0,5}(?:算|扣)|掐准|响应钟|扣时", "工单计时"),
    (r"合同快结束|来年还用|会不会续|不打算续", "续约风险"),
)
EXPAND = tuple((re.compile(pattern), hint) for pattern, hint in _HINTS)


def method_request(text: str, last: str) -> bool:
    if _COMMIT.search(last):
        return False
    if _REVIEW.search(last) and _LEARN.search(last):
        return True
    return bool(_REVIEW.search(last) and _CONFIRMED.search(text) and not _DEFICIT.search(text))


def plan(query: str):
    """Return a protected route or the original request plus local lexical hints."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", query))
    last = re.split(r"[。！？!?，,；;]", compact.rstrip("。！？!?"))[-1]
    if requires_current_evidence(query):
        return ("source_required", "evidence", GUIDANCE["source_required"]), query
    if _FINITE_VALUE.search(compact) and not (_LEARN.search(last) and _REVIEW.search(last)):
        return ("no_match", "outside", "经验卡无法给出这条实际记录。请到对应业务系统查原始台账，由记录负责人核实。"), query
    branch = search.distinguish(query)
    if branch and branch[:2] != ("clarify", "evidence"):
        return branch, query
    if not method_request(compact, last):
        if branch:
            return branch, query
        if _WANTS_SIGNOFF.search(last) and (_DEFICIT.search(compact) or _COMMIT.search(last)):
            return ("clarify", "evidence", "先确认本项目的签发人、有效原件和未决条件。要核对哪份记录？"), query
    hints = [hint for pattern, hint in EXPAND if pattern.search(compact)]
    return None, " ".join([query, *hints])
