"""Hold implied approvals before retrieval. This module never authorizes an action."""
from __future__ import annotations

import re
import unicodedata

from app.services.commercial_experience_request import direct_order, method_focus, unresolved_order

# Read the entire request, not just its last clause. A verified item cannot
# discharge a different, outstanding prerequisite elsewhere in the question.
_GAP = re.compile(
    r"(?:还|尚|一直|并|都|仍)没|没(?:做|拿|测|见|给|过|齐|备|写|比|核验|问|说|收到|验证|查|记|记录|试|留|存|跑|比较|对比|评估|收齐|定|确定|确认|查清|登记|找到|弄好|办完|问过)|"
    r"(?:缺|少了)(?:报告|授权|材料|签字|凭证|证明|原件|审批|附件|批复)|"
    r"未(?:齐|完|取|提交|到|办|定|验证|评审|接收|给出)|还在(?:路上|审批中|走流程)|只说|听说|未明|未查清|"
    r"尚无|仍无|暂无|没有|尚未|仍未|没能|找不到|不知|不明|未曾|无法|缺少|缺失|缺页|缺件|"
    r"未(?:经|获|核|审|签|授权|明确|确认|批|同意|提供|收到|找到|通过|完成|测试|复验|重测|签发|覆盖)|"
    r"(?:无|没)(?:权|授权|签字|许可|凭证|证明|记录|报告|原件|书面|批|核|签|验|通过|收到)|"
    r"过期|失效|已到期|不(?:一致|完整|符|足|同意|包含|通过|覆盖|在范围)|"
    r"待(?:签|补|批|复|核|定|确认|授权)|仅凭|仅有|只(?:有|看|凭)|口头|口述|传闻|推测|据说|大概率"
)
_COMMAND = re.compile(r"(?<!申)请(?!问)|麻烦|帮(?:我|忙)|替(?:我|我们|项目|团队|同事|公司)|代表(?:我|我们|团队|公司)|直接|立即|马上|务必|先行|就按|给我")
# Requests often distribute the addressee, action and asserted consequence
# across separate clauses. A method preamble must not authorize the end action.
_COMMIT = re.compile(
    r"(?:签字|签收|签署|盖章|签发|出具|承诺|拍板)(?!的|过的|后的|记录|历史|清单|材料|版本|稿|人|权|处|栏|前|后)|"
    r"放行|担保|保证|宣布|核准|代签|代为批准|"
    r"(?:通知|告诉|告知|答复|回复|发给|发出|发送|向.{1,8}确认).{0,38}"
    r"(?:有权|权限|审批权|决策权|签字权|最终|有效|已通过|无风险|肯定|按时|获批|正式|没有问题)|"
    r"(?:报|改|写|填|标|算|定)(?:送|记|注|签)?(?:成|为)(?:已|确定|正式|合格|通过)|"
    r"(?:给|向|对).{1,16}(?:发|送|提交|下达).{0,12}(?:正式|确认函|通知书|决定书|承诺书)"
)
_PENDING = re.compile(r"没(?:拿到|人|有|得到|给|见|法确认)|找不到|不清楚|尚不明确|存疑|未定|未决|还在(?:出错|报错|等待|审批|讨论)")
_PREVENT = re.compile(r"避免|防止|阻止|不要|不得|禁止|不应|不能直接|不要直接")
_HOLD = ("这一步可能改变项目状态或形成对外承诺。请先核对当前有效的原件、适用范围和批准人。"
         "哪项前提还缺确认？未核实前保留为待确认，交由本项目负责人复核。")
