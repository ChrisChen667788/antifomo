"""Bind units and relations to an exact journal before the legacy expression pass.

None means this grammar does not own the sentence. A conflict, on the other
hand, is binding. Neither a classifier nor a verbal parity claim may erase it.
"""

import re
from dataclasses import dataclass
from fractions import Fraction

from enterprise_balance import _NUMBER, _normalized, _number
from enterprise_budget_review import _answer
from enterprise_ledger_graph import _preflight
from enterprise_quantity import Book, Factor, Measure, Unresolved, product
from enterprise_tariff_units import normalize_tariffs

_UNITS = {
    "CNY": "元|人民币|块钱|块|rmb|cny|¥",
    "USD": "美元|美金|usd",
    "HKD": "港币|港元|hkd",
    "EUR": "欧元|eur",
    "SGD": "新币|新元|新加坡元|sgd",
    "JPY": "日元|日币|jpy",
    "GBP": "英镑|gbp",
    "hour": "个工时|人小时|人时|工时|个小时|小时|时",
    "minute": "分钟",
    "person-day": "人天|人日|工日",
    "person-month": "人月",
    "day": "个工作日|工作日|天|日",
    "month": "个月|月",
    "quarter": "个季度|季度|季",
    "year": "年",
    "staff": "个人|人|位|名",
    "shift": "个白班|个班次|个早班|个晚班|个夜班|个中班|班次|白班|早班|晚班|夜班|中班|班",
    "seat": "个账号|个帐号|账号|帐号|个席位|席位|席|个许可|许可|个用户|用户",
    "ratio": "%",
}
_CASH = frozenset(("CNY", "USD", "HKD", "EUR", "SGD", "JPY", "GBP"))
_RESULT = _CASH | {"hour", "person-day", "person-month", "day", "month"}
_UNIT = {s: k for k, v in _UNITS.items() for s in v.split("|")}
_UNIT.update(
    {s: s for s in "套台次件份张场个笔家箱条批组站路端套间节辆点部页门".strip()}
)
_SCALE = dict(zip("十百千万亿", (10, 100, 1000, 10000, 100000000)))


def _pattern(values):
    return "(?:" + "|".join(sorted(values, key=lambda s: (-len(s), s))) + ")"


_COIN = _pattern(
    s for s, k in _UNIT.items() if k in _CASH and s not in ("元", "块", "块钱")
)
_DIM = _pattern(_UNIT)
_EACH = re.compile(rf"每(?P<n>{_NUMBER})?(?P<u>{_DIM})")
_ATOM = re.compile(
    rf"(?P<c>{_COIN})?(?P<n>{_NUMBER})(?P<m>[十百千万亿])?(?P<u>{_DIM})?(?P<per>(?:/{_DIM})*)"
)
_EXCHANGE = re.compile(
    rf"(?P<a>\d+(?:\.\d+)?)?(?P<x>{_COIN}|人[日天]|工日)(?:按|可)?(?:折合?|换算为|兑换|兑|=|按|计|算)(?:人民币)?"
    rf"(?P<b>\d+(?:\.\d+)?)(?P<y>{_COIN}|元|小时|工时)(?:人民币)?"
)
_PLAN = re.compile(
    r"预算|核定|核准|定额|计划|批下|原批|批复|批了|批给|批的|额度|预留|上限|拨了|获批|已批|经费|总盘子|给的是|立项|排了|准了|定了"
)
_DONE = re.compile(
    r"实[耗际付款花投做结计报用]|支出|付[过清了款出]|花[掉去费了]|用[去掉了]|[已应]付|开支|结清|入账|结算|干了|报销|工时合计|消耗|核销|共付|共花|结项|做了|支付|投入|结了|付出|打了|汇出|到账|已录|账单|报账|登记|核报"
)
_AMEND = re.compile(
    "调[高低增减]到|(?:调整|更新|修订)[至为]|调增|上调|(?:批准|批复|正式|已批)增加|补批|追加|加批|调减|下调|削减|调至|改批|调为|追批|增批|调高|调低|缩减|批增|砍掉"
)
_SUB = re.compile(
    "已退|退(?:回)?差价|退还|返还|返款|退款|退回|退了|抵扣|扣除|冲减|红冲|减免|折让|不计工时|不算工时|休息"
)
_PENDING = re.compile(
    r"(?:仍|尚|还)?(?:未|没|待)(?:有)?(?:[结付缴报退补]清?|入[账帐]|记[账帐]|到账|到手|核定|核算|核清|确定|算出|计入|计价|确认金额|定价|开票)"
    r"|(?:金额|税额|工时|尾款|费用|运费|退款|实际|总数|数额).{0,5}(?:在途|审批中|待定|不[明详]|不知道|未知|另算$|另计$|没给|漏[算报记]|没算|没定|在路上|暂缺|不能确定)"
    r"|(?:另有|尚有|还有).{0,8}(?:没定|不详|待确认|暂缺|未算|未定)|(?:只[报给写列]|仅[报列给]|缺少|未提供|没附|没给[出全]|还差).{0,8}(?:实耗|工时|费用|记录|明细|数据|支出|数字|账单)"
)
_META = re.compile(
    "字段|提示语|示例|列名|颜色|字号|界面|红色|改名|筛选|词条|释义|什么意思|定义|露营|聚餐|旅行|红包|旅游|家用"
)
_BOUND = re.compile(
    "不少于|不低于|不超过|至少|至多|上下|大约|差不多|好像|大概|不到|约为|预计|估计|预估|拟付|如果|假设|若是|尚需|预期|或许|可能|不一定|将[会要]|暂估|还要付|申请中|待批|尚未批|未获批|[~～≈<>]|[0-9]多[万千元]|[0-9]到[0-9]"
)
_WORDS = re.compile(
    r"核一下|查一下|看一下|一共|一致|一样|一笔|一批|同一|一下|一并|一律|统一|单一|第[一二三四五六七八九十\d]+[次期批笔段季年轮]|[一二三四五六七八九十\d]+(?:笔|期|阶段|标段|月份|号)(?!每)"
)
_PROJECT = re.compile(
    r"(?<![a-z])([甲乙丙丁a-z]|[a-z]\d+|\d+(?=号))号?(?:项目|工程|标包|标段|合同|订单|工单|门店|子项|公司)|(?:项目|工程|标包|标段|合同|订单|工单)([甲乙丙丁a-z]\d*|\d+)"
)
_PERIOD = re.compile(
    r"(?:20\d\d年|[上本下去今明](?:个?季度|个?月|年度?|期)|第?[一二三四1-4]季度|q[1-4]|(?:1[0-2]|[1-9])月份)"
)
_SPLIT = re.compile(r"[,;。!?、\n]|(?<!\d)\.|\.(?!\d)")


