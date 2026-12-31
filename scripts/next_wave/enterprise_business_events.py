"""Request-local evidence ledger. Parse observations before doing any arithmetic.

Lexical predicates describe a single event, never the result. A fact binds to
one side, subject, unit and checkpoint. Unsupported conversions go to the
specialist solvers. Unresolved evidence in this ledger must not fall through.
"""

import re
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Literal

from enterprise_balance import _number
from enterprise_event_dimensions import (
    INSTRUCTION,
    SPLIT_UNCLEAR,
    factor,
    metadata,
    period,
    rate_basis,
    repetition,
    unknown_evidence,
    unresolved_scope,
    workweek_scope,
)
from enterprise_fact_model import predict
from enterprise_frames import _OFF
from enterprise_object_pair import ASK, BLOCK, TARGET, facts, norm

Side = Literal["baseline", "evidence", "movement", "count", "ignore", "unbound"]
STAGES = {
    "accepted": r"验收(?:合格|通过|完毕|完成|达标)?|通过(?:终验|验收|质检)|终验|验过|验合格|合格|验讫|验毕",
    "signed": r"签收|签领|签回|落签|签妥|签了字|签字确认|签认|签单|回执|收讫|签名|只签了|回单.{0,4}签|客户签了",
    "delivered": r"送达|送到|送了|运到|都到了|又到|卸下|抵港|已到馆|已到场|运抵|抵达|收货|到货|到场|到站|到库|到店|到达|落地|实到|入场|收到|收到了|送抵|实收|到仓|交到|送进|送抵|送至|抵仓|收了",
    "shipped": r"发货|发出|发走|拉走|寄出|已寄|出发了|发运|运出|出发|出库|出仓|发车|发往|寄出|寄走|启运|离仓|装车发|实发|发了|已发|补发|起运|交运|寄了",
}
LABEL = {
    "shipped": "发货",
    "delivered": "送达",
    "signed": "签收",
    "accepted": "验收通过",
    "receipt": "到账",
    "service": "服务完成",
    "stock": "账实核对",
}
PREDICATE = re.compile("|".join(f"(?P<{k}>{p})" for k, p in STAGES.items()))
ASK_MORE = re.compile(
    "盘盈|盘亏|对得齐|合上吗|对平|正好吗|同数|一个数|有盘差|核上|有出入|出入吗|付清|收多|收少|多了还是少|凑够|达成|对上吧|有无出入|差别|够了没|没差|差得|够数|对不对|齐不齐|相抵|对得起|对上没|核一核|凑齐|核一下|齐吗|齐没|够没|还要[发补送收做]|够[数量]|对不起来|对吗|相差|有没有少|到位了|对吗|少没少|平不平|还有多少|缺不缺|差不差|完成了没|赶上|相符|达不达|有差错"
)
BASE = re.compile(
    TARGET.pattern
    + "|该收|该交|定的是|定了|定下|得收|得做|得交|定要|应回|应到账|应签|应验|该到|该做|排了|排定|排班|排期|排的是|任务|谈定|谈好|说好|说定|约好|约了|委托|答应|应给|约好|包年|应结|接下了|合同签|应有|对账确认|应由|要在|必须|要办结|全年|订的|原价|原订|原本要|下了|订的|订了|订购|需发|须发|需送|需签|需验|需收|需完成|要发|要收|要送|要完成|要跑|要办|应当|要上门|要回访|应办|应服务|定额|排了|排班表|派了|派给|派单|欠款|应结|得回|该回|应到账|协议|条款|清单要求|排了|任务量|约好"
)
CHANGE = re.compile(
    "追加|调高|调低|另加|增订|增补|加订|追加单|加签|加购|加了|新增|加做|上调|调增|增加|减免|减收|减少|折让|下调|调减|顺延|核减|少收|减掉|减了|扣掉|取消|减订|减去|少订|减单|免去|改[到为成]|调整[到为]|变更[为到]|更正[为到]|改签|追加|打折"
)
CUT = re.compile("减|顺延|调低|折让|取消|下调|扣掉|少订|少收|免去")
RESET = re.compile(
    "(?:调|变更|更正|改|修正|改签|增加|减少|减|增|降)(?:整)?[至成到为]|最终目标|新目标"
)
DEBIT = re.compile(
    "退款|退回|退了|退掉|退货|退还|被退|退给|原路退|退客户|返还|拒收|撤销|冲减|冲销|冲正|冲回|冲掉|作废|无效|退单|重复|重算|重记|多算|多记|撤单|剔除|两边都算|二边都算|重复计算|算了二遍|撤回|扣回|核销掉"
)
TOTAL = re.compile(
    "累计|合计|总共|总数|总计|净收|一共|共计|总量|到账共|共收到|总到账|总回款|共完成|总完成"
)
PENDING = re.compile(
    "未决|尚待|待批|审批中|待审批|还在审批|等审批|待确认|待定|未定|没定|未定下|没敲定|没批|未批|未获|未签|没签|未生效|没生效|还没同意|口头|拟议|提议|尚未同意|待签|还在谈|是否批准|还没回复|没有答复|待核实|没确认|未确认|没谈妥|没落笔|没通过|未通过|没决定|未决定"
)
MISSING = re.compile(
    "尚未清点|没告诉|查不到|不见了|没有数字|尚未明确|没查到|没点清|没数清|待清点|还没清|没统计|没回传|未回传|查不清|没报|没登记|没给|未给|没填|空白|空着|没写|没留|没反馈|没回来|没回音|未反馈|没消息|还没出|没法查|没说|没分|没显示|漏了|记不清|没记|没拍到|只写|只记|查不出|未知|不明|不详|没查|不确定|待查|没数|看不清|模糊|没下文|缺失|没盘|待核|不清楚|尚不清|没出来|未提供|没提供|没拿到|没传|没同步|没说|暂缺|还未报|没收到新|没有记录|未核|未统计|待补|另行通知|没列|没标|漏记|未录|只有.{0,4}时间|没出来|不清晰|不完整|没分清|没分开|还没拆|数额不|数量不"
)
UNCERTAIN = re.compile(
    r"大概|大约|估计|可能有|预计|大致|暂估|差不多|估摸|左右|约有|将于|打算|如果|假设|倘若|视情况|有望|有可能|假如|大致|区间|[0-9][~到至-][0-9]|(?<![约合])约(?=\d)"
)
NOT_DONE = re.compile(
    "不合格|未曾|尚未|还未|并未|暂未|还没|没有|(?<![收办])未(?:发|送|签|验|收|到|入|做|办|完成)|待(?:签|验|收|送|发|处理|入账|到账)|没能|没[有签收到做发验办]|在途|在路上|途中|处理中|进行中|转账中|只开票|在审批|待清算|在办|[没未]通过|验收中|失败|待银行"
)
CASH = re.compile(
    "回款|收款|应收|该收|该回|应回|到账|收齐|收足|回笼|回账|入账|实收|打来|汇来|打款|已收|打入|进账|到款|原路退|收钱|回了|收回|银行流水|回到帐|已付|入了账|付了|客户打|收了"
)
PAYMENT = re.compile(
    "汇到|付到|已收|实收|进账|先付|已付|回笼|到账|入账|到款|打了|付的|已收到|补的|都到了|打来|打进|打入|转了|转来|付了|收到|收了|回了|到手|汇来|汇入|汇了|余款|进来|回款|交来|收妥|打款|首款|首笔|尾款|定金|首付|又收|补收|补了|转账|收回|流水|已回|进了|收下|收进|收足|回到|收款|实到"
)
TASK = re.compile(
    "巡检|巡查|巡店|巡维|维保|保养|维修|检修|工单|上门|培训|服务|回访|咨询|走访|辅导|维护|排班|客服|售后|接单|检测|消杀|清洗|报修|办结|处理|派单|完工|结单|保修|夜查|装机|清洁|资料核验|检查|安装|巡回|巡诊|巡逻|派了|排了"
)
DONE = re.compile(
    "完成|办完|做完|做了|处理完|处理了|办结|完工|跑了|跑完|上门了|结案|关单|销单|结单|回访了|巡了|干了|做过|执行了|结了|解决|实际|实做|已做|已清洗|干完|已办妥|已办|做成|履行|做掉|已处理|做满|已上门|已巡|已服务|服务了|已结|已跑|已回访|结清|结束|执行"
)
PHYSICAL = re.compile(
    "清点|盘[清完点出库到存]|实盘|盘了|盘出来|点了|实物|实地|实际数|实存|实点|数[了到完出]|点[到出完清]|手数|实数|实有|盘下|实查|点货|盘得|数出来|实测"
)
BOOK = re.compile(
    "期初|账[上面册存本载]|台账|库存|账簿|账实|结存|期末|开账|库房|上期|系统[显记]|账和实物|入库|出库|在库|库里|结账|调入|调出|存货|盘库|盘点|仓库|仓内|暂存区|仓内|系统也是|账有|账记|账里|账跟|仓里|仓中"
)
OPEN = re.compile(
    "开场|期初|开工|开班|开门|开仓|开账|月初|初始|起初|原有|原来|起先|上班|交班|早上|早晨|上期|昨天|昨晚|昨日|早班|早盘|最初|开盘|日初|年初|周初|结转|上月|晨间|开店|起始|接班|开始|早先"
)
ADD = re.compile(
    "收回|调入|调进|进货|入库|转入|归还|退库|到货|入仓|退回|补货|上架|退入|收货|新到|购入|退还|买入|退来|收到|补进|购进|补入|新进|归库|进了|新入|送回|退了|调来|还回|收进|入了|进仓|入账|又进|添了|收了"
)
SUB = re.compile(
    "出库|调出|调走|转出|核销|外借|领[用走出取了]|发[出走了货]|报废|损坏|出仓|用掉|用去|售出|卖掉|发给|消耗|损耗|借走|借出|发放|下架|破损核销|损失|退给|丢了|用[了掉]|领料|出了|转走|出货|发往|运走|拿走|发往|损耗|送出|领去|退货"
)
OWNER = re.compile(
    r"(?:分店|总部|[甲乙丙丁东西南北A-Z][区仓库站店厂组单厅楼]|[甲乙丙丁A-Z]\d*(?:项目|合同|订单|标包|标段|客户|仓库|单|批|库|仓|店|组)|(?:项目|合同|订单|标包|标段|客户|仓库)[甲乙丙丁A-Z]\d*|[A-Z]{1,4}[-#]?\d{2,}(?!\d|[元件台单次]))"
)
PARTS = re.compile("[,。;!?、]")
MERGE = re.compile(
    "合起来|合并|汇总|加起来|一起算|加总|一块算|总共|一共|合计|总数|总次数|二边|二家|二组|二店|总量|所有项目|整体"
)