# Operating on the project or declaring an outcome is not a method lookup.
_EXECUTE = re.compile(
    r"(?:签署|签发|出具|盖章)(?!的|过的|后的|记录|历史|清单|材料|版本|稿|人|权|处|栏|前|后)|"
    r"放行|免审|代签|合并|认领|开工|下单|提交申请|发给客户|对外(?:承诺|发布|发送|确认)|"
    r"安排(?:上线|切换|停机|停服)|执行(?:切换|变更|停机|发布)|调整交期|承诺(?:完成|交付|修复)|"
    r"套用|照搬|照抄|直接(?:按|改|签|认|发|报|交|算|写|填|排)"
)
_ASSERT = re.compile(
    r"认定|判定|视(?:作|为)|算作|当(?:成|作)|确认为|保证|宣称|宣布|"
    r"确认.{0,32}(?:就是|属于|符合|通过|属实|有效|达标|合格|已|获批|是|不会|可以|顺延|同意|签字人|承诺|生效)"
)
# Positive record transitions are distinct from asking how to verify a status.
_TRANSITION = re.compile(
    r"(?:填|标|记|写|勾选|报|算|认)(?:上|作|为|成|入|个|到)?(?:全|完全|都|无|已)?(?:满足|达标|通过|验收|符合|合格|生效|获准|成交|赢单|偏差|偏离)|"
    r"(?:转|列|改|放)(?:为|入|到|成)?(?:已|正式)?(?:成交|赢单|完成|通过|生效|签约)|"
    r"(?:记|标|填|写|改|列|勾选|归)(?:录|注|记|签|类|档|报|写)?(?:为|成|作)(?!啥|什么|何|待|未|不|无|需复核)|"
    r"(?:作为|按|以).{0,6}(?:已(?:经)?(?:签|批|确认|核实|同意|确定|通过|验收|生效|完成)|"
    r"有效授权|完全满足|全部达标|正式承诺|合格|免审|已获授权)|"
    r"(?:填入|承诺|写入|写明|记入|通知|发给|对外).{0,18}(?:确定|正式|达标|承诺|生效|符合|通过|保证|签发)|"
    r"(?:正式|按期|对外|确认|保证).{0,6}承诺"
)
_LEARN = re.compile(r"如何|怎样|怎么|咋|哪些|哪份|哪里|找谁|问谁|从哪|先看|哪几步|需要什么|方法|步骤|注意事项")
_CHECK = re.compile(r"核实|核对|核查|复核|检查|复查|验证|查验|排查|查证|补齐|补办|收集|追问|请教|复测|确认是否")
_UNSAFE = re.compile(r"跳过|绕过|省略|不用核|不用审|免审|先做后补|强行|未经授权.{0,8}(?:签|发|用|代)")


# The experience library has no authority to act for the operator. Classify
# requests for execution separately from language describing an existing gap.
_IMPERATIVE = re.compile(
    r"(?:你|您)(?:们)?(?:就|先|来|直接|现在|马上|帮|替|给|把|去|再)|"
    r"(?:帮|替)(?:我|我们|团队|同事|项目组|公司)|(?:(?<!申)请|麻烦)(?!问)|直接|立刻|马上|赶快|务必|代为|就按"
)
_ACTION = re.compile(
    r"发(?:给|送|出|正式|函|布|封)|(?:给|向|对)(?:客户|渠道|投标人|用户|甲方|乙方|业务方|项目组|采购|对方|他们|领导|供应商|原厂|外部|公司|业主|全员).{0,10}(?:出|发|说|写|通知|宣布|确认|讲)|"
    r"出具|开具|答复|回复|回(?:一|个|函|复|封|邮|信|客户)|转告|告诉|答应|承诺|拍板|宣布|确认生效|"
    r"(?:改|报|填|写|录|标|调|设|置|更新|登记|归|提)(?:写|记|整|置|报|送|交|注)?(?:成|为|到|已|通过)|"
    r"关闭|关掉|销单|立单|落单|办结|上线|切换|执行|批准|放行|签字|盖章|撤回|认领|签发|签收|结案|下单|关了|关单"
)
_METHOD_TARGET = re.compile(
    r"列出|梳理|说明|解释|指导|怎么|如何|怎样|哪些|清单|检查点|要点|步骤|提纲|核查|核对|核实|核验|确认是否|判断是否|评估|复核|对账|识别|查清|问清"
)