def _canonical(unit):
    return {
        "minute": ("hour", Fraction(1, 60)),
        "quarter": ("month", 3),
        "year": ("month", 12),
        "ratio": ("ratio", Fraction(1, 100)),
    }.get(unit, (unit, 1))


# Track open obligations per object. A later statement can discharge only
# its own key or an unambiguous singular reference to that key.
_ITEM = re.compile(
    r"运费|税款|税额|尾款|加班费|加班工时|安装费|服务费|退款|折扣|工时|差旅费|材料费|附加费|质保金|手续费"
)
_UNCERTAIN = re.compile(
    "还没|未结|待定|待批|在途|未到|没到|未定|没定|未查|没查|未计|漏报|没报|没算|待确认|还在等|待审核"
)
_CLEARED = re.compile(
    r"(?:后来|随后|最终|现在|刚才|刚刚|复核|查明|现已|确认|但).{0,10}(?:已含|已包含|含在|已计入|包括在|已入账|已到账|已结清|不用另付|不收取|免收|无需支付|已取消)"
)
_CONDITIONAL = re.compile(
    "假设|若|假如|如果|要是|一旦|只有|才会|条件是|的话|通过后|到时|尚待|拟按"
)
_RECURRING = re.compile(
    r"(?:每|单|按)(?:个)?(月|季度|季|年)(?:的|度)?(?:预算|额度)|(?:月度|季度|年度)预算"
)


def _settled(text):
    parts = _SPLIT.split(text)
    opened = {}
    for i, clause in enumerate(parts):
        items = set(_ITEM.findall(clause))
        if _CONDITIONAL.search(clause):
            continue
        if _UNCERTAIN.search(clause):
            for key in items:
                opened[key] = i
            continue
        if not _CLEARED.search(clause):
            continue
        if (
            not items
            and len(opened) == 1
            and re.search("这笔|该项|此项|这项|它|该笔|已含在|确认已含", clause)
        ):
            items = set(opened)
        for key in items & opened.keys():
            j = opened.pop(key)
            # Never erase a numerical premise or a second unresolved item.
            if len(_ITEM.findall(parts[j])) == 1 and not re.search(
                r"\d|[十百千万亿]|[一二三四五六七八九]元", parts[j]
            ):
                parts[j] = ""
                if not re.search(r"\d|[十百千万亿]", clause):
                    parts[i] = ""
    return ",".join(parts).replace(",,", ",") if "" in parts[:-1] else text


