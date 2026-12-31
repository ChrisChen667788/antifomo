"""Small offline character model for unresolved fact roles, not amounts.

Prototype vectors and calibration examples are public synthetic phrases. The
in-memory model indexes them once. Never cache queries or put them in logs.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

TRAIN = {
    "target": "承诺至少|保底做到|考核门槛|目标是|签约应收|约好交付|合同要求|本期应收|约定数量|年度指标|底线为|应当完成|协议写明|需要达到|约好做|规定要交|预定交货|任务指标|最低标准|服务配额|合同写的是|考核线为|订单要货|认领的任务|当月任务|契约上写着|应交付|要供|应当收回|计划收回|上限为|要求做满|签单量为|原订购|计划回款",
    "actual": "实际收到|已到账|款已收妥|进账|已入账|已收齐|钱已打来|实际签收|已送达|收妥了|接收了|仓管已点收|银行入账|已交货|完成了|已经完成|已经做完|已做完|已回笼|资金回笼|回笼了|净回笼|交割完毕|已验收|真正落地|已履行|已执行|已经交清|落袋了|实际落袋|实际做了|完结了|交到客户手里|客户付清|已履约|本周又收到|汇来|回了款|已兑现|结项完成|实打实拿到|实到",
    "reverse": "退回了|开红票冲减|退款|撤销了|又退了|客户退货|已原路退回|被拒收|扣回了|退还|红字冲掉|后来退了|重复计入|剔除了|少算了|减掉|核销冲回|退了|撤单|反向冲账|从中划走|中途作废|要减去|退给客户|已退还|退回客户|不合格|已扣除",
    "pending": "还在等|下期预计|打算交|预计完成|预计到账|尚未交货|还未收到|没有到账|未收|等待验收|还没有做|等审批|尚未入账|还没付|计划明天交|在途|待到账|口头答应|还没确认|预估能收|还未完成|待执行|尚未做完|下个月交|不确定|也许能做|如果到账|若能送达|打算完成|明天能收|下周会做|待验收|预计送达|准备交付",
    "other": "上期已收|不在本单|用作参考|旧项目收过|另一张单据|不计入|别的合同|其他客户|去年的|去年已完成|上月完成|本月开票|报价单列出|台账备注|成本|税额|同类项目|另一个仓库|客户另有|总价参考|保证金|订单号|含税运费|顺便说|往期结余|其他地区|回款字段|例子|显示为|合同之外",
}
CAL = {
    "target": "保底做足|承诺交付|合同规定至少|协议要求|任务量是|最低门槛|签约目标|本期指标是|考核标准为|合约写明|交货配额|本月应收款|要求兑现|需要完成|任务为|承诺要达到|约好交货|考核定在",
    "actual": "本月已回笼|确实到账|这周已送达|累计点收|已经执行|已实际交货|对方已汇来|资金已入账|已完成了|今天收到|现已履约|已落袋|实打实回笼|今天已收妥|总共收妥|交付完毕|已经兑现|本期已交清|银行已收款|已经验收|已实际做完|周一已做|实签|验过收了|已经汇来|交清了|结单了|实际办完|实际回笼|现已完结",
    "reverse": "红票冲掉|拒收了|已退款|原路退还|剔除重复的|重复录入|已经退回|作废了|冲回了|被扣除|退回去|退了一共|当场退货|退给了|被退单|退换掉|已退回给甲方|从中扣回",
    "pending": "下月预计到账|待确认|尚未签收|可能做完|没有入账|还未验收|钱还在途|明天预计交|预计能做完|还没打来|下周预计送达|未执行|尚未到账|如果明天送达|还没兑现|要是收妥|预计会回笼|说好下周完成",
    "other": "去年已收|不计入这单|旧合同已付|其他订单|这单税额|往期的|上一年度已收|只是参考|其他部门|去年收入|上月做完|订单号码|个人收款|模拟显示|过往案例|假设已收到|别家客户|上期回款",
}


def vec(t):
    t = re.sub(r"[^\u3400-\u9fff]", "", t)
    c = Counter(t[i : i + n] for n in (1, 2, 3) for i in range(len(t) - n + 1))
    size = math.sqrt(sum(n * n * len(k) for k, n in c.items()))
    return {k: n * math.sqrt(len(k)) / size for k, n in c.items()}


def vote(x, index):
    totals = {}
    for key, pool in index.items():
        best = sorted(
            (sum(v * row.get(token, 0) for token, v in x.items()) for row in pool),
            reverse=True,
        )
        totals[key] = 0.75 * best[0] + 0.25 * best[1]
    (key, top), (_, second) = sorted(totals.items(), key=lambda z: -z[1])[:2]
    # Account for ambiguity between the nearest two roles, not just similarity.
    score = 0.65 * top + 0.35 * (top - second)
    return key, score


def bucket(score):
    return int(score >= 0.30)


@lru_cache(maxsize=1)
def fit():
    index = {k: [vec(s) for s in rows.split("|")] for k, rows in TRAIN.items()}
    correct = Counter()
    total = Counter()
    for k, rows in CAL.items():
        for s in rows.split("|"):
            best, score = vote(vec(s), index)
            group = bucket(score)
            correct[group] += int(best == k)
            total[group] += 1
    return index, tuple(
        (total[i], correct[i], (correct[i] + 1) / (total[i] + 2)) for i in range(2)
    )


@dataclass(frozen=True)
class Prediction:
    role: str
    band: int
    confidence: float
    admit: bool


def predict(text):
    index, stats = fit()
    key, score = vote(vec(text[-12:]), index)
    band = bucket(score)
    support, _, confidence = stats[band]
    return Prediction(
        key, band, confidence, score >= 0.30 and support >= 20 and confidence >= 0.90
    )


def assist(relation):
    """Only fill an unbound role within a verified unit. Do not generate a number."""
    if (
        relation is None
        or relation.issue
        or relation.domain not in ("goods", "income", "service", "quote")
    ):
        return relation
    rows = list(relation.facts)
    if len(rows) < 2:
        return relation
    for i, row in enumerate(rows):
        if (
            row.role != "other"
            or not row.before
            or row.unit == "%"
            or not any(
                v.unit == row.unit and v.role in ("actual", "target")
                for v in rows
                if v != row
            )
        ):
            continue
        if re.search(
            "未|没|不|若|如果|预计|尚|计划|意向|可能|假|准备|估计|有望|争取|例|下周|将|待|下月|据说|安排|上期|上月|去年|退|含|折|每|冲减|红字|另单|别的|错误|重复|作废|取消|应当|承诺|审批|暂|拟|说好|或|前提|希望|只要|大概|还需|可|约定|审批",
            row.before + row.after,
        ):
            continue
        p = predict(row.before)
        if p.admit and p.role in ("target", "actual"):
            if p.role == "actual" and not re.search(
                "已|实|落袋|回笼|汇来|送达|点收|到账|完成|了$", row.before
            ):
                continue
            if p.role == "target" and any(a.role == "target" for a in rows):
                continue
            rows[i] = replace(row, role=p.role)
    return replace(relation, facts=tuple(rows))