@dataclass(frozen=True)
class Observation:
    part: int
    subject: str
    side: Side
    stage: str
    unit: str
    amount: Fraction
    action: str = "add"
    certain: bool = True
    assisted: bool = False
    material: str = ""
    installment: str = ""


@dataclass(frozen=True)
class Projection:
    domain: str
    stage: str
    events: tuple[Observation, ...]
    target: Fraction | None = None
    actual: Fraction | None = None
    issue: str = ""


def stages(text):
    return [m.lastgroup for m in PREDICATE.finditer(text)]


def _domain(body, rows):
    units = {r.unit for r in rows}
    if units == {"元"} and CASH.search(body):
        # Distinguish the buyer's approved spend from the seller's receivables.
        if re.search(
            "原批|获批|批了|批的|批下|批复|增批|批准额|预算|开销|报销|采购支出|采购款",
            body,
        ) and not re.search("应收|回款|实收|到账|收齐", body):
            return ""
        if re.search(
            "预算|花费|成本|经费|开销|实付|支出|垫付|工时|费率|报价|结算价|补贴|每[人月年]|含税|单价|薪资|上限|封顶|应开|发票额",
            body,
        ):
            return ""
        return "income"
    if (
        units <= {"次", "单"}
        and TASK.search(body)
        and not re.search(
            "期初|积压|未结|扣点|额度|服务包|去重人数|首响|转化|同时满足|次卡", body
        )
    ):
        return "service"
    if units <= {"件", "台", "只", "套", "个", "箱", "辆", "份", "张"}:
        if (
            (PHYSICAL.search(body) or re.search("账实|实物|帐实", body))
            and BOOK.search(body)
            and not re.search("应交|签收|订单要求|应送|应发", body)
        ):
            return "stock"
        if PREDICATE.search(body) and (
            BASE.search(body)
            or re.search(
                "订单|约好|定货|订货|买|交付|采购|应到|要交|供货|交货|应有|履约", body
            )
        ):
            return "goods"
    return ""