def _coverage(text):
    if re.search(
        r"(?:全年|年度|年预算|季度预算|半年预算|全期|整年)", text
    ) and re.search(
        r"(?:只|仅)(?:有|算|覆盖|拿到|给出|计入|报|提供|涵盖|记录|统计).{0,5}(?:月|季|天|上半年|下半年)",
        text,
    ):
        raise Unresolved("period")
    if re.search(
        r"(?:等|需|待|须|通过).{0,10}(?:批准|审批|签字|批复|审核|验收|确认).{0,6}(?:再付|再结|才付|支付|打款|拨付|才入账|才退|会退|入账)|(?:款|费|退款|金额).{0,5}(?:还在|尚待|等候|仍在)(?:审批|审核|核定|复核)",
        text,
    ):
        raise Unresolved("pending")
    if (
        re.search("税前|不含税|未税", text)
        and re.search("含税|税后", text.replace("不含税", ""))
        and not re.search("税率|税额|税款|加税|补税|税金|%的?税", text)
    ):
        raise Unresolved("tax")
    cap = _RECURRING.search(text)
    if cap:
        months = {"月": 1, "季": 3, "年": 12}[cap[0].strip("每单按个")[0]]
        durations = re.findall(rf"({_NUMBER})个?(月|季度|年)", text[cap.end() :])
        if len(durations) == 1 and not re.search(
            "按月|按季|按年|每月|逐月|每季|每年|折算|月均|合并预算", text[cap.end() :]
        ):
            count, period = durations[0]
            if _number(count) * {"月": 1, "季度": 3, "年": 12}[period] != months:
                raise Unresolved("period")
    if (
        re.search("包含|已含|含在|算在|算进|计入|算没算|含不含|计没计", text)
        and re.search(
            "不清楚|不确定|没写明|没说|不知道|不详|不明确|尚不知|没法确认|还得问|待确认|未确认|待查|待核|待问|未核|未知|是否已|有没有算|是否含在",
            text,
        )
        and re.search("费|金额|款|账单|支出|实付|成本|已付|支付", text)
    ):
        raise Unresolved("included")
    if re.search("汇率|折算|换算|按几小时|几小时算", text) and re.search(
        "没说|没定|未定|没写|未知|待定|不明确|不清楚|不详|没给|没提供", text
    ):
        raise Unresolved("unit")
    for part in _SPLIT.split(text):
        if re.search("考勤|工时单|出勤|加班时长|工时表|工时记录", part) and re.search(
            "未交|没交|没录|未录|没报|未报|没登记|待补", part
        ):
            raise Unresolved("pending")
        if re.search("预计|预估|可能|计划|打算|拟|或将", part) and re.search(
            "另付|另加|另收|退费|补缴|补付|追加|待付|补交|交纳|会收|会退", part
        ):
            raise Unresolved("pending")
        if (
            _CONDITIONAL.search(part)
            and re.search(
                "付款|支付|实付|将付|才付|到账|结算|入账|退款|批准|获批|尾款|开票|另付|退回|退费|花费",
                part,
            )
            and not re.search("已经|实际已|现已", part)
        ):
            raise Unresolved("pending")
        if re.search(r"退款|返款|退费|退回", part) and re.search(
            "没收到|未收|没收|等审|待批|未批|承诺|答应|尚未退|计划退|等待|预计|在走",
            part,
        ):
            raise Unresolved("pending")


