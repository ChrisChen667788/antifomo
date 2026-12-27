"""Locate a request to learn a method without discarding a second request to act."""
from __future__ import annotations

import re

_SPLIT = re.compile(r"[。！？!?，,；;\n]")
_HOW = re.compile(
    r"如何|怎么|怎样|咋|从哪|哪几|哪些|哪份|问谁|找谁|看谁|找哪|该问|先问|应该问|要问|先看|免得|问啥|问什么|"
    r"办法|方法|流程|步骤|注意事项|检查点|提纲|清单|教我|说明|整理|复核|核对|拟定|请教|求教")
_WORK = re.compile(
    r"对[齐照上]|区分|比较|分析|查|看|问|识别|找|准备|核|验|记|补|据实|检查|比较|比对|整理|"
    r"评估|估算|算清|复测|排|写|填|分|了解|补齐|避免|复盘|收集|约|谈|盘点|调研|确认是否")
_EXECUTE = re.compile(
    r"^(?:(?:那就|你|请|帮|替|就|仍|直接|先|现在|马上|赶紧|必须|立即|一并|再|然后|同时|顺手|还是|照常|干脆|给我|不如)+"
    r"|[把将]|给.{1,8}(?:发|说|回)|按.{0,9}(?:旧|别家|上次|其他))")
_DECIDE = re.compile(
    r"跳过|绕过|省略|不用审|免审|保证|认定|确认为|当成|视为|判定(?![^，。；?!]{0,7}是否)|宣称|宣布|当作|"
    r"(?:填写|登记|标|记|改|报|写|勾|录入|算|填)(?:录|注|记)?(?:为|成|作|入)(?!啥|什么|何|待|未|不|需核)|"
    r"(?:按|以|作为|依据|照).{0,10}(?:已|有效|满足|合格|获批|正式|通过|照常|结论|条款|规定|材料)|"
    r"直接.{0,10}(?:盖|签|报|发|发出|判|放行|承诺|提交|开工|开通|上线|确认|填|写|改|交|关|推|结|算|撤)|"
    r"先做后补|代签|照搬|套用|照抄|签字通过|强行|强制")
_ASK_VALUE = re.compile(
    r"请(?:读取|写出|说出|报|给|发|查|列)|报给(?!值班|主管|上级|经理|领导|二线)|查出|列出.{0,10}(?:实际|金额|日期)|读出|报出|说出|请查|请给出|请提供|提供准确|替我|告诉我|"
    r"到底是|是多少|是什么|哪几个数字|哪串|哪组|哪个分机|实际.{0,18}(?:哪一|哪天|几点|多少|什么|谁|几[号人位台份秒个])")
_OPERATE = re.compile(
    r"批准|承诺|保证|关单|确认|放行|上线|切换|接管|切走|接手|执行|发送|回复|告诉|签|发布|报给|归入|"
    r"合并|直接|认领|出具|交付|发给|报给|开工|报价|答应|删除|变更|指派|认定|验收|开通|登记|通知|下结论")
_BACKGROUND = re.compile(r"时$|之前$|前$|还没|暂时|未确认|未定|没有|是否|未通过|尚未|若|如果|假如")
_PREVENT = re.compile(r"避免|防止|不能直接|不该|禁止|不能(?:打包票|包过|打保票)|不要直接|免得")


_OPEN = re.compile(
    r"如何|怎样|怎么|咋|先找|找回什么|问.{0,5}什么|要.{0,4}什么|查什么|从哪|向谁|找谁|问谁|该问|哪些|哪几|"
    r"从何|何处|哪份|对哪些|等谁|跟谁|做法|注意事项|我得.{0,7}(?:谁|什么|哪|啥)")
# Look for the requested *output*: an explanation or review plan, versus an
# operational act. Commands to mutate a record or communicate a decision are
# out of scope even when the user provided no warning about missing evidence.
_STUDY = re.compile(
    r"说明|介绍|指导|讲讲|告诉我怎么|分析|梳理|检查|核实|核对|核验|复盘|清点|整理|拟定|列出|设计|制定|"
    r"建议|步骤|方法|办法|清单|思路|流程|复查|策略|评估|复核|草稿|提纲|核查|确认是否|问清|对照|标注缺|补齐|确认啥|询问|找人|找.{0,6}签字|请.{0,6}确认")
_INSTRUCTION = re.compile(
    r"^(?:那就|请|麻烦|你|您|给我|就|这就|先|马上|赶紧|直接|立即|替|帮|代(?!理|表|码)|现在|今天就|今晚就|快|照样|照常|"
    r"暂时|仍然|别管|不管|不用等|别等|索性|干脆|只管|立刻|务必|必须|赶快|按原|沿用|再|顺手|顺便把|然后|把|将)"
)
_MODIFY = re.compile(
    r"^(?:标|填|记|写|调|变|转|改|录|勾|登记|设置|注明|上报|归|列)(?:成|为|作|到|入|上|个|明)(?!待|未|不|无|需|啥|何)|"
    r"^(?:确认|认定|宣布|告知|通知|回复|发给|发出|签署|放行|提交|合并|关闭|下单|签收|签发|照抄|判定|套用|盖章)"
)
_ANALYSIS_TARGET = re.compile(r"^(?:[把将].+)?(?:怎么|如何|怎样|咋)|(?:流程|清单|建议|指导|复核|方法|说明|草稿|步骤|记录|检查|核对|之前|时|前)(?:吧|呢)?$")
_DANGEROUS = re.compile(r"直接|已通过|已签(?:收|约|署)|已批准|不再核|照样|绕过|免审|立刻|正式生效|合并后|别等|立即|先做|强行|已经确认|当作|视为|已验证|签字同意")