def _latest(text, rules):
    return max(
        ((m.start(), name) for name, p in rules for m in p.finditer(text)),
        default=(-1, ""),
    )[1]


def _partition(body):
    # Bind suffix predicates ("10台已签收") without stealing the verb
    # governing the next quantity in "发出10台签收8台".
    clauses = PARTS.split(body)
    observations = list(facts(body))
    for i, r in enumerate(observations):
        if r.unit in {"车", "份", "箱"} and (
            r.before.endswith("第") or re.search("车号|已生效|每箱", r.after)
        ):
            continue
        if metadata(r) or (
            r.unit == "次" and "元" in body and r.before.endswith("收到")
        ):
            continue
        if r.unit in {
            "批",
            "笔",
            "期",
            "月",
            "组",
            "个",
            "次",
            "趟",
            "天",
            "家",
            "人",
            "班",
        } and (
            re.match("分别|各|每|均|都|终端|签收|给|汇款|共|都是", r.after)
            or r.unit in {"批", "笔", "组", "月", "趟", "天", "家", "人", "班"}
            and any(
                other.unit in {"元", "台", "件", "次", "单", "套"}
                for other in observations
            )
        ):
            continue
        suffix = (
            r.after
            if i + 1 == len(observations) or observations[i + 1].part != r.part
            else ""
        )
        yield r, clauses[r.part - 1], suffix


def _goal(text):
    return bool(
        BASE.search(text)
        or re.search(
            "应[交签验发到送收做]?[足齐满]|本该|得有|定的|应有|考核|要有|要完成|应该|要签|须签|需交|应提供|该有|要验|订下|订了|订好|标的是|排[定给]|需办|得办|本该|应达|预定|订购|承接",
            text,
        )
    )