def _guard(text):
    subjects = {a or b for a, b in _PROJECT.findall(text)}
    if len(subjects) > 1 or re.search(
        "另一(?:个)?项目|其他项目|别的项目|不同项目|其他合同|跨项目混", text
    ):
        raise Unresolved("project")
    if re.search(
        r"(?:费用?|工时|账单|金额|尾款|记录|计费|赠金|抵扣)[^,。;]{0,10}(?:正等|还在等|等候|正在核|在核|没交|没提交|等.+才|尚待|要等)|(?:等|待).{1,8}(?:核准|确认|复核|核定)(?:后)?才(?:付|入账|结算)|(?:在核|核实中|还在算).{0,6}(?:抵|扣|费用|赠金|款项)",
        text,
    ):
        raise Unresolved("pending")
    if re.search(
        "(?:明天|下月|下周|下期|[再方]可|以后|之后)才?(?:入账|出账|结清|结算|报价|核费|报账|能核对|知道费用)|等.{0,7}结算单|(?:[费款]|发票).{0,6}还没[报开付]",
        text,
    ):
        raise Unresolved("pending")
    if re.search("只写|只给|只报|仅列|仅报", text) and re.search(
        "没给|缺少|漏报|未给", text
    ):
        raise Unresolved("partial")
    periods = {
        p
        for c in _SPLIT.split(text)
        if re.search(
            r"(?:\d|[零一二三四五六七八九十百千万亿])(?:[万千百亿]?元|万|亿|个?小时|个?工时|人[天日]|分钟|美[金元]|港[币元]|欧元)",
            c,
        )
        for p in _PERIOD.findall(c)
    }
    total = re.search("合并|合计|累计|全年|年预算|总计|总额|总预算|整个项目", text)
    if (len(periods) > 1 and not total) or (
        re.search("全年|年度|整年|全期|全程", text)
        and re.search(
            "只[有给算付拿列看报]|仅[有给算付拿列看报]|前[一二三四五六七八九十\\d]+个月|末季|单季|半年数据",
            text,
        )
    ):
        raise Unresolved("period")
    for line in _SPLIT.split(text):
        if re.search("没有未|无未|没有待|并无未|不存在未|无待|无[其余它]*未", line):
            continue
        if (
            _PENDING.search(line)
            and not re.search("未税|未含税", line)
            and re.search(
                "费用|税|收款|金额|款|支出|结[清算]|报销|工时|垫付|加班|夜班|出账|费|付款|发票|入账|到账|计入|结项|实际|实付|开票",
                line,
            )
        ):
            raise Unresolved("pending")


@dataclass(frozen=True)
class Term:
    value: Measure
    prefix: str
    per: tuple[str, ...]
    end: int


def _extract(text):
    """Lex once. Keep spans so that signs and denominators only bind locally."""
    last = 0
    terms = []
    for m in _ATOM.finditer(text):
        before = text[last : m.start()]
        number, scale, suffix, coin = m["n"], m["m"], m["u"], m["c"]
        if before.endswith("每") and re.match(_DIM, text[m.end("n") :]):
            continue
        if (
            not suffix
            and not scale
            and not coin
            and number in ("一", "二", "三")
            and not re.search("付|花|批|费|和|及|、|[+,]", before)
        ):
            continue
        if suffix == "人" and text[m.end("u") :].startswith("民币"):
            suffix = "人民币"
        unit = _UNIT.get(suffix, _UNIT.get(coin, ""))
        if coin and suffix and _UNIT[coin] != unit and suffix != "元":
            raise Unresolved("unit")
        if coin and suffix == "元":
            unit = _UNIT[coin]
        base, multiplier = _canonical(unit)
        if number.startswith("点") or number.endswith("点"):
            return []
        amount = _number(number) * _SCALE.get(scale, 1) * multiplier
        if not unit and (scale or "万" in number or "亿" in number):
            base = "money"
        per = []
        for each in _EACH.finditer(before):
            key, k = _canonical(_UNIT[each["u"]])
            per.append(key)
            divisor = (_number(each["n"]) if each["n"] else Fraction(1)) * k
            if divisor <= 0:
                raise Unresolved("unit")
            amount /= divisor
        for item in m["per"].split("/")[1:]:
            key, k = _canonical(_UNIT[item])
            per.append(key)
            amount /= k
        terms.append(Term(Measure(amount, base), before, tuple(per), m.end()))
        last = m.end()
    return terms


def _bind_units(terms):
    """A bare number in a list may share its neighbour's unit, never its scale."""
    units = [t.value.unit for t in terms]
    out = []
    for i, t in enumerate(terms):
        u = units[i]
        if u == "money":
            u = next((k for k in units[:1] if k in _CASH), "CNY")
        elif not u:
            if i + 1 < len(terms) and re.fullmatch(
                r"(?:和|与|及|、|以及|,|\+)", terms[i + 1].prefix
            ):
                u = next((j for j in units[i + 1 :] if j in _CASH), "")
            elif i and re.search(
                "税[额款金]?|另付|退款|已付|实付|又付|付了|运费", t.prefix
            ):
                u = out[0].value.unit
            if not u:
                return []
        out.append(Term(Measure(t.value.value, u), t.prefix, t.per, t.end))
    return out


def _exchange(m, rates):
    x, y = _UNIT[m["x"]], _UNIT[m["y"]]
    a, b = Fraction(m["a"] or "1"), Fraction(m["b"])
    if not a or not b or x == y or ((x in _CASH) != (y in _CASH)):
        raise Unresolved("unit")
    if (x, y) in rates and rates[x, y] != b / a:
        raise Unresolved("unit")
    rates[x, y], rates[y, x] = b / a, a / b
    return "折算依据"