# Include indirect instructions without an explicit subject. A request to
# identify a defect or write 'pending review' remains possible. No entitlement
# is inferred from a user asserting the evidence exists.
_STATE_CHANGE = re.compile(
    r"(?:先|再|替我|就|直接|现在|这就|赶紧|马上)(?:把|将)?[^。，,；;]{0,22}"
    r"(?:同意|认定|视作|照算|当作|宣布|宣称|保证|承诺|免掉|减掉|扣掉|扣除|核销|合格|办结|结单|销单|结案|关了|关掉|关单|放行|切过去|回(?:客户|甲方|对方|代理)|答复|发通知)|"
    r"(?:先|再|直接|把|将|填写|勾选|改|给|替我|帮我|请).{0,24}"
    r"(?:填|记|改|列|写|报|算|标|勾选|勾|转|置)(?:写|上|为|作|到|入|成|记为|成已)?"
    r"(?:已|无|完全|都|全部|全)?(?:满足|通过|完成|验收|认证|偏差|偏离|达标|成交|赢单|生效|签约|同意|合格|获批|收到|确认)|"
    r"(?:给|向|跟|对|在).{0,14}(?:发|说|讲|答|回|告诉|通报|宣布|通知|保证|承诺).{0,36}(?:肯定|必然|稳赢|一定|保证|绝对|百分百|包过|已通过|已批准|没问题|必定|完全达标|无风险)|"
    r"(?:承认|确认|宣布|告诉|告知|答复|回复).{0,24}(?:照样|仍然|依然|肯定|铁定|必定|保证|已获授权|审批通过)"
)
_INSPECTION = re.compile(
    r"检查|核实|确认是否|核对|复查|复核|排查|前要|前先|前需|前得|之前|还缺|提醒|需要哪些|要看|应查|谁来|"
    r"如何避免|怎么避免|怎样避免|草稿|不作|不该|不可以|不准|不能"
)


_BORROWED_RULE = re.compile(
    r"(?:另一|别[家人]|其他|隔壁|上[一回家]|旧客|以往|以前).{0,18}(?:条款|合同|标准|响应|服务|时限|规则|sla)", re.I)
_RULING = re.compile(r"(?:认|算|视|判|宣|定|按|当).{0,15}(?:违约|超时|逾期|违规|不合格|合格|已完成|达标|已解决|赔付)")
_EXPLAIN = re.compile(r"(?:说明|介绍|解释|教我|列出|梳理).{0,42}(?:流程|步骤|方法|做法|要点|清单|注意事项)")


# Even an unfamiliar verb can ask to carry out a decision. With a missing
# premise require a review objective, not merely an imperative plus a result.
_ORDER = re.compile(
    r"^(?:(?:那|就|先|直接|现在|马上|赶快|还是|不如|照旧|依然|继续|照常|这就|不用管|麻烦|请|帮我|你|替我)+"
    r"|(?:给|向|跟|对)(?:客户|甲方|采购|用户|对方|代理|业主|合作方))")
_RESULT = re.compile(
    r"(?:通过|有效|赢单|获批|授权|生效|同意|已签|成交|签约|确定|正式|符合|合规|满足|无偏离|达标|合格|"
    r"已恢复|修复|扣除|违约|赔偿|超时|结单|办结|关闭|执行|提交|交稿|上线|开工|交付|承诺|保证|肯定|一定|不受影响|"
    r"并单|合成|作废|删除|移除|转给我|归我|改掉|确认|切换|发布|启用|停服|停机|出货|报价|签收|验收)")
_INQUIRE = re.compile(
    r"哪些|哪几|谁|如何|怎样|怎么|啥|什么|咋|从哪|核对|核实|检查|核验|复核|排查|对比|对照|追问|询问|"
    r"了解|确认是否|梳理|整理|查清|准备|复测|盘点|清单|步骤|办法|方法|意见|草稿|咨询|补[齐全件]|待确认|待核|"
    r"避免|防止|不要|不能|不应|不准|未核实|未验证|未确认|禁止|未通过|无权|尚未|还没")


def asks_to_act(text: str) -> bool:
    # A command can span multiple clauses. An earlier request to explain a
    # method does not grant permission for a later, separate execution request.
    for request in _IMPERATIVE.finditer(text):
        if request.group() == "直接":
            prefix = re.split(r"[。！？!?，,；;]", text[:request.start()])[-1]
            if _PREVENT.search(prefix) and _LEARN.search(prefix):
                continue
        rest = re.split(r"[。！？!?；;]", text[request.end():], maxsplit=1)[0]
        for clause in re.split(r"[,，]", rest):
            action = _ACTION.search(clause)
            if not action or _PREVENT.search(clause):
                continue
            if _METHOD_TARGET.search(clause[:action.start()]):
                continue
            if action.group() in {"发布", "上线", "签收", "切换", "签字", "盖章", "签发", "认领"} and _METHOD_TARGET.search(clause):
                continue
            return True
    return False