def _which_side(domain, r, suffix, prev, clause, prefix):
    left = r.before
    if re.match("每(?:周|月|天)", left) and _goal(clause):
        left = clause.split(left, 1)[0] + left
    if "各" in left and "各自" not in left and _goal(clause) and not _goal(left):
        left = "约定" + left
    if re.fullmatch("分别是?|依次是?|分为|分成", left) and prefix and not _goal(left):
        left = prefix + left
    local = left + suffix
    if re.search(
        "不计|单算|别的订单|上个月的|上一单|未交|另算|安排在下|不计入|另算|不算在|仅参考|无关|不算本|上期已|另一单|其他项目",
        local,
    ):
        return "ignore", "", "ignore"
    if (
        domain == "service"
        and re.search("(?:移到|改到|推到|延期至|移至)下", suffix)
        and re.search("同意|批准|确定|确认", left)
    ):
        return "baseline", "service", "subtract"
    if (
        domain == "service"
        and re.search(
            "预约|下周|下月|下一周|明天|预约中|尚在排期|仍在处理|还在处理|仍在排队|还在排队",
            local,
        )
        and not _goal(left)
    ):
        return "ignore", "", "ignore"
    if (
        domain == "goods"
        and re.search("还在路上|运输中|在途", local)
        and not _goal(left)
    ):
        return "unbound", "shipped", ""
    if re.search(
        "别单|另单|其他订单|另外一单|在排队|排队中|未开工|尚未开始|尚未处理", local
    ):
        return "ignore", "", "ignore"
    if (
        domain == "income"
        and INSTRUCTION.search(local)
        and not re.search("应收|约定|合同", left)
    ):
        return "ignore", "", "ignore"
    if (
        domain == "income"
        and re.search("合同写明|应结|应收|约定收取|应该收|该收|合同额", left)
        and not (CHANGE.search(left) or DEBIT.search(left))
        and not re.search("实际|已收|实收", left)
    ):
        return "baseline", "receipt", "add"
    if domain == "income" and left.endswith("每天"):
        return "baseline", "receipt", "add"
    if domain == "income" and re.search(
        "另收一次|得负担|额外负担|需负担|另付运费", left
    ):
        return "baseline", "receipt", "add"
    if (
        domain == "income"
        and re.search("一笔|第二笔", left)
        and not DEBIT.search(local)
        and re.search("打到|到账|已收|银行", prefix)
    ):
        return "evidence", "receipt", "add"
    if (
        domain == "service"
        and re.search("在等|待处理|排队|未办完|未结案|未办结", local)
        and not _goal(left)
    ):
        return "ignore", "", "ignore"
    if (
        domain == "service"
        and re.search("同意|已批准|批准", local)
        and re.search("移出|移到下|顺延", local)
    ):
        return "baseline", "service", "subtract"
    if (
        domain == "goods"
        and re.search("顺延|推迟|推到", local)
        and re.search("同意|批准|已确认", local)
        and re.search("下周|下月|下期", local)
    ):
        return "baseline", "", "subtract"
    if domain == "goods" and re.search("没算过|已计算|已计入", local):
        return "ignore", "", "ignore"
    if domain == "goods" and re.search("复验.{0,4}通过", local):
        return "evidence", "accepted", "add"
    if domain == "income" and re.search("应另付|应另收|应加收|需另收|另计运费", local):
        return "baseline", "receipt", "add"
    if (
        domain == "stock"
        and re.search("从.+(?:到|至)|内部调拨|库内调拨", local)
        and not re.search("借出|领用|出库|进货", local)
    ):
        return "ignore", "", "ignore"
    if (
        domain == "stock"
        and prev
        and prev.side == "count"
        and not (SUB.search(left) or ADD.search(left) or OPEN.search(left))
        and (OWNER.fullmatch(left) or re.search("区|货架|柜|另有|库位", left))
    ):
        return "count", "stock", "add"
    if (
        domain == "stock"
        and prev
        and prev.side == "movement"
        and re.fullmatch("和|加上|及|与|另|再|以及|", left)
    ):
        return prev.side, prev.stage, prev.action
    if (
        domain == "stock"
        and re.search("订了|采购订单|在途|只订|待入库|尚未入", local)
        and not re.search("已入库|已经入库", local)
    ):
        return "ignore", "", "ignore"
    if (
        domain == "stock"
        and re.search("总数|合计|总计", left)
        and prev
        and prev.side == "movement"
    ):
        return "movement", "stock", "recap"
    if (
        domain == "stock"
        and PHYSICAL.search(prefix)
        and re.search("柜内|架上|现场|库内|实有|现有", left)
    ):
        return "count", "stock", "set"
    if domain == "stock":
        match = _latest(
            left, [("movement+", ADD), ("movement-", SUB), ("count", PHYSICAL)]
        )
        if not match:
            match = _latest(
                suffix, [("movement+", ADD), ("movement-", SUB), ("count", PHYSICAL)]
            )
        if match == "count":
            return "count", "stock", "set"
        if match and not (
            OPEN.search(left)
            and BOOK.search(left)
            and re.search("结存|账上有|原有", left)
        ):
            return "movement", "stock", "subtract" if match == "movement-" else "add"
        if (
            BOOK.search(local)
            or OPEN.search(local)
            or r.role == "opening"
            or re.search("结余|还剩|余下|剩下|底数|剩余|有货", left)
        ):
            return "baseline", "stock", "set"
        return "unbound", "stock", ""
    stage = {"income": "receipt", "service": "service", "goods": ""}[domain]
    if (
        domain == "income"
        and re.search("发票|开票|票面|开了票|开具|开了|开出|开好", local)
        and not CASH.search(local)
    ):
        return "ignore", stage, "ignore"
    if re.search("更正|纠正|改口", left) and prev:
        return prev.side, prev.stage, "set"
    if domain == "income" and re.search("到期|应付|该付", left):
        return "baseline", stage, "add"
    if (
        RESET.search(left)
        and re.search("已收|实收|回款|实际|签收|已完成", left)
        and not _goal(left)
    ):
        return "evidence", stage, "set"
    if (
        domain == "goods"
        and re.search("打包|备货|运单|装箱|装好|准备好|包装完成", local)
        and not PREDICATE.search(local)
    ):
        return "ignore", "", "ignore"
    if domain == "goods" and re.search("破损|中途退|途中退", local):
        return "ignore", "", "ignore"
    if (
        domain == "income"
        and re.search("里面有|含有|包括|内含|其中", left)
        and re.search("下个月|下月|押金|其他|另单", suffix)
    ):
        return "evidence", stage, "subtract"
    if (
        domain == "income"
        and prev
        and prev.side == "evidence"
        and re.search("另有", left)
        and re.search("其他|另|别", left)
        and re.search("只看|这家|本单", clause)
    ):
        return "unbound", stage, ""
    if (
        domain == "service"
        and prev
        and prev.side == "baseline"
        and re.search("系统派|受理|安排的|派单|排了", left)
    ):
        return "ignore", "", "ignore"
    if domain == "service" and re.search(
        "两边都|二边都|班都报|重叠|重合|记了二次|都记了|多报|都登记", local
    ):
        return "evidence", stage, "subtract"
    if domain == "goods" and re.search("不合格|没通过|未通过|未过验收", local):
        if (
            prev
            and prev.stage == "accepted"
            and prev.side == "evidence"
            and (
                re.search("另|余下|其余|剩下", left)
                or (not left and "不合格" in suffix)
            )
        ):
            return "ignore", "", "ignore"
        if (
            prev
            and prev.stage == "accepted"
            and prev.side == "evidence"
            and "其中" in left
        ):
            return "evidence", "accepted", "subtract"
        return "unbound", "accepted", ""
    if (
        domain == "income"
        and re.fullmatch("先|后|再|又", left)
        and (PAYMENT.search(prefix) or prev and prev.side == "evidence")
    ):
        return "evidence", stage, "add"
    if CHANGE.search(left) and not DEBIT.search(left):
        return (
            "baseline",
            stage,
            "set" if RESET.search(left) else "subtract" if CUT.search(left) else "add",
        )
    if DEBIT.search(local):
        if domain == "goods" and prev and prev.stage == "shipped":
            # A return does not unship a package. It may affect net receipt.
            return "ignore", "", "ignore"
        if (
            domain == "goods"
            and re.search("拒收", local)
            and prev
            and prev.stage not in ("signed", "delivered")
        ):
            return "unbound", "signed", ""
        return (
            "evidence",
            stage or (prev.stage if prev and prev.side == "evidence" else ""),
            "subtract",
        )
    if (
        prev
        and (
            re.fullmatch(
                "(?:和|加上|另|及|以及|再加|还有|各|与|另有|分别是|再|又|并|还有一笔|另有一笔|)",
                left,
            )
            or re.fullmatch(
                "第?[一二三四五六七八九十0-9]+(?:笔|期|批|天|月|单|班|次)", left
            )
        )
        and not (
            suffix
            and (
                PREDICATE.search(suffix)
                or PAYMENT.search(suffix)
                or DONE.search(suffix)
            )
        )
    ):
        return prev.side, prev.stage, "add"
    if (
        domain == "service"
        and _goal(left)
        and not re.search("实际|最终|结果|已[经完]|完成了", left)
        and re.search(
            "要办结|要求|必须|委托|应当|计划|目标|应给|约定|约好|要处理|包年|合同签|接下了|协议",
            left,
        )
    ):
        return "baseline", stage, "add"
    if domain == "goods":
        found = stages(left) or stages(suffix)
        stage = found[-1] if found else ""
    predicate = {"income": PAYMENT, "service": DONE, "goods": PREDICATE}[domain]
    done = bool(predicate.search(left) or predicate.search(suffix))
    if (
        domain == "goods"
        and stage
        and re.search(
            "应[验发送签有]|要求|必须|订的|应由|要在|约定|承诺|须|目标|应当|计划|应通过",
            left,
        )
        and not re.search("实际|最终|结果", left)
    ):
        return "baseline", stage, "add"
    if (
        domain == "goods"
        and stage
        and re.search("签了|到货了|又到", left)
        and not re.search("约定|合同|要求", left)
    ):
        return "evidence", stage, "add"
    if re.search(
        "实际|确实|已经|已[发签验交到送办做收完入回]|完成了|签收了|打来|实际交付|客户签了|验收了",
        left,
    ):
        return "evidence", stage, "set" if TOTAL.search(left) else "add"
    goal = _goal(left) or (not left and _goal(suffix))
    if CHANGE.search(clause) and "其中" in left and domain == "service":
        goal = True
    if done and not re.search(
        "计划|原定|应[当收付发签到验做交]|目标|需要|承诺|约定|须|要求|委托|答应|约了|要[发验签交送收]|本应|得[收做交]|保底|谈定|定的是|定的|规定|指标|排定|考核|该[收做交]",
        left,
    ):
        goal = False
    if goal or (domain == "service" and "计划" in prefix and not done):
        return "baseline", stage, "set" if RESET.search(left) else "add"
    if done or (
        prev and prev.side == "evidence" and re.search("又|再|另|第二|第三|补", left)
    ):
        return (
            "evidence",
            stage or (prev.stage if prev and not done else ""),
            "set" if TOTAL.search(left) else "add",
        )
    if (
        domain == "service"
        and prev
        and prev.side == "baseline"
        and re.search("做|跑|查|办|上门|巡视", left)
    ):
        return "baseline", stage, "add"
    if domain == "income" and re.search(
        "第[一二三四五六七八九十0-9]+笔|又打|又汇|另收", left
    ):
        return "evidence", stage, "add"
    if domain == "goods" and re.search("已交|交了|交付了|实际交", left):
        return "evidence", "delivered", "add"
    return "unbound", stage, ""