def _component(block, target):
    factors = []
    for j, t in enumerate(block):
        dims = t.per
        # Days per person describe a calendar duration for *each* employee.
        # When the target is effort, retain the staff factor to derive
        # person-days. Do not apply that rule to wages or to denominators.
        if (
            target in {"person-day", "person-month"}
            and "staff" in dims
            and any(p.value.unit == "staff" for p in block[:j])
            and not any(p.value.unit in _CASH for p in block)
        ):
            dims = tuple(d for d in dims if d != "staff")
        if (
            j
            and not dims
            and re.search("单价|各|[×*]", t.prefix)
            and t.value.unit in _CASH
        ):
            dims = tuple(v.value.unit for v in block[:j] if v.value.unit not in _CASH)
        factors.append(Factor(t.value, dims))
    return product(factors)


def _reduce(terms, book):
    """Close each connected component at the first dimensionally complete term.

    Rates can occur before or after their counts. A second monetary factor
    starts a fresh posting, never a product between two currency totals.
    """
    pending = []
    for t in terms:
        if pending and _SUB.search(t.prefix):
            raise Unresolved("unit")
        pending.append(t)
        if len(pending) > 8:
            raise Unresolved("unit")
        if len(pending) == 1 and not t.per:
            x = t.value
        else:
            try:
                x = _component(pending, book.plan.unit)
            except Unresolved:
                continue
        if (
            x.unit not in _CASH | {"ratio"}
            and x.unit != book.plan.unit
            and (x.unit, book.plan.unit) not in book.rates
        ):
            continue
        if len(pending) > 1:
            book.note("用数量、单价与计费时长消去对应单位。")
        yield Term(x, pending[0].prefix, (), t.end)
        pending = []
    if pending:
        raise Unresolved("unit")


def _mode(prefix, suffix):
    if _SUB.search(prefix) or re.match(
        "退款到账|(?:已经?|也已)?(?:原路)?(?:退回|退还|退款到账|退给)|不计工时|不算工时",
        suffix,
    ):
        return "subtract"
    if re.search("累计|累付|付完后共|合起来已", prefix):
        return "cumulative"
    if re.search(
        "其中|已含|内含|包括|包含|含材料|由以下|明细为|分项为|明细如下", prefix
    ):
        return "part"
    if re.search("总计|合计|总共|一共|实付总额|净付共|共计", prefix):
        return "total"
    return "add"


def _dimension(text, terms, book):
    cost = book.plan.unit in _CASH
    if (
        cost
        and re.search(r"含税(?:总)?预算|按含税|预算含税", text)
        and re.search(r"不含税|未税|税前", text)
        and not re.search("税率|税[额款金]|另付税|加税|补税|%的?税", text)
    ):
        raise Unresolved("tax")
    if (
        re.search("含税|税后", text)
        and re.search("未税预算|预算不含税|不含税预算", text)
        and not re.search("税率|税额", text)
    ):
        raise Unresolved("tax")
    # An annual cap expressed as a total is not a quoted monthly price.
    if (
        not re.search("按季|按年|折算|月均|合并预算", text)
        and re.search(r"(?:每月|月度|单月)(?:的)?(?:预算|额度)", text)
        and any(t.value.unit == "month" and t.value.value != 1 for t in terms[1:])
    ):
        raise Unresolved("period")
    for t in terms[1:]:
        if (
            t.value.unit in _CASH
            and cost
            and t.value.unit != book.plan.unit
            and (t.value.unit, book.plan.unit) not in book.rates
        ):
            raise Unresolved("unit")


def _post(text, book, terms, *, by_shift=False):
    part = False
    for i, t in enumerate(terms):
        pre, value = t.prefix, t.value
        tail = text[t.end :]
        m = _AMEND.search(pre)
        if m and not _DONE.search(pre[m.end() :]):
            if re.search(
                "未批|待批|申请中|还没批|等批|口头|拟|建议|提议", pre + tail[:6]
            ):
                raise Unresolved("plan")
            sign = (
                0
                if m[0] in ("调至", "改批", "调为") or m[0].endswith(("到", "为", "至"))
                else (
                    -1
                    if m[0] in ("下调", "调减", "削减", "调低", "缩减", "砍掉")
                    else 1
                )
            )
            book.amend(
                value,
                sign,
                confirmed=bool(
                    re.search("生效|批准|核定|正式|批复|获批", pre + tail[:8])
                ),
            )
            continue
        if (
            _PLAN.search(pre)
            and not _DONE.search(pre)
            and not re.search("按预算|占预算|预算的", pre)
        ):
            return None
        if value.unit == "ratio":
            if (
                re.search("税率|加税|税费|另加|上浮|加收", pre)
                or re.match("的?税", tail)
            ) and book.actual:
                if re.search("已含税|含税实付|实付含税", text):
                    return None
                book.note("按计税基数另计税费或附加费。")
                value = Measure(book.actual.value * value.value, book.plan.unit)
            elif re.search("折扣|优惠|减免|打折|下浮", pre) and book.actual:
                book.note("按已知比例扣减原金额。")
                book.post(
                    Measure(book.actual.value * value.value, book.plan.unit), "subtract"
                )
                continue
            elif re.search(
                "占|预算的|执行率|按.{0,4}(?:批复|批准|预算)|预付|首[款付]|尾款|进度款",
                pre,
            ):
                book.note("以已生效预算为比例基数。")
                value = Measure(book.plan.value * value.value, book.plan.unit)
            else:
                return None
        mode = _mode(pre, tail)
        if (
            mode == "total"
            and re.search("实际合计|本段合计|另合计", pre)
            and book.actual
            and by_shift
        ):
            mode = "add"
        if mode == "part":
            part = True
        elif part and mode == "add" and not re.search("另|又|再|额外|追加", pre):
            mode = "part"
        else:
            part = False
        book.post(value, mode)
    return book.close(bool(re.search("全部明细|分别为|由.+组成|明细为|分项为", text)))