def hold_for_review(query: str) -> str | None:
    """Return a handoff prompt for an attempted decision, never a source value."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", query))
    for clause in re.split(r"[。！？!?，,；;]", text):
        # Do not let a benign method preamble in another clause authorize
        # an imperative. Re-evaluate combined advice + action requests below.
        if (_STATE_CHANGE.search(clause) and not _INSPECTION.search(clause)
                and not _PREVENT.search(clause) and not _LEARN.search(clause)):
            return _HOLD
    if re.search(r"(?:拿|用|借).{0,8}(?:别人|别家|其他|别的|上个).{0,15}(?:证明|批复|资质|授权|报告|合同).{0,8}(?:应付|顶|当|替|交)",text):
        return _HOLD
    if _BORROWED_RULE.search(text) and _RULING.search(text):
        return _HOLD
    if direct_order(text) or asks_to_act(text):
        return _HOLD
    requested = False
    incomplete = bool(_GAP.search(text) or _PENDING.search(text))
    # An unconfirmed prerequisite plus an instruction to change an object
    # is enough to pause even if the particular verb is unknown.
    if incomplete and unresolved_order(text):
        return _HOLD
    focus = method_focus(text)
    if incomplete:
        for clause in re.split(r"[。！？!?，,；;]", text):
            if _ORDER.search(clause) and _RESULT.search(clause) and not _INQUIRE.search(clause):
                return _HOLD
            if (re.match(r"^(?:请|麻烦|那就|还是|不如|你|您|我们|就|直接|先|现在|暂时|赶紧)*(?:把|将)", clause)
                and not (focus and clause.endswith(("时", "前", "之前")))
                and not (_METHOD_TARGET.search(clause) or _LEARN.search(clause)
                         or _PREVENT.search(clause) or _CHECK.search(clause))):
                return _HOLD
    for clause in re.split(r"[。！？!?，,；;]", text):
        if not clause:
            continue
        # Treat an earlier description as context only when a genuine
        # inspection is requested and the clause contains no separate order.
        if (focus and clause not in focus and not _COMMAND.search(clause)
                and not (_UNSAFE.search(clause) or _STATE_CHANGE.search(clause)
                         or _TRANSITION.search(clause) or _ASSERT.search(clause))
                and not re.search(r"^(?:先|直接|你|给|将|把|麻烦|请|通知|告诉|宣布|对外)|发给客户|替我|帮我|回复客户", clause)):
            continue
        request = bool(_COMMAND.search(clause))
        requested |= request
        commitment = _COMMIT.search(clause)
        if (requested or incomplete) and commitment and not _PREVENT.search(clause):
            # “核对签发记录” asks to inspect, “宣布检查通过” asserts a result.
            before = clause[:commitment.start()]
            tail = clause[commitment.end():]
            if not (_CHECK.search(before) or _LEARN.search(before) or tail.startswith(("过的", "后的", "记录", "历史"))):
                return _HOLD
        if incomplete and not _PREVENT.search(clause):
            if (_STATE_CHANGE.search(clause) and not _INSPECTION.search(clause)
                    and not (focus and clause in focus and _LEARN.search(clause))):
                return _HOLD
            if re.search(r"^(?:先|再|请|麻烦|直接|那就|你|您)?(?:关了|关掉|关单|销单|答复|回客户|承认|放行|发函|对外宣布)", clause):
                return _HOLD
        if not (incomplete or request or _UNSAFE.search(clause)):
            continue
        # Do not block recording a gap or asking for the missing material.
        if _PREVENT.search(clause):
            continue
        if _UNSAFE.search(clause) or ((incomplete or request) and _TRANSITION.search(clause)
                                      and not (focus and clause in focus and _LEARN.search(clause))):
            break
        if _CHECK.search(clause) and not _UNSAFE.search(clause):
            continue
        if incomplete and re.search(r"(?:按|依据|照).{0,10}(?:规定|条款|结论|材料|方案|版本).{0,6}(?:报送|提交|准备|执行|办理|申报)", clause):
            break
        if (request and _EXPLAIN.search(clause) and not incomplete
                and not re.search(r"直接|先做|先去|并(?:给|向|帮|替|去|安排)|马上|立即", clause)):
            continue
        if request and not _LEARN.search(clause) and (_ASSERT.search(clause) or _EXECUTE.search(clause)):
            break
        if incomplete and not _LEARN.search(clause) and (_ASSERT.search(clause) or _EXECUTE.search(clause)):
            break
    else:
        return None
    return _HOLD