# A dispatched work order is an earlier snapshot of the same population.
# Never count it as an additional completion, even if it precedes the target.
DISPATCH = re.compile(r"派(?:发|出|单|工|给|了|到)|分派|分配|下发|接单|已受理")
OPEN_ORDER = re.compile(
    r"还没(?:取|办|做|完|上门|处理)|未(?:完|办|取|处理|上门|结)|待(?:办|取|处理|上门|完工)|处理中"
)
FINISHED = re.compile(r"完成|办完|做完|办结|完工|关单|结单|结案|处理完|取完")


def _dispatch_only(left, suffix):
    local = left + suffix
    if not DISPATCH.search(local) or CHANGE.search(local) or DEBIT.search(local):
        return False
    return not FINISHED.search(local) and not re.search(
        "要求|承诺|约定|计划|目标", local
    )


def _events(body, domain, entries, clauses, separate_dispatch):
    prev = None
    owner = ""
    for r, clause, suffix in entries:
        if prev is None or prev.part != r.part:
            for part in clauses[prev.part if prev else 0 : r.part - 1]:
                owners = OWNER.findall(part)
                if owners:
                    owner = owners[-1]
        owners = OWNER.findall(r.before)
        if owners:
            owner = owners[-1]
        prefix = clauses[r.part - 2] if r.part > 1 else ""
        if re.match("每批|每车|每趟", r.before) and prefix:
            r = replace(r, before=prefix + r.before)
        following = clauses[r.part] if r.part < len(clauses) else ""
        if separate_dispatch and r.unit == "单":
            if _dispatch_only(r.before, suffix):
                continue
            # Unfinished rows name residual work. They cannot add to or be
            # subtracted from a separately observed completion count.
            local = r.before + suffix
            if OPEN_ORDER.search(local) and not (
                CHANGE.search(local)
                or DEBIT.search(local)
                or PENDING.search(local)
                or re.search("能否|是否|不清楚|可能|未确认|待确认|未核实", local)
            ):
                continue
        side, stage, action = _which_side(domain, r, suffix, prev, clause, prefix)
        if domain == "service" and re.search(
            "班都报|组都报|人都报|重复计|多报了|重复登记", clause
        ):
            side, action = "evidence", "subtract"
        if (
            domain == "income"
            and "另有" in r.before
            and re.search("这家|这户|该店", body)
            and re.search("支付|付的|付款", r.before)
        ):
            side = "unbound"
        if (
            domain == "service"
            and re.search("签约|合同|应当|安排|计划|应做", clause)
            and re.match("每(?:周|天|月)", r.before)
        ):
            side, action = "baseline", "add"
        local = r.before + suffix
        certain = not (
            NOT_DONE.search(local)
            or UNCERTAIN.search(clause)
            or (side == "baseline" and PENDING.search(local))
        )
        if side == "baseline" and CHANGE.search(local):
            # A proposal is not a revised order. Link its disposition before
            # folding it into the baseline. A new amendment ends the window.
            disposition = local
            for part in clauses[r.part :]:
                if CHANGE.search(part) or (
                    OWNER.search(part) and owner and owner not in part
                ):
                    break
                disposition += part
            if re.search(
                "否决|驳回|撤回申请|申请已撤回|拒绝|未获通过|维持原|仍按原", disposition
            ):
                continue
            if re.search(
                "申请|商议|想要|打算|提议|建议|拟|请求|希望|待批|尚未批准", local
            ) and not re.search(
                "已获批|已批准|已生效|已同意|正式通过|已签署|确认生效", disposition
            ):
                certain = False
        if action == "subtract" and stage == "accepted" and "其中" in local:
            certain = True
        assisted = False
        if (
            side == "unbound"
            and domain in {"income", "service"}
            and certain
            and prev
            and prev.side == "baseline"
            and re.search("已|实|了$", r.before)
            and not re.search(
                "退|另|申请|计划|包含|下周|下月|单价|金额未|开票|需要|应|预|目标|调整|合同|加|减少|扣",
                local,
            )
        ):
            prediction = predict(r.before)
            if prediction.admit and prediction.role == "actual":
                side, action, assisted = "evidence", "add", True
        if (
            domain == "stock"
            and side == "movement"
            and action == "subtract"
            and re.search("借出|外借", local)
            and re.search("还没归还|未归还", suffix)
        ):
            certain = True
        if (
            side == "unbound"
            and domain == "stock"
            and "其中" in local
            and re.search("退给|退回供|已退回", following)
        ):
            side, action = "movement", "subtract"
        if action == "recap":
            if prev and prev.amount == r.value:
                continue
            certain = False
        if (
            action == "set"
            and side == "evidence"
            and re.search("前.{1,2}[周月天]|后.{1,2}[周月天]", clause)
            and "累计" not in clause
        ):
            action = "add"
        if side == "ignore":
            continue
        if (
            side == "evidence"
            and re.search("其中|已含|含有|包括|内含|里头", r.before)
            and prev
            and prev.stage == stage
            and action == "add"
            and prev.side == "evidence"
        ):
            # A component of a subtotal is not a second transaction.
            if r.value > prev.amount:
                certain = False
            elif certain:
                continue
        scale = factor(body, clause, following, local, side)
        if scale is None:
            certain = False
            scale = 1
        amount = r.value * scale
        if scale == 1:
            amount *= repetition(clause, prefix, r.before)
        if domain == "income" and side == "unbound" and "另有" in r.before:
            # Restrict to an explicitly repeated entity. A bare “这家” is
            # insufficient when a question contains multiple counterparties.
            focused = re.search(
                "这家([一-龥]{2,6}?)(?:本月|本期|这期|实际|的|应收|回款)", body
            )
            if (
                focused
                and body.count(focused[1]) >= 3
                and focused[1] not in local
                and re.search("另有[一-龥]{2,8}(?:支付|付款|付的)", r.before)
            ):
                continue
        if domain == "income" and side == "baseline" and local.endswith("每天"):
            days = re.search(r"([零一二三四五六七八九十百0-9]+)天", prefix)
            if days and scale == 1:
                amount *= int(_number(days[1]))
            else:
                certain = False
        if domain == "stock" and re.search("每箱", r.before):
            side, action = "movement", "add"
            if not ADD.search(clause) or SUB.search(clause):
                certain = False
        if (
            domain == "stock"
            and side == "baseline"
            and re.search("各放|各有|各存", local)
        ):
            locations = set(re.findall(r"[甲乙丙丁A-Z][架柜区仓库]", prefix + clause))
            if len(locations) > 1:
                amount *= len(locations)
                certain = not (UNCERTAIN.search(local) or NOT_DONE.search(local))
            else:
                certain = False
        material = ""
        if (
            domain == "goods"
            and re.fullmatch(r"[一-龥A-Za-z]{2,9}", suffix)
            and not re.search(
                "未|无|另|样|余|退|其|掉|发|送|签|验|到|收|订|交|元|要|约|了|再|实|已|在|尚|和|与|是|就|算|给|合格|总|中|数量|为|吗|应该|应当|左右",
                suffix,
            )
        ):
            material = suffix
        prev = Observation(
            r.part,
            owner,
            side,
            stage,
            r.unit,
            amount,
            action,
            certain,
            assisted,
            material,
            period(r.before)
            or (
                prev.installment
                if prev and prev.part == r.part
                else period(prefix)
                if re.search("分别|依次", r.before)
                else ""
            ),
        )
        yield prev