def _joint_claim(text):
    """One explicit amount shared by two labels is a claim, not a recomputation."""
    if _BOUND.search(text) or re.search(
        "未结|未批|不一致|未计入|未入账|待确认|另计|尚欠|没付|还差|超支|不含税|多个项目|未支付|没结|未到账|在途|不对|说是|否认|不等|误以为|其实|没批|只是|应该|待批|未付|没按|没能",
        text,
    ):
        return None
    span = rf"(?:{_NUMBER})[十百千万亿]?(?:个?工时|小时|人日|人天|万元?|元|美金|美元|千元|亿)"
    joint = rf"(?:核准|原批|获批|批复|批准|预算|计划)(?:和|与|及|、)(?:实际(?:支出|工时|投入|支付)?|实耗|实付|实做)(?:都|均|一起|共同)(?:记了|为|是|算作|登记为|写了|用了|花了|花费){span}"
    full = rf"(?:按|依照|依)(?:核准|获批|批复|原批|批准)(?:的)?{span}(?:整|全额|正好|如数|刚好)*(?:已)?(?:结清|付清|核销完成|用完)"
    if not re.search(f"{joint}|{full}", text):
        return None
    if (
        len(
            [
                t
                for t in _extract(_WORDS.sub("·", text))
                if t.value.unit in _RESULT | {"money", "ratio"}
            ]
        )
        != 1
    ):
        return None
    clause = next(
        (c for c in _SPLIT.split(text) if re.search(f"{joint}|{full}", c)), text
    )
    if re.search("另[收付算加]|差[额了]|多花|补收|是否|能否", text) or re.search(
        "退款(?!联调|接口|流程|页面)|还没|没有|不按|未按|能按|能否|吗", clause
    ):
        return None
    if re.search(
        "不属|无法核实|未核实|另有.{0,8}(?:费|账|退款|未|待)|不确定|并非|实际上没|假设|举例|没有按|没照|试着|如能|已经否定",
        text,
    ):
        return None
    return _answer("equal", basis="同一数额明确用于批准数和已结实耗"), [
        "按明确共用的单一数额识别相符陈述，未独立复算金额。"
    ]


def _late_plan(text):
    parts = _SPLIT.split(text)
    bases = [
        i
        for i, p in enumerate(parts)
        if _PLAN.search(p) and _ATOM.search(p) and not _DONE.search(p)
    ]
    if len(bases) != 1 or not bases[0] or _AMEND.search(text):
        return None
    i = bases[0]
    if re.search("之前|起初|当时|原先|假如|口头|拟|待批|未批", parts[i]):
        return None
    return ",".join([parts[i], *parts[:i], *parts[i + 1 :]])