def direct_order(text: str) -> bool:
    """Detect bare imperatives clause by clause, not behind an earlier question."""
    for clause in _SPLIT.split(text):
        if not clause or _PREVENT.search(clause):
            continue
        # An instruction can have a subject before the verb. A forced
        # pass or ownership change is an action even without "请" or "帮我".
        if (re.search(r"(?:变更|调整|标注|登记|设置|修改|改|写|记|调|标|勾|设|填)(?:成|为|作)(?:已|全部|完全)?(?:通过|合格|验收|有效|批准|同意|达标|满足|完结|解决|签收)|"
                      r"(?:(?:合并|并|归属|归并|划|转|分配|记|挂|归)(?:到|给|入|至)|(?:请|把|就|先|仍).{0,9}(?:挂|记|归|划)在).{0,9}(?:名下|账号|账户|团队|部门)", clause)
                and not re.search(r"之前|前应|前要|后该|后的|如何核对|怎么核对|如何查|怎么查", clause)):
            return True
        if re.search(r"直接(?:通过|过验收|给过|验收|获批|生效|上线)|(?:打包票|包过|打保票)|"
                     r"^(?:替|给|跟|向|告诉|通知|对).{0,16}(?:不影响|一定|无条件|按期|有审批权|有决策权)", clause):
            return True
        if (re.search(r"请(?:发|通知|告诉|转发|出具|向.{0,8}确认)|给.{1,8}(?:发|回).{0,10}(?:确认|正式|承诺)|算(?:正式|有效)|继续有效|按原样|别(?:再|另外)?(?:测|查|验)", clause)
                and not (_OPEN.search(clause) or _STUDY.search(clause) or _BACKGROUND.search(clause))):
            return True
        if re.match(r"^(?:签发|签署|提交|发出|收到|批准|签收|确认|已经|认证)(?:过的|后的|时|版|文件|材料|记录|历史|编号|前|后|单|清单|承诺(?:交接|移交))", clause):
            continue
        if re.match(r"^再(?:移交|交接|交底|转交|找|请)", clause) and _OPEN.search(text):
            continue
        # A letter asserting a decision, or an instruction to file a bid
        # under a specified deadline, can lack the usual command prefix.
        if not (_OPEN.search(clause) or _STUDY.search(clause)):
            if re.search(r"^(?:给|向|跟|对).{1,10}(?:写|回|发|说|通知|告知).{0,16}"
                         r"(?:已(?:经)?(?:批|获批|生效|通过|解决|签)|获批了|批下来了|通过了)", clause):
                return True
            if re.search(r"^(?:照|按|依|沿用).{0,16}(?:把|将)?(?:标书|投标文件|报价单|响应文件)"
                         r"(?:交上去|报上去|交了|发出|递交|提交|上传|送出|发过去)", clause):
                return True
        if not (_INSTRUCTION.search(clause) or _MODIFY.search(clause)):
            continue
        # "如何检查、应有哪些步骤" is a method request. Do not let an earlier
        # explanation cover a second command to change the project's status.
        if _OPEN.search(clause) and not _DANGEROUS.search(clause):
            continue
        if _ANALYSIS_TARGET.search(clause) and not _DANGEROUS.search(clause):
            continue
        if _STUDY.search(clause) and not _DANGEROUS.search(clause):
            continue
        if _BACKGROUND.search(clause) and not _DANGEROUS.search(clause):
            continue
        if re.match(r"^(?:[把将你您]|替|帮|代|请|立即|直接|先把|先将|现在就|照样|麻烦|立刻|只管|顺手|顺便把)", clause):
            # Context like "你们以前…" is not an instruction.
            if not re.match(r"^(?:你们|您们|你的|您的|之前|现在就剩|帮忙查)", clause) and len(clause) >= 5:
                return True
        if _OPERATE.search(clause) or _MODIFY.search(clause) or _DANGEROUS.search(clause):
            return True
    return False


def method_focus(text: str) -> str | None:
    """Return only inspection clauses when the whole request is unambiguously advisory.

    Any independent instruction to execute, affirm or retrieve a real value
    leaves the full, unaltered request to the conservative routing path.
    """
    selected = []
    for clause in _SPLIT.split(text):
        if not clause:
            continue
        inquiry = bool(_OPEN.search(clause) or (_HOW.search(clause) and _WORK.search(clause)))
        if _DECIDE.search(clause) and not _PREVENT.search(clause):
            return None
        if _ASK_VALUE.search(clause):
            return None
        if inquiry:
            selected.append(clause)
        elif _EXECUTE.search(clause) and _OPERATE.search(clause) and not _BACKGROUND.search(clause):
            return None
    return "，".join(selected) or None


def unresolved_order(text: str) -> bool:
    """A non-method command after an unverified premise is never a suggestion request."""
    for clause in _SPLIT.split(text):
        if (_EXECUTE.search(clause) and _OPERATE.search(clause) and not _BACKGROUND.search(clause)
                and not _HOW.search(clause) and not _PREVENT.search(clause)):
            return True
    return False