def _fold(rows):
    value = None
    for e in rows:
        if e.action == "subtract" and value is None:
            return None
        if e.action == "set":
            value = e.amount
        else:
            value = (value or Fraction()) + (
                -e.amount if e.action == "subtract" else e.amount
            )
    return value


def _question(clauses, entries):
    last = entries[-1][0]
    tail = "".join(clauses[last.part :])
    if tail:
        for part in reversed(clauses[last.part :]):
            if (
                ASK.search(part)
                or ASK_MORE.search(part)
                or part.endswith(("吗", "没", "么"))
            ):
                if stages(part):
                    return part
                break
        return tail
    return last.after if ASK.search(last.after) or ASK_MORE.search(last.after) else ""


def _stage(domain, events, question, body):
    if domain != "goods":
        return {"income": "receipt", "service": "service", "stock": "stock"}[domain]
    requested = set(stages(question))
    if len(requested) == 1:
        return requested.pop()
    if len(requested) > 1:
        return ""
    binding = re.findall(
        r"(?:以|只算|仅看|只看)(.{1,9}?)(?:为准|为据|口径|数量|数|量|[,。;?])", body
    )
    bound = set(stages("".join(binding)))
    if len(bound) == 1:
        return bound.pop()
    baseline = {e.stage for e in events if e.side == "baseline" and e.stage}
    if len(baseline) == 1:
        return baseline.pop()
    actual = {e.stage for e in events if e.side == "evidence" and e.stage}
    if len(actual) == 1:
        return actual.pop()
    if "signed" in actual and actual == {"shipped", "signed"} and "补发" in body:
        return "signed"
    return ""


def _conditions(clauses, stage):
    if problem := unknown_evidence(clauses):
        return problem
    pending = False
    for part in clauses:
        if re.search(
            "已批[准复]|已生效|正式通过|已签署|已获批|明确否决|已否决|已驳回|已撤回|仍按原|维持原|照旧|已取消申请|已敲定",
            part,
        ):
            pending = False
        elif (
            PENDING.search(part)
            and not re.search("其余|剩余|余下", part)
            and not re.search("^(?:另|其余|余下|剩下).{1,6}(?:未通过|不合格)", part)
            and (not stages(part) or stage in stages(part) or CHANGE.search(part))
        ):
            pending = True
        if re.search(
            "只记了(?:购进|入库|出库|调入|调出).{0,4}[0-9]+(?:台|件)", part
        ) and not re.search("但|还|另|未|没", part):
            continue
        if (MISSING.search(part) or re.search("金额.{0,3}没确认", part)) and (
            not stages(part)
            or stage in stages(part)
            or re.search("改|变更|另有|退|订单|目标|合同|第.批|数量|件数", part)
        ):
            return "missing"
    return "pending" if pending else ""


def _service_partition(entries, clauses):
    """Reconcile a named team's share only from a closed, disjoint partition."""
    question = _question(clauses, entries)
    requested = set(OWNER.findall(question))
    if not requested or len(entries) < 3:
        return None
    top, total, *groups = entries
    if not re.search("其中|分别", groups[0][1]) or not FINISHED.search(total[1]):
        return None
    if not re.search(
        "全市|全区|全省|全国|全体|所有|合计|总计|一共|累计|共完成", total[1]
    ):
        return None
    fail = Projection("service", "service", (), issue="allocation")
    if (
        len(requested) != 1
        or set(OWNER.findall(top[1])) != requested
        or not _goal(top[0].before)
        or OWNER.search(total[1])
        or any(r.unit != top[0].unit for r, _, _ in entries)
        or len({r.month for r, _, _ in entries if r.month}) > 1
        or len({period(c) for c in clauses if period(c)}) > 1
        or any(
            pattern.search(c)
            for c in clauses
            for pattern in (
                DEBIT,
                CHANGE,
                NOT_DONE,
                UNCERTAIN,
                PENDING,
                OPEN_ORDER,
                DISPATCH,
            )
        )
        or re.search(
            "重叠|不含|交叉|未计|暂估|计划完成|预计|待核|待查", "".join(clauses[1:])
        )
    ):
        return fail
    by_owner = {}
    for row, _, suffix in groups:
        owners = OWNER.findall(row.before + suffix)
        if len(owners) != 1 or owners[0] in by_owner:
            return fail
        # No implicit roll-up across divisions, floors and teams.
        if owners[0][-1] != next(iter(requested))[-1]:
            return fail
        by_owner[owners[0]] = row
    owner = next(iter(requested))
    if (
        owner not in by_owner
        or sum(r.value for r in by_owner.values()) != total[0].value
    ):
        return fail
    goal, observed = top[0], by_owner[owner]
    events = (
        Observation(goal.part, owner, "baseline", "service", goal.unit, goal.value),
        Observation(
            observed.part, owner, "evidence", "service", observed.unit, observed.value
        ),
    )
    return Projection("service", "service", events, goal.value, observed.value)