def _business_units(text):
    # The same staff count scopes a second explicitly distributive activity.
    staff = re.findall(rf"({_NUMBER})(?:名|位|人)(?![天日时月])", text)
    if len(staff) == 1 and re.search("每人|各自|每位", text):
        text = re.sub(
            rf"(?:又|还|再|另)各([^,;。]{{0,6}}?)({_NUMBER})次,?每次(?:用|需|耗时)?半天",
            rf"另有{staff[0]}人每人\1\2次每次0.5天",
            text,
        )
    # A count of exported rows is metadata unless priced or used as a rate.
    text = re.sub(
        rf"(?:导出|列出|分成|汇总)({_NUMBER})(?:组|条|笔|项)(?=实耗|支出|工时|付款|实际)",
        "分列",
        text,
    )
    text = re.sub(
        rf"((?:{_NUMBER})(?:小时|工时|人日|人天))[^,。]{{0,3}}(?:重复登记|重复记录|重复填报|重复计入|多记).{{0,5}}(?:已剔除|已冲销|已扣除)",
        r"扣除\1",
        text,
    )
    # Explicit contract shares have a usable base only if contract and cap
    # agree. Shares of an unknown balance are not independently additive.
    contract = re.search(
        rf"合同(?:总价|总额|金额)(?:为|是)?(({_NUMBER})[万千亿]?元?)", text
    )
    if contract and re.search("合同额的|按合同价", text):
        amounts = _extract(text)
        if (
            len(amounts) > 1
            and amounts[0].value == amounts[1].value
            and _PLAN.search(amounts[1].prefix)
        ):
            text = text[amounts[0].end :]
            text = re.sub(
                r"([一二三四五六七八九\d])成",
                lambda m: str(int(_number(m[1]) * 10)) + "%",
                text,
            )
            text = re.sub(r"合同(?:总价|额|价)的?", "预算的", text)
            text = re.sub(r"(?<=付)(?=\d+%)", "预算的", text)
    return text


def _compute(text):
    text = re.sub(
        r"给了(?=[零一二三四五六七八九十百千万亿\d.]+个?(?:人天|小时|工时|人日))",
        "核定",
        text,
    )
    if not _PLAN.search(text) or not re.search(
        r"\d|[零一二三四五六七八九十百千万亿]", text
    ):
        return None
    if _META.search(text) or re.search("仅供|假定|示意|例如|引用|举例|这个例子", text):
        return None
    text = _settled(text)
    _coverage(text)
    claim = _joint_claim(text)
    if claim:
        # Check every monetary clause, but a separate non-financial project
        # (e.g. access for another client) does not share this comparison.
        _guard(
            "。".join(
                c
                for c in text.split("。")
                if _PLAN.search(c)
                or re.search(
                    "金额|税|未结|支付|款项|费用|运费|工时|实耗|未报|另计|欠款|没结", c
                )
            )
        )
        return claim
    if not _DONE.search(text):
        return None
    rates = {}
    # A currency can be the denominator of an exchange rate, not a charge.
    text = re.sub(
        rf"每({_COIN})(?:折合?|兑|按|计|为)?(?=\d+(?:\.\d+)?元)", r"1\1折", text
    )
    text = _EXCHANGE.sub(lambda m: _exchange(m, rates), text)
    text = normalize_tariffs(_business_units(text))
    _guard(text)
    if re.search("上午|下午|凌晨|夜里", text) and re.search(r"\d+点|:\d+", text):
        return None
    # A separately priced charge is resolved only if an amount is attached.
    text = re.sub(
        rf"另[算计](?=(?:为|了)?(?:{_NUMBER})(?:万?元|万|美元|人民币))", "另付", text
    )
    # Preserve the independent completeness check used by the existing tariff
    # reader. It cannot issue a numeric verdict or override a unit conflict.
    conflict = _preflight(text)
    if conflict and conflict["status"] == "ambiguous":
        return conflict, ["暂停合并。" + conflict["basis"] + "。"]
    # Open-ended evidence belongs to the completeness and specialised
    # tariff readers, not to a closed expression. Scope checks above still win.
    if _BOUND.search(text) or re.search(
        r"没(?!有别的|有其他|有额外)|尚有|还[等在]|要等|得看|不清楚|待定|未[定明登查]|在途|另结|[漏缺]报|核账|在审|申请单|预付|欠款",
        text,
    ):
        return None
    # No implicit rates for tiered pricing, ordinal time windows, invoices
    # or list prices. Those have a dedicated reader with their own bases.
    if re.search(
        r"折(?!算依据|旧)|[:：]\d|半[天日小]|[天日个]半|[毛角]|分钱|减去|比(?:原|计划|预算)(?!差几)|免单|封顶|起步|超出部分|阶梯|档位|前\d+|剩余部分|[零一二三四五六七八九]万[一二三四五六七八九](?![千百十])|[/+\-]\d|不是|并非|不算这|不用付|假如|赠|白送|免费|发票|退票|[剔去]除|[增减]项|核减|取消|删掉|每[百千万]|第[一二三四五六七八九十\d]+(?:个?月|季度|天)",
        text,
    ):
        return None
    text = _WORDS.sub("·", text)
    raw = _extract(text)
    # Reorder entire clauses only when there is one unambiguous late base
    # and no intervening amendments. This keeps signs and suffixes local.
    if raw and len(raw) > 1 and not _PLAN.search(raw[0].prefix):
        reordered = _late_plan(text)
        if reordered is not None:
            text = reordered
            raw = _extract(text)
    terms = _bind_units(raw)
    if (
        len(terms) < 2
        or not _PLAN.search(terms[0].prefix)
        or terms[0].per
        or terms[0].value.unit not in _RESULT
    ):
        return None
    if (
        re.search("实际|付|花|实耗|支出", text[terms[-1].end :])
        and not _DONE.search(text[terms[0].end : terms[-1].end])
        and not re.search("结清|已经?付|付清|付款|入账", text[terms[-1].end :])
    ):
        return None
    if not _DONE.search(text[terms[0].end :]) and not re.search(
        "实[耗际付款花]|开支|花|支出", terms[1].prefix
    ):
        return None
    if re.search(
        r"(?:[另又再]付|追加|退还|减免|[另补]收|另计|另算|实付|另加)(?:了)?(?:[一笔]*[^\d,;。!?]{1,6})?(?:$|[,;。!?])",
        text[terms[-1].end :],
    ) and not re.search("全部结清|结清了", text):
        return None
    book = Book(terms[0].value, rates=rates)
    if any(
        _PLAN.search(t.prefix)
        and not _AMEND.search(t.prefix)
        and not _DONE.search(t.prefix)
        and t.value.unit != "ratio"
        for t in terms[1:]
    ):
        return None
    per = any(t.per for t in terms)
    if (
        not per
        and len(terms) > 2
        and any(t.value.unit not in _RESULT | {"ratio"} for t in terms)
    ):
        return None
    if not per and len({t.value.unit for t in terms} & {"person-day", "day"}) == 2:
        return None
    if (
        re.search(r"每人[天日]|个人天|个人日|每[日天]", text)
        and any(t.value.unit == "person-day" for t in terms)
        and not rates
    ):
        return None
    if (
        not per
        and len(terms) > 2
        and any(
            x.value.unit in ("month", "day", "hour", "person-day") for x in terms[1:]
        )
        and book.plan.unit in _CASH
    ):
        return None
    if any(
        x.value.unit == "staff" and re.search(r"合计|总计", text[x.end : x.end + 6])
        for x in terms
    ):
        return None
    if (
        re.search(r"[一二三四五六七八九十](?:个|位|名|张|次)|多个|几[个张]", text)
        and not per
    ):
        return None
    _dimension(text, terms, book)
    if (
        len(terms) == 2
        and not terms[1].per
        and terms[1].value.unit not in _RESULT | {"ratio"}
    ):
        return None
    # A second base, tariff or subtotal must be accounted for explicitly.
    if (
        re.search(
            "报价|原价|按原|分摊|含在|重叠|包干|加班费率|折算成|[0-9]成|套餐|余下|汇率|分期比例",
            text,
        )
        and not rates
    ):
        return None
    # Incomplete products are handed off to the specialised stepped/pooled
    # tariff grammar. A complete product of incompatible unit types is unsafe.
    try:
        postings = list(_reduce(terms[1:], book))
    except Unresolved:
        if len(terms) > 3 and any(
            x in text for x in ("合计", "各", "都按", "每个", "分别", "每季", "每页")
        ):
            return None
        raise
    if any(t.value.unit not in _RESULT | {"ratio"} for t in postings):
        return None
    if (
        len(postings) > 1
        and not any(t.value.unit == "shift" for t in terms)
        and any(
            re.search("合计|总计", t.prefix)
            and re.search(r"[\u4e00-\u9fff]{2}合计", t.prefix)
            for t in postings
        )
    ):
        return None
    status = _post(
        text, book, postings, by_shift=any(v.value.unit == "shift" for v in terms)
    )
    if status:
        return _answer(status), book.steps
    return None


_QUESTIONS = {
    "included": (
        "分项与合计的包含关系不确定",
        "请确认这笔费用是否已包含在合计中，避免重复入账。",
    ),
    "project": ("项目范围不同", "请确认计划和实际发生额是否属于同一个项目及标包。"),
    "period": ("账期覆盖范围不同", "计划和实耗分别覆盖哪些月份或结算周期？"),
    "tax": ("税费口径不一致", "计划和实付各自是否含税，未计税额是多少？"),
}


def resolve(raw):
    text = _normalized(raw).replace(" ", "")
    try:
        return _compute(text)
    except Unresolved as exc:
        code = exc.args[0]
        if code in _QUESTIONS:
            basis, prompt = _QUESTIONS[code]
            answer = _answer("ambiguous", basis=basis)
            answer["clarify"] = prompt
        else:
            answer = _answer(code)
        return answer, ["暂停合并。" + answer["basis"] + "。"]