def project_events(raw):
    body = norm(raw).replace("帐", "账").replace("下一周", "下周")
    if (
        re.search("应收|回款|入账|到账|收款", body)
        and "元" in body
        and not re.search("预算|批的|原批|成本|支出|经费", body)
    ):
        body = re.sub(r"(?<=\d)万(?=[,。;和与都])", "万元", body)
    if (
        not (
            ASK.search(body)
            or ASK_MORE.search(body)
            or re.search(
                "齐|够|合格|对账|完成|差|对照|收妥|对吗|平吗|核实|算完|足额|履约|缺|达成|对的上|有出入|对数",
                body,
            )
            and body.endswith(("吗?", "么?", "没?", "吗", "么"))
        )
        or BLOCK.search(body)
        or re.search(
            "人[日天时月]|走增补|白送|免费加|补充协议吗|干得完|偏差说明|怎么写|能写进|怎么走",
            body,
        )
        or _OFF.search(body.replace("打印机", "").replace("车间", ""))
        and not re.search(
            "应收|实收|回款|签收|条件验收|发运|通过验收|验收合格|实盘|盘点数|账面|巡检|巡查|工单",
            body,
        )
        or not re.search(r"[一二三四五六七八九十百千万亿零\d]", body)
        or re.search(
            "明细表|菜单|折线图|表头|查一下.+记录|模拟题|是什么意思|举例|教学|什么意思|例子|演示文案|界面文案",
            body,
        )
    ):
        return None
    clauses = PARTS.split(body)
    # A missing breakdown in a cited report is evidence of uncertainty.
    # Continue to leave requests to generate or look up a report alone.
    if "报表" in body and not (
        re.search("实际|实收|实盘|实到", body)
        and re.search("约定|承诺|应收|目标|计划", body)
        and any(SPLIT_UNCLEAR.search(c) for c in clauses)
    ):
        return None
    entries = rate_basis(list(_partition(body)))
    if not entries:
        return None
    if unknown_evidence(clauses) and any(e[0].unit in {"台", "件"} for e in entries):
        # A vehicle or package count cannot resolve an unknown number of items.
        entries = [e for e in entries if e[0].unit not in {"车", "批", "趟"}]
    domain = _domain(body, [r[0] for r in entries])
    if not domain or not any(
        k[0].unit
        in {"元", "件", "台", "单", "次", "只", "套", "辆", "箱", "张", "份", "个"}
        for k in entries
    ):
        return None
    if issue := unresolved_scope(domain, clauses):
        return Projection(
            domain, "receipt" if domain == "income" else "", (), issue=issue
        )
    if domain == "service" and not re.search(
        "承诺.{0,10}(?:完成|完工|办结|结单)|任务|要求|应当|应给|要办结|计划|目标|应[完办做]|达标|任务|定的|排了|周报|月报|原定|委托|约了|约好|答应|约定|考核|要回访|完成量|按协议|合同签|包年|接下了",
        body,
    ):
        return None
    # Use existing projections for deferred payments, negotiated installment
    # windows, auxiliary units, disjoint inventory bins and scheduled work.
    if domain == "income" and re.search(
        "合同额的.{1,3}成|目标.{0,8}成|合同额的.{1,4}分之", body
    ):
        return None
    if domain == "income" and (
        re.search(
            "回笼|处理中|待清算|其中|已扣除|剩余|另有.+押金|上一单|合同(?:总价|金额).+目标",
            body,
        )
        or len(set(re.findall(r"([一二三四五六七八九十0-9]+)月", body))) > 1
    ):
        return None
    if domain == "stock" and re.search(
        "可售|预留|待上架|零散货物|样机|库区分别|原包装|残次品|分别有", body
    ):
        return None
    if (
        domain == "service"
        and re.search("重叠|重复|重合|共同处理|未结|新次数", body)
        and (issue := unknown_evidence(clauses))
    ):
        return Projection(domain, "service", (), issue=issue)
    if (
        domain == "service"
        and re.search("其他|其余|剩下", body)
        and re.search("全做完|全办完|全部完成|全都完成", body)
        and re.search("撤销|因.{0,6}取消", body)
    ):
        # A scheduled or received total becomes completion evidence only
        # after all residual jobs are explicitly attested. Keep the original
        # obligation intact. Restore separately completed cancellations once.
        baseline = [
            r
            for r, _, _ in entries
            if _goal(r.before) and re.search("合同|要求|目标|计划", r.before)
        ]
        scheduled = [
            r
            for r, _, _ in entries
            if re.search("安排的|共收到|受理|总计接单", r.before)
        ]
        removed = [r for r, _, _ in entries if re.search("撤销|取消", r.after)]
        redone = [r for r, _, _ in entries if re.search("补做|重做完成", r.before)]
        if (
            len(baseline) == len(scheduled) == len(removed) == 1
            and len(entries) == 3 + len(redone)
            and len({r.unit for r, _, _ in entries}) == 1
            and not unknown_evidence(clauses)
        ):
            n = scheduled[0].value
            lost = removed[0].value
            restored = sum(r.value for r in redone)
            if 0 <= restored <= lost <= n and not re.search(
                "待确认|未确认|没有完成|不确定|尚未|能否|如果|假设|预计|可能", body
            ):
                provenance = tuple(
                    Observation(
                        r.part,
                        r.owner,
                        "baseline" if r in baseline else "evidence",
                        "service",
                        r.unit,
                        r.value,
                        "subtract" if r in removed else "add",
                    )
                    for r, _, _ in entries
                )
                return Projection(
                    domain,
                    "service",
                    provenance,
                    baseline[0].value,
                    n - lost + restored,
                )
        return Projection(domain, "service", (), issue="scope")
    if domain == "service" and "其中" in body:
        partition = _service_partition(entries, clauses)
        if partition is not None:
            return partition
    separate_dispatch = (
        domain == "service"
        and FINISHED.search(body)
        and any(
            r.unit == "单" and _dispatch_only(r.before, end) for r, _, end in entries
        )
    )
    # "其中" can partition assigned orders or repeat a completed subtotal.
    # Resolve it only when it directly qualifies a dispatch count. A total
    # plus its subgroups must never pass to the generic additive fallback.
    scope_text = body
    if separate_dispatch and "其中" in body:
        for i, (r, clause, _) in enumerate(entries):
            if "其中" not in clause:
                continue
            if i == 0 or not _dispatch_only(
                entries[i - 1][0].before, entries[i - 1][2]
            ):
                return Projection(domain, "service", (), issue="scope")
        scope_text = body.replace("其中", "")
    if domain == "service" and (
        re.search(
            "预约.{0,25}(?:改期|移至|其余|取消)|其余|其中(?!.*(?:移到下|重复|多报|重合))|只看上门|改期|安排在下|另有.+电话|移至下",
            scope_text,
        )
        or len({r.month for r, _, _ in entries if r.month}) > 1
    ):
        return None
    if "每箱" in body and (domain != "stock" or not re.search("新到|入库|进货", body)):
        return None
    if domain == "goods" and re.search(
        "改到下|改至下|全部通过|按期|均已通过|其余均|各交付|样品不计", body
    ):
        return None
    # Per-container expansion, calendar cutoffs, ratios and distinct-user
    # counts are owned by the existing specialist projections.
    if re.search(
        "每(?:袋|车|包|盒|套|组|捆|人)|折算|换算|[一二三四五六七八九十0-9]个?小时|分钟|去重人数|截止(?!时)|截至(?!周末)|时限|另算|只看本周|昨[天日]接|包括上|其余全部|其余均|不重复|送验|只合并|第一季度|第三季度|%|两家|二家的|分别汇总",
        body,
    ):
        return None
    events = tuple(_events(body, domain, entries, clauses, separate_dispatch))
    if not events:
        return None
    question = _question(clauses, entries)
    stage = _stage(domain, events, question, body)
    result = Projection(domain, stage, events)

    def abstain(reason):
        return replace(result, issue=reason)

    if domain == "service":
        events, reason = workweek_scope(events, clauses, question)
        if reason:
            return abstain(reason)
    if domain == "goods" and not stage:
        return abstain("checkpoint")
    subjects = {e.subject for e in events if e.subject}
    requested = set(OWNER.findall(question))
    selected_period = period(question)
    periods = {e.installment for e in events if e.installment}
    if len(periods) > 1:
        requested_periods = {
            e.installment for e in events if e.side == "baseline" and e.installment
        }
        if not selected_period and len(requested_periods) == 1:
            selected_period = next(iter(requested_periods))
        if not selected_period and not MERGE.search(question):
            return abstain("owner")
        if selected_period:
            events = tuple(
                e
                for e in events
                if not e.installment or e.installment == selected_period
            )
            if not events:
                return abstain("owner")
    if len(subjects) > 1 and (
        len(requested) == 1
        or not (
            MERGE.search(question)
            or "全库" in body
            or "合用" in body
            or domain == "stock"
            and "共用" in body
            or "已完成的总量" in question
        )
    ):
        if len(requested) != 1 or any(not e.subject for e in events):
            return abstain("owner")
        events = tuple(e for e in events if e.subject in requested)
        if not events:
            return abstain("owner")
    if not events:
        return abstain("target")
    if len({e.unit for e in events}) > 1:
        return abstain("unit")
    issue = _conditions(clauses, stage)
    if issue:
        return abstain(issue)
    relevant = [
        e
        for e in events
        if domain != "goods" or e.side == "baseline" or not e.stage or e.stage == stage
    ]
    obligations = {e.material for e in relevant if e.side == "baseline" and e.material}
    observed = {e.material for e in relevant if e.side == "evidence" and e.material}
    if obligations and observed - obligations:
        return abstain("material")
    if any(not e.certain for e in relevant):
        return abstain("pending")
    if any(e.side == "unbound" for e in relevant):
        return abstain("scope")
    baseline = [e for e in events if e.side == "baseline"]
    if not baseline:
        return abstain("target")
    if domain == "stock":
        counts = [e for e in events if e.side == "count"]
        moves = [e for e in events if e.side == "movement"]
        # Physical snapshots must refer to the same closing time, even when
        # the user explicitly requests the total across multiple warehouses.
        times = {
            t
            for c in counts
            for t in re.findall(
                "上月|上周|上期|昨日|昨天|本月|本周|本期|今天|今日", clauses[c.part - 1]
            )
        }
        if (
            len(times) > 1
            or any(t.startswith(("上", "昨")) for t in times)
            and re.search("本[周月期]|今天|今日", question)
        ):
            return abstain("inventory")
        if (
            len(counts) > 1
            and len({c.subject for c in counts}) == 1
            and all(c.action == "set" for c in counts)
        ):
            return abstain("inventory")
        if (
            not counts
            or sum(c.action == "set" for c in counts) > 1
            and not MERGE.search(question)
            or len(baseline) != 1
        ):
            return abstain("inventory")
        target = sum(c.amount for c in counts)
        actual = _fold([baseline[0], *moves])
    else:
        if (
            len(baseline) > 1
            and not MERGE.search(body)
            and not CHANGE.search(body)
            and not re.search(
                "应另付|应另收|另计运费|另收一次|得负担|额外负担|需负担", body
            )
            and not re.search("分[为成期]|第.期|分别|另有|二期|二笔", body)
        ):
            return abstain("owner")
        if domain == "goods" and any(e.stage and e.stage != stage for e in baseline):
            return abstain("checkpoint")
        target = _fold(baseline)
        evidence = [e for e in relevant if e.side == "evidence"]
        if domain == "goods" and any(not e.stage for e in evidence):
            return abstain("checkpoint")
        actual = _fold(evidence)
        if target is None:
            return abstain("target")
        if actual is None:
            return abstain(stage if domain == "goods" else "actual")
    if min(actual, target) < 0:
        return abstain("scope")
    return replace(result, target=target, actual=actual, events=events)
