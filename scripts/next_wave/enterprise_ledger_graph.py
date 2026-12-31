"""V20 local ledger. Bind quantities to units and roles before evaluating either side.

No inferred exchange rates, balancing by trial signs, or query-derived output.
"""

import re
from dataclasses import dataclass, field
from fractions import Fraction

from enterprise_balance import _INEXACT, _NUMBER, _normalized, _number
from enterprise_budget_review import _answer
from enterprise_itemized import _SPAN, _half

_PLAN = re.compile(
    r"预算|计划|原定|原排|额度|原批|获准|批(?=[零一二三四五六七八九十0-9])|审批通过|批给|核给|批下来|批下|获批|批复|批了|批的|批准|核定|核了|核准|核的|给了|给的|留了|预留|留的|立项|总盘子|排了|安排了|经费|锁定的|限额"
)
_ACTUAL = re.compile(
    r"支出|实[付际耗记录报结做填支花]|付|款|支了|报了|花|刷|结了|结算|结清|决算|记了|登记|入账|封账|扣了|扣款|耗|用了|用掉|干了|做了|签认|签了|原价|投入|收了|收取|打卡|工时表|工时单|播了|列支|打了|用时|另收|另记|另加|账单|工时封账|考勤|结单|合付|净额|总费用|标价|填了?|记了|实做|完工|全结|工资|锁定|账已关|打卡|核销|薪酬|账已|收口|转账|领了?|实发|停了|录了|实测|跑了|记入|发了|总共花了|付清|定金|结账|实际计费|最后收|结单|交了"
)
_MORE = re.compile(
    r"新增|增项|调高|提高|调增|追加|多给|增批|上调|转回|转入|调入|调进|挪入|拨入|划入|增拨|增加|追批|补批|再批|又批(?!准)|加批|再给|挪过来|加拨|补了|多批|加了"
)
_LESS = re.compile(
    r"减项|核减|调低|降低|下调|调减|削减|减掉|砍掉|划给|划走|划出|调出|转出|转给|减拨|挪出|挪给|扣减|减少|收回|减了|调给|拨给"
)
_RESET = re.compile(
    r"(?:调[整减增高低]?|改|降|升|提高|压缩|削减|改定|变更|修订|核减)(?:到|至|为|成)|重新核定|最终批复|最新批复|最后批了"
)
_CREDIT = re.compile(
    r"退[还回了款费给票来掉]|退货|退差价|返款|返[还款现回]|优惠|减免|立减|折让|冲[销减回抵]|抵扣|抵掉|抵了|抵减|拿回|剔除|去掉|多记|误挂|重复[计记]|退$|扣除|减去|折扣|减了|重复录"
)
_INCLUDED = re.compile(
    r"其中|含有|已含|包含|包括|内含|里含|里面含|含了|已计入|算在|含(?:了)?(?:首付|定金|预付|运费|手续费)"
)
_TOTAL = re.compile(
    r"累计|累付|合计|总计|共计|总共|一共|净支出|净额|总额|总支出|总实耗|总工时|合起来|加起来|汇总"
)
_GAP = re.compile(
    r"待[批定审付结报补退核查入确清发]|在途|尚未|仍未|未[批确核定完齐报付入收结签知明出计抵清退对决发记]|还[没在缺欠需要]|没[报确认批记定写盘出核法录付到账列给附标退结拆补入算查]|没有[定给结付写标记批算核拆]|漏[记报算]|缺[失了少]|不[知明详清确定齐]|空着|空白|说不|不完整|找不到|看不出|丢了|在等|疑似|暂[估记按]|草稿|预[计测估]|可能|审批中|申请中|拟[调增减]|办理中|处理中|尚欠|待摊|另算|退货中|退款中|仍在|核对中|重复吗|是否[含计重]|是否有(?:重复|退款|遗漏|计入|另付)|含不含|算没算|要再付|将[退付]|准备[退付]|下月[退付]|在路上|不一致的|多退少补|迟迟|未知|有待|尚需|正[在办]|还是[按算]|没法"
)
_OUTSIDE = re.compile(
    r"回款|(?<!验)收款|退给客户|收入|利润|销售额|毛利|报价单|转化率|达成率|借贷|人数目标|营业额|应收|同比|环比|每期分别|只看第|逐期|各期分别|逐阶段|单看|不考虑|先不算|忽略|不算在|排除|假设|如果|预计投入|只[有列算]部分|仅[有列算]|执行率[为是]?\d|\d[eE][+-]?\d|[+-]\d|\d{30}"
)
_HOLD = re.compile(
    r"质保金|尾款待|保证金|押金|暂扣|扣留|留置|冻结|保留款|暂留|预授权|代扣|扣下"
)
_FEE = r"运费|手续费|服务费|税款|税费|附加费|差旅|邮费|尾款|杂费|费用|其他支出"
_N = rf"(?:{_NUMBER})"
_UNIT = r"万美元|万欧元|万港元|万港币|万新元|万元|万块|美元|欧元|新元|加元|澳元|日元|泰铢|英镑|瑞郎|韩元|港币|港元|人民币|元|块(?!怎么|如何|要|钱的|加|合|一[起共]|分别)|个?人[日天周]|个?小时|个?工时|人时|分钟|个?(?:实例|设备|机器|机时|计费)小时|%|成|万(?![件张条人次份单台新英日])"
_MEASURE = re.compile(rf"({_N})({_UNIT})")
_LIST = re.compile(
    r"(\d+(?:\.\d+)?(?:[和、及与]\d+(?:\.\d+)?)+)(个?小时|工时|分钟|人[天时日]|元|美元|欧元|万[元]?)"
)
_CLOCK = r"(\d{1,2})(?:点|:)(半|\d{1,2})?分?"
_INTERVAL = re.compile(
    _CLOCK
    + r"(?:一直)?(?:[值用干忙录拍停开跑]到|工作到|至|到|-|~)(次日|第二天)?(?:凌晨|上午|下午|晚上)?"
    + _CLOCK
)
_COUNT = r"平方米|立方米|公斤|千克|公里|千米|桌|册|袋|瓶|节|箱|盒|包|桶|卷|米|吨|套|盏|辆|块|杯|套|台班|架|张|根|间夜|人天|小时|小组|人(?![天日时])|位|名|趟|车|件|场|份|套|台|次|天|张|笔|组|班|节|条|箱|批|单|本|轮|期|个月|月|晚|页|家|间|公里|个"
_PRODUCT = re.compile(
    rf"({_N})个?({_COUNT})([^,。;、\d一二三四五六七八九十]{{0,6}}),?(?:每(?:个)?({_COUNT})|各(?:自)?|单价)([^,。;、\d]{{0,7}})$"
)
_DAY = re.compile(
    rf"(?:每|一|1)(?:个)?(人[日天周]|天|工作日)(?:按|算|计|为|折合|折|等于|净干|工作)?({_N})个?小时"
)
_TIER = re.compile(
    rf"(?:首|前|起步)({_N})(小时|公里|件|天|次)[^\d,。]{{0,7}}({_N})元[,。]?(?:超|续|之[外后])[^\d,。]{{0,7}}每\2[^\d,。]{{0,4}}({_N})元[,。][^\d,。]{{0,9}}({_N})\2"
)
_FX = re.compile(
    r"(?:每|(?<![\d.])1)(美元|欧元|新元|加元|澳元|日元|泰铢|英镑|瑞郎|韩元|港币|港元)(?:按|兑换|折合|折|兑|=)?(\d+(?:\.\d+)?)元(?:人民币)?"
)
_SCALE = {
    "万元": 10000,
    "万": 10000,
    "万块": 10000,
    "分钟": Fraction(1, 60),
    "成": Fraction(1, 10),
    "%": Fraction(1, 100),
}
_LABEL = {
    **dict.fromkeys(("万元", "元", "块", "人民币", "万", "万块"), "cash"),
    **dict.fromkeys(("小时", "人时", "工时", "分钟"), "time"),
    "人天": "day",
    "人日": "day",
    "人周": "week",
    "%": "rate",
    "成": "rate",
    "港元": "港币",
}


class Unclear(Exception):
    """A recognized ledger contains evidence that prevents settlement."""


@dataclass(frozen=True)
class Term:
    value: Fraction
    unit: str
    before: str
    after: str


@dataclass
class Ledger:
    steps: list[str] = field(default_factory=list)
    budget: Fraction | None = None
    actual: Fraction | None = None
    included: Fraction = Fraction()
    charges: int = 0

    def note(self, label):
        if label not in self.steps:
            self.steps.append(label)

    def change(self, term, sign, replace):
        if self.budget is None:
            raise Unclear("plan")
        delta = term.value
        if term.unit == "rate":
            delta *= self.budget
        self.budget = delta if replace else self.budget + sign * delta
        if self.budget < 0:
            raise Unclear("plan")
        self.note("采用修订后额度" if replace else "按方向增减额度")

    def record(self, value, kind):
        base = self.actual or Fraction()
        if kind == "part":
            self.included += value
            if self.included > base:
                raise Unclear("sum")
            self.note("剔除合计内已含分项")
            return
        if kind == "credit":
            if value > base:
                raise Unclear("sum")
            self.actual = base - value
            self.note("扣除已确认抵减")
            return
        if kind == "checkpoint":
            if value < base:
                raise Unclear("sum")
            self.actual = value
            self.note("以累计数替代前期明细")
        elif kind == "total":
            if value != base:
                raise Unclear("sum")
            self.note("复核明细与合计")
            return
        else:
            self.actual = base + value
        self.charges += 1
        self.included = Fraction()
        if self.charges > 1:
            self.note("合并独立实耗")


_REVERSE = re.compile(
    rf"每({_COUNT})(?:按|收|计费|计|结算|单价)?({_N})元,?(?:实[际购]|最终|总共|一共|共|按|总计|已|实际采购|采购|购入|收|结算|结|买|印|发|做|了|付|支付|订|送|用了|运|租|跑|加工){{1,6}}({_N})\1"
)
_COMMON = re.compile(
    rf"({_N})({_COUNT})(?:[,、和及]|又|再|另|加上)(?:第.{{1,2}}批|后|又|补|了|再|另|加|买|印|做|购|订|发|送|运|跑|生产|追加|共){{0,6}}({_N})\2,?(?:都|统一|均|全|一律|按){{0,3}}每\2"
)
_STAFF_DAYS = re.compile(
    rf"({_N})个?(?:人|位|名)[^,。;\d]{{0,6}}?(?:各|每人)(?:带|工作|上|干|做|值班|去了|出勤|实记|实做|花|用|了){{0,4}}({_N})个?整?天"
)
_WEEKDAYS = re.compile(
    r"(?:周|星期)([一二三四五六日天])(?:到|至)(?:周|星期)([一二三四五六日天])每天"
)
_SHIFT = re.compile(rf"({_N})天每天({_N})(?:个?人|位|名)")
_CN_CLOCK = re.compile(
    r"([一二三四五六七八九十零]+)点(半|[一二三四五六七八九十零]+分)?(?=.{0,8}(?:到|至)|[,。;?!]|$)"
)


_RETURNED = re.compile(
    rf"(?:退掉|退回|退货|原价退[了回]|发现|其中|有|退了)({_N})({_COUNT})[^,。;\d]{{0,8}},?(?:按|以)?原价(?:退[掉了回货还]|退款)"
)


# Quantities and rates carry independent scale factors. Reduce a matched pair
# to the equivalent per-unit rate *before* lexical money extraction.
_MULTIPLIER = {"": 1, "十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}
_VOLUME_UNIT = (
    "条|页|件|套|个|张|次|瓶|米|份|块|册|本|笔|单|人次|字|行|分钟|小时|公里|公斤|兆|台"
)
_VOLUME = rf"(?P<count>\d+(?:\.\d+)?)(?P<scale>[十百千万亿]?)(?P<kind>{_VOLUME_UNIT})"
_RATE_START = rf"每(?P<base>[十百千万亿]|\d+)?(?P<kind>{_VOLUME_UNIT})(?:按|收|结算|计费|计)?(?P<price>\d+(?:\.\d+)?)元"
_RATE_END = _RATE_START.replace("(?P<kind>" + _VOLUME_UNIT + ")", "(?P=kind)")
_AFTER_VOLUME = re.compile(
    _VOLUME
    + r"(?:结清|已付清|收取|计费|开票|实付|结算|按|全部|的|了|[,。;]){0,5}"
    + _RATE_END
)
_BEFORE_VOLUME = re.compile(
    _RATE_START
    + r"(?:结清|收取|实付|实际|计费|已|结算|本期|数量|共|一共|账单上|账单|为|按|用了|了|[,。;]){1,7}"
    + _VOLUME.replace("(?P<kind>" + _VOLUME_UNIT + ")", "(?P=kind)")
)
_COIN = re.compile(r"(\d+(?:\.\d+)?)(毛钱?|角钱?|分钱)(?!钟)")


def _decimal_text(n):
    # All factors have finite decimal expansions. Refuse repeating rates
    # instead of rounding to cents (or comparing a fraction as two numbers).
    n = Fraction(n)
    for places in range(20):
        if n.denominator == 1:
            text = str(n.numerator).zfill(places + 1)
            return text[:-places] + "." + text[-places:] if places else text
        n *= 10
    raise Unclear("unit")


def _tariffs(q, ledger):
    def line(m):
        volume = _number(m["count"]) * _MULTIPLIER[m["scale"]]
        base = m["base"] or ""
        divisor = _number(base) if base.isdecimal() else _MULTIPLIER[base]
        if divisor <= 0 or (
            volume.denominator != 1
            and m["kind"] not in ("米", "分钟", "小时", "公里", "公斤", "兆")
        ):
            raise Unclear("unit")
        ledger.note("统一用量与单价的计费单位")
        value = volume * _number(m["price"]) / divisor
        return "实际计费" + _decimal_text(value) + "元"

    def coins(m):
        ledger.note("统一元角分")
        return _decimal_text(_number(m[1]) / (100 if m[2][0] == "分" else 10)) + "元"

    q = _COIN.sub(coins, q)
    q = re.sub(
        rf"(\d+(?:\.\d+)?)元(?:一|1)({_VOLUME_UNIT})(?=(?:结清|买了|支付|采购|付了|结了))",
        r"每\2\1元",
        q,
    )
    if not re.search(r"原价退|按原价|阶梯|打包|起步|不足|向上取整|进位", q):
        q = _AFTER_VOLUME.sub(line, q)
        q = _BEFORE_VOLUME.sub(line, q)
    return q


def _products(q, ledger):
    q = _tariffs(q, ledger)

    if re.search("原价退|按原价", q):
        paid_back = re.search(
            "已(?:经)?到账|已退清|退回到账|结清|实际收到退款|已入账", q
        )
        bought = list(_REVERSE.finditer(q))
        returned = list(_RETURNED.finditer(q))
        if len(returned) != 1 or len(bought) != 1 or not paid_back:
            raise Unclear("pending")
        purchase, refund = bought[0], returned[0]
        count = _number(purchase[3]) - _number(refund[1])
        if count < 0 or purchase[1] != refund[2] or purchase.end() > refund.start():
            raise Unclear("unit")
        if re.search(r"退款[^,。;]{0,4}\d+元", q):
            raise Unclear("sum")
        # Express a full unit-price reversal as a signed quantity, preserving
        # intervening surcharges and any later purchases.
        q = (
            q[: refund.start()]
            + f"已退回{refund[1]}{refund[2]}每{refund[2]}{purchase[2]}元"
            + q[refund.end() :]
        )
        ledger.note("按原单价扣除已退数量")

    def reverse(m):
        unit, price, count = m.groups()
        ledger.note("按计价单位绑定实购数量")
        return f"实际{count}{unit}每{unit}{price}元"

    def shared(m):
        a, unit, b = m.groups()
        n = _number(a) + _number(b)
        if n.denominator != 1:
            raise Unclear("unit")
        ledger.note("合并同价同单位批次")
        return f"实际{n}{unit}每{unit}"

    q = _COMMON.sub(shared, q)
    q = _REVERSE.sub(reverse, q)
    if (
        re.search("每月", q)
        and re.search("本月|这个月|这月|当月|月度", q)
        and not re.search("季度|年度|全年|上月|下月|[一二三四五六七八九十0-9]个月", q)
    ):
        q = q.replace("每月", "月度")
    return q


def _time_units(q, ledger):
    def day_product(m):
        n = _number(m[1]) * _number(m[2])
        if (n * 2).denominator != 1:
            raise Unclear("unit")
        ledger.note("按出勤人数乘工作天数")
        return f"实记{int(n)}" + (".5" if n.denominator == 2 else "") + "人天"

    if re.search("人天|人日", q):
        q = _STAFF_DAYS.sub(day_product, q)
        if re.search("整天|全天|全日", q):
            q = _SHIFT.sub(day_product, q)
        q = re.sub("一(?:个人|位|名)[^,。;]{0,7}半天", "实记0.5人天", q)
    if re.search("实例小时|设备小时|机器小时", q):
        q = re.sub(r"(追加|调减|调增|补批)(了?\d+)个(?=[,。;])", r"\1\2小时", q)

    def weekdays(m):
        start, end = (7 if k in "日天" else _number(k) for k in m.groups())
        if start > end:
            raise Unclear("unit")
        return f"{end - start + 1}天各用"

    q = _WEEKDAYS.sub(weekdays, q)

    def clock(m):
        hour, minutes = m.groups()
        return f"{_number(hour)}点" + (
            minutes or "" if minutes in (None, "半") else f"{_number(minutes[:-1])}分"
        )

    return _CN_CLOCK.sub(clock, q)


_CN = re.compile(r"[零一二三四五六七八九十百千万亿]+(?:点[零一二三四五六七八九]+)?")
_EXPLICIT = re.compile(
    r"人天|人日|个?工时|小时|人时|分钟|美元|欧元|新元|加元|澳元|日元|泰铢|英镑|瑞郎|韩元|港币|人成|人月|人周|%|成|角|毛|分|天|年|次|项|个|条|页|台|席|份|笔|件|套|张|名|人(?!民币)|批|期|站|家|组|轮|册|本|月|周|位|袋|瓶|米|小时|间|箱|班|场|晚|趟|点|日|单|户|字|张|倍|家|城|号"
)
_MONEY_FRAME = re.compile("万|人民币|元|块钱|￥")
_CLOSED_LINES = re.compile(
    "最终现场|都付|已付|结清|全结|封账|关账|账已关|收口|全锁|已锁|最终记录|最终报工|记录里|已审批|全付|结项|核销|打卡完|已报完|落账|完工|实付|结案|结完|收官|入账|记了|结算|报销完|已关"
)


def _spoken(q):
    # E.g. 一万五 and 一万零五 differ by three orders of magnitude.
    # Only the trailing digit after a magnitude is elided; zeros are explicit.
    currency = _MONEY_FRAME.search(q) and not re.search(
        "人数|人头|门店数|销量|同比|美元预算|日元|港币|营收|利润", q
    )

    def normalize_amount(m):
        word = m[0]
        tail = q[m.end() :]
        left = q[: m.start()]
        if (
            ("点" in word and not re.match("入账|元|人民币|美元|%", tail))
            or not re.search("百|千|万|亿|点", word)
            or left.endswith(("第", "周", "星期"))
        ):
            return word
        if word[0] in "万亿" or re.search(r"\d$", left):
            return word
        if _EXPLICIT.match(tail) and not re.match(
            "小时|分钟|工时|美元|欧元|本月|本期", tail
        ):
            return word
        if word.endswith("一") and tail.startswith(
            ("个买", "个购", "个结", "个付", "个订", "小时付")
        ):
            return word
        if re.search("万[一二三四五六七八九]零[一二三四五六七八九]十", word):
            word = word.replace("零", "千零", 1)
        value = _number(word)
        if (
            len(word) > 1
            and word[-2] in "百千万亿"
            and word[-1] in "一二三四五六七八九"
        ):
            multiplier = {"百": 10, "千": 100, "万": 1000, "亿": 10000000}[word[-2]]
            value = _number(word[:-1]) + multiplier * _number(word[-1])
        if re.match("元|块|人民币|美元|欧元|小时|分钟|工时|%", tail) or "点" in word:
            return _decimal_text(value)
        if currency and (
            re.search("万|亿", word)
            or _CLOSED_LINES.search(q)
            or re.search(
                "每天|每人|月扣|各|每批|批|付|费用|报销|退|收|扣|加|减|单价|买|日薪",
                left[-8:],
            )
        ):
            return _decimal_text(value) + "元"
        return m[0]

    q = re.sub(
        "([百千万][一二三四五六七八九])一(个|小时)(?=买|付|结|购)", r"\1元一\2", q
    )
    q = _CN.sub(normalize_amount, q)
    q = re.sub(
        r"([零一二三四五六七八九十]+)块(?=整|结|付|每|一小时|[,。;])",
        lambda m: f"{_number(m[1])}元",
        q,
    )
    q = re.sub(
        r"([零一二三四五六七八九十]+)元(?=也|都|结|付)",
        lambda m: f"{_number(m[1])}元",
        q,
    )
    q = re.sub(
        r"(?:另提的|另申请|再加|又加|再申请|另报的)(?:\d+)元(?:被驳回|没通过|未通过|遭拒|否决)",
        "未采纳",
        q,
    )
    q = re.sub(r"加(\d+)元(?:获准|批了|获批)", r"追加\1元", q)
    q = re.sub(
        r"([一-龥]{1,5})和([一-龥]{1,5})各(核销|用了|报了|实报)([零一二三四五六七八九十0-9]+)(人天|人日|小时)",
        r"二组各\3\4\5",
        q,
    )
    q = re.sub(r"(\d+)元多(\d+)元", lambda m: f"{int(m[1]) + int(m[2])}元", q)
    q = re.sub(
        "(?<=小时)([零一二三四五六七八九十]+)分(?!钟)(?=[,。;]|$)",
        lambda m: str(_number(m[1])) + "分钟",
        q,
    )
    q = q.replace("工日", "人日").replace("块整", "元整")
    q = re.sub(r"(\d+)块(?!钱的)", r"\1元", q)
    q = re.sub(r"按([零一二三四五六七八九十0-9]+小时)一天", r"每天按\1", q)
    if re.search("人天|人日", q) and re.search("每天按|一天按|分别报|单人", q):
        q = re.sub(r"(?<![人每一])([二三四五六七八九十0-9.]+)天(?!各|每)", r"\1人天", q)
    return q


def _work_rates(q, l):
    def wages(m):
        l.note("人数乘天数及日薪")
        return (
            f"实际计费{_decimal_text(_number(m[1]) * _number(m[2]) * _number(m[3]))}元"
        )

    q = re.sub(
        rf"({_N})个?人各(?:做|干|上班|工作)?({_N})天,?(?:按|单人|每人)?(?:每天|日薪)(\d+)元",
        wages,
        q,
    )
    q = re.sub(
        rf"({_N})个?人[日天]每天(\d+)元",
        lambda m: f"实际计费{_number(m[1]) * int(m[2])}元",
        q,
    )
    q = re.sub(r"按月扣(\d+)元共([一二三四五六七八九十0-9]+)次", r"实际\2次各扣\1元", q)
    q = re.sub(r"按(\d+)元(?:每|一)小时付完?", r"按每小时\1元付", q)
    q = re.sub(r"([一二三四五六七八九十]+)个月,?每月", r"\1月每月", q)
    units = set(re.findall("美元|欧元|新元|加元|澳元|日元|泰铢|英镑|瑞郎|韩元|港币", q))
    if len(units) == 1 and re.search("人民币|元|万", q):
        coin = next(iter(units))
        q = re.sub(r"(?:结算|入账)?汇率(\d+(?:\.\d+)?)元", rf"每{coin}\1元", q)
        q = re.sub(rf"{coin}按(\d+\.\d+)入账", rf"{coin}按每{coin}\1元入账", q)
    return q


# A standard hour is not an elapsed hour. Attach the weight to the shift
# before converting; every rule must match a measured shift and vice versa.
_SHIFT_NAME = r"(?:白班|夜班|日班|早班|中班|晚班|周末|工作日|节假日)"
_WEIGHT = re.compile(
    rf"({_SHIFT_NAME})(?:按|每)?(?:"
    rf"(?:实际时长|实际工时|照实|原时长|原时数|原数|实计)(?:算|计)?"
    rf"|({_N})倍(?:折算|算|计)?"
    rf"|(?:一|1)小时(?:折合|折|算|计)({_N})个?小时)"
)
_SHIFT_HOURS = re.compile(
    rf"({_SHIFT_NAME})(?:实际|出勤|工作|值守|干了|做了|用了|实记|记录|实报|报了|加班|时长|共|合计|为|是){{0,4}}({_N})个?小时"
)


def _weighted_hours(q, ledger):
    q = q.replace("白天", "白班").replace("夜间", "夜班")
    q = _SPAN.sub(_half, q)
    rates = {}
    seen = set()
    for rule in _WEIGHT.finditer(q):
        tag = rule[1]
        factor = _number(rule[2] or rule[3] or "1")
        if tag in rates or factor <= 0:
            raise Unclear("unit")
        rates[tag] = factor
    if not rates:
        raise Unclear("unit")

    def shift(m):
        tag = m[1]
        if tag not in rates or tag in seen:
            raise Unclear("unit")
        seen.add(tag)
        return "实际折合" + _decimal_text(_number(m[2]) * rates[tag]) + "小时"

    q = _SHIFT_HOURS.sub(shift, _WEIGHT.sub("", q))
    if set(rates) != seen or re.search(_SHIFT_NAME, q):
        raise Unclear("unit")
    ledger.note("分别按各班次倍率折成标准工时")
    return q.replace("标准工时", "小时")


# Usage and tariff slots have matching dimension labels, even if the
# invoice declares prices after all quantities or reverses their order.
_CHANNEL = r"(?:输入|输出|请求|响应|上行|下行|读入|写出)"
_METER = r"(?:词元|tokens?|字符|字节|条|次|页)"
_LOAD = re.compile(
    rf"({_CHANNEL})(?:实际|计费|用了|用量|共|为|是|合计){{0,4}}({_N})([万亿]?)个?({_METER})"
)
_PRICE_PER = re.compile(rf"每({_N})({_METER})?(?:费用|收|按|计费|单价)?({_N})元")
_NAMED_PER = re.compile(
    rf"(?:每({_N})({_METER})?)?({_CHANNEL})(?:每({_N})({_METER})?)?(?:收|按|费用|单价)?({_N})元"
)


def _metered(q, ledger):
    # Keep fixed charges in place; only consume the matched usage and rates.
    volumes = list(_LOAD.finditer(q))
    if not volumes and not re.search(_CHANNEL, q):
        q, n = re.subn(rf"({_N})[万亿]?个?(?:词元|tokens?)", lambda m: "请求" + m[0], q)
        if n != 1:
            raise Unclear("unit")
        volumes = list(_LOAD.finditer(q))
    if not volumes or len({m[4] for m in volumes}) != 1:
        raise Unclear("unit")
    unit = volumes[0][4]
    amounts = {}
    for m in volumes:
        if m[1] in amounts:
            raise Unclear("unit")
        count = _number(m[2]) * _MULTIPLIER[m[3]]
        if count.denominator != 1:
            raise Unclear("unit")
        amounts[m[1]] = count
    last = None

    def price(m):
        nonlocal last
        denom = m[1] or m[4] or last
        label = m[3]
        if label not in amounts or not denom or (m[2] or m[5] or unit) != unit:
            raise Unclear("unit")
        divisor = _number(denom)
        if divisor <= 0:
            raise Unclear("unit")
        last = denom
        paid = amounts.pop(label) * _number(m[6]) / divisor
        return "实际计费" + _decimal_text(paid) + "元"

    # A local rate immediately after its quantity inherits that channel.
    def consumer(m):
        following = q[m.end() :].lstrip(",、")
        return m[1] if _PRICE_PER.match(following) else ""

    q = _LOAD.sub(consumer, q)
    q = re.sub(rf"({_CHANNEL})[,、](?=每)", r"\1", q)
    q = _NAMED_PER.sub(price, q)
    if amounts or re.search(_CHANNEL, q):
        raise Unclear("unit")
    ledger.note("各类用量除以计费基数再乘对应单价")
    return q


_COMPOUND = re.compile(
    rf"({_N})(张卡|台机|台|人|个账号|套|张|个)[,、]?(?:各|每(?P<resource>张卡|张|台机|台|人|个账号|套|个))"
    rf"(?:跑了?|用了?|使用|租用|工作|开了|工作了|共|运行了?)?({_N})个?(小时|分钟|天|月)[,、]?"
    rf"(?:账单|结算|按|单价|计费){{0,4}}每(张卡|卡|台机|台|人|个账号|套|张|个)每(小时|分钟|天|月)({_N})元"
)
_QUARTER = re.compile(
    rf"(?:前({_N})个?|第({_N})(?:季度)?(?:到|至)第?({_N}))季(?:度)?每季(?:度)?(?:实际|实付|付了?|扣了?|结算|支付){{0,3}}({_N})元"
)


def _expanded_rates(q, ledger):
    if "标准工时" in q and re.search("夜班|夜间|倍|班|倍率|系数", q):
        q = _weighted_hours(q, ledger)
    if re.search(
        rf"(?:词元|tokens?)|{_CHANNEL}.{{0,9}}{_METER}.{{0,6}}每(?:千|万|百万)", q
    ):
        q = _metered(q, ledger)

    def compound(m):
        count, source, per, duration, unit, billed, bill_unit, price = m.groups()
        if (
            (per and source != per and not (source == "张卡" and per == "张"))
            or (source != billed and not (source == "张卡" and billed == "卡"))
            or unit != bill_unit
            or _number(count).denominator != 1
        ):
            raise Unclear("unit")
        ledger.note("资源数乘单份用时和对应费率")
        return (
            "实际计费"
            + _decimal_text(_number(count) * _number(duration) * _number(price))
            + "元"
        )

    q = _COMPOUND.sub(compound, q)
    if re.search(r"每(?:张卡|卡|台|人|套|个账号)每(?:分钟|小时|天|月)\d", q):
        raise Unclear("unit")

    def recurring(m):
        months = _number(m["months"])
        if months.denominator != 1 or months <= 0 or ("全年" in q and months != 12):
            raise Unclear("partial")
        ledger.note("按明确账期数乘月费")
        return "实际计费" + _decimal_text(months * _number(m["price"])) + "元"

    q = re.sub(
        r"每月(?:收费|扣|收|单价|结算)?(?P<price>\d+(?:\.\d+)?)元,?(?:实际|最终|结算|付清|已经|订阅|已|共|用了|支付|一共){1,5}(?P<months>\d+)个月",
        recurring,
        q,
    )

    def quarters(m):
        first = 1 if m[1] else _number(m[2])
        last = _number(m[1] or m[3])
        if not 1 <= first <= last <= 4:
            raise Unclear("unit")
        other = [
            _number(k)
            for k in re.findall(
                rf"第({_N})季度(?:实付|支付|结清|付了|扣了)", q[m.end() :]
            )
        ]
        if any(first <= k <= last or k > 4 for k in other) or len(other) != len(
            set(other)
        ):
            raise Unclear("sum")
        if re.search("全年|年度|年预算", q) and last - first + 1 + len(other) != 4:
            raise Unclear("partial")
        ledger.note("按不重叠的结算季度汇总")
        return "实际计费" + _decimal_text((last - first + 1) * _number(m[4])) + "元"

    q = _QUARTER.sub(quarters, q)

    def daily(m):
        ledger.note("已结人日乘日单价")
        return "实际计费" + _decimal_text(_number(m[1]) * _number(m[2])) + "元"

    q = re.sub(
        rf"({_N})个?人[日天][、,]?(?:一(?:个)?人[日天]|每(?:个?人)?[天日])(?:结算|按|单价)?({_N})元",
        daily,
        q,
    )
    return q


def _item_math(q, ledger):
    # Distinguish cancellation of a funded item from revocation of the
    # amendment itself. Only signed changes affect the approved amount.
    if re.search("已批|审批通过|正式批准|获批", q) and re.search("变更|增项|新增", q):
        q = re.sub(r"取消(?=\d+(?:\.\d+)?万?元)", "核减", q)
    q = re.sub(r"(?<=小时)、每小时", ",每小时", q)
    q = re.sub(r"(?<=[台件套次页])、每", ",每", q)
    q = re.sub(r"(?<=\d)个(?:讲师|顾问|工程师)工时", "个工时", q)

    def labor(m):
        n, d, h = (_number(k) for k in m.groups())
        if min(n, d, h) <= 0 or h > 24 or n.denominator != 1:
            raise Unclear("unit")
        ledger.note("按人数、出勤天数与每日工时计量")
        return "实记" + _decimal_text(n * d * h) + "小时"

    q = re.sub(
        rf"({_N})个?(?:人|名|位)[^,。;\d]{{0,5}}各(?:记|做|干|工作|报|用)了?({_N})(?:天,?每天|个)({_N})小时(?:工作日)?",
        labor,
        q,
    )
    q = re.sub(
        rf"({_N})场双(?:讲师|导师|人)课?,?每人每场({_N})小时",
        r"\1场每场二人各讲\2小时",
        q,
    )

    def staffed(m):
        ledger.note("按场次乘人员与每人用时")
        return (
            "实记"
            + _decimal_text(_number(m[1]) * _number(m[3]) * _number(m[4]))
            + "小时"
        )

    q = re.sub(
        rf"({_N})(场|轮|组|班)每\2({_N})(?:人|位|名)[^,。;\d]{{0,4}}各(?:做|讲|用|工作|值班)了?({_N})小时",
        staffed,
        q,
    )
    q = re.sub(
        r"第[二三四五六七八九十0-9]+(?:批|组|期)\d+个?[^,。;\d]{1,5}合计实付", "另付", q
    )
    q = re.sub(
        r"(\d+)(席|套|个|台|件|张),?(?:增购|追加购买|补购|加购)(\d+)\2,?(?:实际)?(?:二|2)批(?:都|均)按每\2",
        lambda m: f"实际{int(m[1]) + int(m[3])}个每个",
        q,
    )
    if (
        re.search("每月", q)
        and re.search("全年|年度|年预算", q)
        and re.search(r"(?:已付|付满|付了|交了|交满)(?!12个月)\d+个月", q)
    ):
        raise Unclear("partial")
    q = re.sub(
        r"每月(\d+(?:\.\d+)?)元(?:已付|付满|付了|交了|交满)(\d+)个月",
        r"实际\2月各付\1元",
        q,
    )
    if re.search("合同价的", q):
        contract = re.search(r"合同(?:价|签了)(?:也是|为|是)?(\d+(?:\.\d+)?)(万?元)", q)
        share = re.search(r"合同价的(\d+(?:\.\d+)?)%", q)
        if not contract or not share or _number(share[1]) > 100:
            raise Unclear("ratio")
        q = q.replace(contract[0], "", 1).replace(
            share[0],
            _decimal_text(_number(contract[1]) * _number(share[1]) / 100) + contract[2],
            1,
        )
        ledger.note("合同价乘实际支付比例")
    return q


def _prepare(q, ledger):
    q = _expanded_rates(q, ledger)
    q = _item_math(q, ledger)
    q = _work_rates(_spoken(q), ledger)
    q = re.sub(
        r"([零一二三四五六七八九十]+)元(?=结清|付清|[,。;])",
        lambda m: f"{_number(m[1])}元",
        q,
    )
    q = q.replace("俩人", "二人")
    q = q.replace("人民币人民币", "人民币")
    if re.search("预付|定金", q) and re.search("已抵|抵扣", q):
        parts = re.findall(r"(\d+)元", q)
        if len(parts) == 4 and int(parts[1]) + int(parts[3]) == int(parts[2]):
            q = re.sub(r"总发票\d+元", "已结", q)
            ledger.note("复核预付抵扣后的票款合计")
    q = _SPAN.sub(_half, q).replace("半小时", "0.5小时").replace("个整小时", "小时")
    q = re.sub(r"小时(\d+)分(?!钟)", r"小时\1分钟", q)
    q = _LIST.sub(lambda m: re.sub(r"\d+(?:\.\d+)?", lambda n: n[0] + m[2], m[1]), q)

    def tier(m):
        limit, base, extra, used = (_number(m[i]) for i in (1, 3, 4, 5))
        price = base + max(0, used - limit) * extra
        if price.denominator != 1 or used < limit:
            raise Unclear("unit")
        ledger.note("基础价加超量费用")
        return f"实际计费{price}元"

    q = _TIER.sub(tier, q)
    q = _products(q, ledger)
    if "每小时" in q and "元" in q:
        q = _tariffs(q, ledger)
    q = _time_units(q, ledger)
    stop = 0
    prev_span = 0

    def clock(m):
        nonlocal stop, prev_span
        left, a, tomorrow, right, b = m.groups()
        x, y = int(left), int(right)
        p, t = (30 if k == "半" else int(k or 0) for k in (a, b))
        if max(x, y) > 23 or max(p, t) >= 60:
            raise Unclear("unit")
        context = q[prev_span : m.start()]
        if re.search(
            r"第[一二三四五六七八九十0-9]+(?:天|场|日)|周[一二三四五六日天]|次日",
            context,
        ):
            stop = 0
        prev_span = m.end()
        if re.search(r"下午|晚上", context[-5:]) and x < 12:
            x += 12
        if y < 12 and (re.search("下午|晚上", m[0]) or (x >= 12 and not tomorrow)):
            y += 12
        start, end = 60 * x + p, 60 * y + t + 1440 * bool(tomorrow)
        if not stop <= start < end or end - start > 1440:
            raise Unclear("sum")
        stop = end
        ledger.note("按起止时刻核对时长")
        return f"实记{end - start}分钟"

    if _INTERVAL.search(q):
        if "休息" in q and not re.search("不计|不算|扣除", q):
            raise Unclear("unit")
        q = _INTERVAL.sub(clock, q)
        if re.search(r"\d(?:点|:)", q):
            raise Unclear("partial")
    return q


def _terms(q, ledger):
    rates = {}
    for m in _DAY.finditer(q):
        key = "week" if m[1] == "人周" else "day"
        value = _number(m[2])
        if key in rates or not 0 < value <= (168 if key == "week" else 24):
            raise Unclear("unit")
        rates[key] = value
    q = _DAY.sub("", q)
    fx = _FX.search(q)
    if fx:
        if len(_FX.findall(q)) != 1 or not _number(fx[2]):
            raise Unclear("unit")
        rates[_LABEL.get(fx[1], fx[1])] = _number(fx[2])
        q = _FX.sub("", q)
    terms = []
    hits = list(_MEASURE.finditer(q))
    for i, m in enumerate(hits):
        prev = hits[i - 1].end() if i else 0
        next_pos = hits[i + 1].start() if i + 1 < len(hits) else len(q)
        before, after = q[prev : m.start()], q[m.end() : next_pos]
        u = m[2].removeprefix("个")
        if u.endswith("小时") and u != "小时":
            u = "小时"
        if u in ("万美元", "万欧元", "万港元", "万港币", "万新元"):
            unit = _LABEL.get(u[1:], u[1:])
        else:
            unit = _LABEL.get(u, u)
        n = Fraction(_number(m[1])) * _SCALE.get(u, 10000 if u.startswith("万") else 1)
        if unit in rates:
            n *= rates[unit]
            unit = "time" if unit in ("day", "week") else "cash"
            ledger.note("按明示依据换算单位")
        if terms and not before and u == "分钟" and terms[-1].unit == "time":
            if n >= 1:
                raise Unclear("unit")
            earlier = terms.pop()
            n += earlier.value
            before = earlier.before
            ledger.note("合并小时与分钟")
        if (product := _PRODUCT.search(before)) and not re.match(
            r"[、和与及](?:$|\d|[一二三四五六七八九十])", after
        ):
            count, source, _, per, _ = product.groups()
            factor = _number(count)
            if per and source != per and not (source in ("名", "位") and per == "人"):
                raise Unclear("unit")
            if factor <= 0 or factor.denominator != 1:
                raise Unclear("unit")
            before = before[: product.start()] + "按量" + product[5]
            n *= factor
            ledger.note("数量乘对应单价或时长")
        terms.append(Term(n, unit, before, after))
    return terms


def _guard(q):
    if re.search(
        "未全部|另有支出|尚有|未明|没定|需确认|另计|没说|待支付|没说清|不明|另行结算|尚在|还不|没有收|暂未|未拆|未批|不含运|已申请|有待|未披露|忘记|漏了|没填|没写|没单列|不详|下月再|退给我们多少",
        q,
    ):
        raise Unclear("pending")
    if re.search("一期.*二期|第1期.*第2期|第一阶段.*第二阶段", q) and not re.search(
        "合计|整体|合并|总计|项目|总额|结清|结账|付清|全部|累计|实耗总|总量", q
    ):
        raise Unclear("phase")

    if _GAP.search(re.sub("还在(?:预算|批款|额度)内", "", q)) or re.search(
        "不批准|审批未|拟议|申请调|申请追加|未生效|要不要算|在审批|尚在|能否到账|正在退",
        q,
    ):
        raise Unclear("pending")
    if re.search(
        rf"(?:另收|另付|另有|另计|另加|还收|还会有)(?:一笔)?(?:{_FEE})(?:$|[,。?;])", q
    ):
        raise Unclear("partial")
    if re.search(r"预付|定金|订金|预支|首付|启动款|备用金", q) and not re.search(
        r"尾款|余款|结清|结算|付清|关账|核销|已抵|已冲|累计|全[部额]|已抵|抵扣全部|账已|报销完|最后一笔|最后一批",
        q,
    ):
        raise Unclear("pending")
    if _HOLD.search(q) and not re.search(
        r"(?:已|全额|最终|后来|随后).{0,6}(?:返还|退回|归还|支付|退还|付清|结清|补付)|(?:净付|现金流|已付金额|实际付出|实际打款|付出去|结清|付清|支付完毕|实付完毕)",
        q,
    ):
        raise Unclear("pending")
    if re.search(
        r"疑问|交叉|重叠|可能重复|是否重复|有没有重复|有无重复|没去重|还要付|含不含|含没含|去向不明|不含运费",
        q,
    ):
        raise Unclear("sum")


def _rate(t, l, q):
    if t.value > 1:
        raise Unclear("ratio")
    context = t.before
    if l.actual is None:
        return False
    if re.search("分摊|分担|承担|负担|占比|我方占|本项目占", context):
        l.actual *= t.value
        l.note("按明确比例分摊")
    elif re.search("税率|增值税", context) and l.charges == 1:
        if re.search(r"(?<!不)含税.*(?:不含税|未税)", q):
            l.actual *= 1 + t.value
        elif re.search(r"(?:未税|不含税).*(?:(?<!不)含税|价税合计)", q):
            l.actual /= 1 + t.value
        else:
            raise Unclear("unit")
        l.note("按税率统一计税口径")
    elif re.search("手续费|服务费|附加费|管理费", context) and not _INCLUDED.search(
        context
    ):
        l.actual *= 1 + t.value
        l.note("按明示费率加收")
    elif _CREDIT.search(context):
        l.actual *= 1 - t.value
        l.note("按明示比例抵减")
    else:
        return False
    return True


def _evaluate(q, terms, l):
    units = {t.unit for t in terms} - {"rate"}
    if len(units) != 1:
        return False
    if (
        re.search(r"未税|不含税|税前", q)
        and re.search(r"(?<!不)含税|价税合计|税后", q)
        and not re.search("税率|税额|税款|增值税|%的?税|%加税", q)
    ):
        raise Unclear("unit")
    if not _ACTUAL.search(q) and not re.search(
        "购买|采购|最终|最后|完工|签认|工时封账|关账|计费|打款|实做|已交|已结|账上", q
    ):
        return False
    for i, t in enumerate(terms):
        b = t.before
        local = re.split("[,。;]", b)[-1]
        after = re.split("[,。;]", t.after)[0]
        if not i and _PLAN.search(local):
            local = re.sub(
                r"\d+个?[^,。;\d]{0,6}(?=一共|合计|总共|总价|共计)", "", local
            )
            b = re.sub(r"\d+个?[^,。;\d]{0,6}(?=一共|合计|总共|总价|共计)", "", b)
        if re.search(
            r"\d|每|各|单价|×|[*/]|(?<!\d)点半",
            b.replace("每天", "") if "实记" in b else b,
        ):
            return False
        if re.search(r"^/|^至\d|^到\d", t.after):
            return False
        plan = _PLAN.search(b) and not _ACTUAL.search(local)
        if (
            not i
            and _PLAN.search(local)
            and not re.search("实付|实报|支付|实耗|实际|实记", local)
        ):
            plan = True
        if _PLAN.search(local) and not re.search(
            "实付|实际|实耗|用掉|是否|按预算", local
        ):
            plan = True
        if not i and (
            re.match(r"的?[^,。;]{0,5}(?:预算|计划|额度)", after)
            or re.search(
                r"(?:按|跟|与|对照)(?:原来)?(?:批的|获批的|预算|核定的)$", local
            )
            or (
                local.endswith("从")
                and re.match(r"(?:正式|已批)?(?:调减|调增|调整|改[为成])", after)
            )
        ):
            plan = True
        if l.budget is not None and l.actual is None:
            replace = bool(_RESET.search(b))
            up, down = _MORE.search(local), _LESS.search(local)
            if replace or up or down:
                if not replace and bool(up) == bool(down):
                    raise Unclear("plan")
                if re.search(
                    r"拟|建议|申请|待批|被拒|撤回|取消(?![一二三四五六七八九十0-9]+(?:台|件|个|天|笔|套|张|次))|作废|否决|驳回|没批",
                    b + after,
                ):
                    raise Unclear("plan")
                l.change(t, 1 if up else -1, replace)
                continue
        if t.unit == "rate":
            if (
                l.budget is not None
                and t.value <= 1
                and re.search("按(?:总)?(?:预算|批款|批复|额度)|预算的", q)
                and re.search("付|支付|划款", q)
                and not re.search("税|增|调|退|折|执行率|分摊|余额|余款的", q)
            ):
                l.record(t.value * l.budget, "charge")
                l.note("按同一批复基数核算各期")
                continue
            if (
                i
                and l.actual is not None
                and re.search("未税|不含税", terms[i - 1].before)
                and re.match("补足税|加税|另付税|的?税", after)
                and t.value <= 1
            ):
                l.actual += terms[i - 1].value * t.value
                l.note("仅补计未税分项税费")
                continue
            if not _rate(t, l, q):
                return False
            continue
        if (
            l.budget is not None
            and l.actual is None
            and b.startswith("、")
            and re.search("原批|原计划", q)
            and re.search("增项|减项", q)
            and not _ACTUAL.search(local)
        ):
            l.budget += t.value
            l.note("合并已批分项")
            continue
        if plan and not (i and re.match(r"的?(使用)?预算[,。]", b)):
            if l.budget is None:
                l.budget = t.value
            elif l.actual is None and re.search(
                "合并|合着|总额|一并|整个项目|合计|合起来|合在一起", q
            ):
                l.budget += t.value
                l.note("合并同范围分项额度")
            else:
                return False
            continue
        if re.search(
            "结余|余额|剩余款|节省|省了|差额|偏差|超支|少用|报价|合同额|多用|每月|每季|原预算|下期|目标|比原",
            local,
        ):
            return False
        if (
            re.search("抵掉预付|抵扣预付", local)
            and re.search("补|付", local)
            or re.search("未税|不含税", local)
            and re.search("补足税|加税|另付税|%的?税", q)
        ):
            kind = "charge"
        elif (
            _CREDIT.search(local)
            or (
                re.match(r"的?(?:代金|优惠|抵用)?券", after)
                and re.search("用|抵|扣", local)
            )
            or re.match(
                r"(?:(?:昨天|前天|今天|上周|当日|昨日|已|已经|的|也|原路)){0,3}(?:退回|退还|退款|返还|折让|已退)",
                after,
            )
            or ("休息" in local and re.search("不计|不算|扣除", q))
        ):
            kind = "credit"
        elif (
            (l.included and re.match(r"[、及和]", b))
            or _INCLUDED.search(local)
            or re.match(r"已(?:含|包含|计入|包括)在", after)
        ):
            kind = "part"
        elif re.match(
            "的?(?:尾款|余款|货款|定金|预付款)(?:已|也|都)?(?:付|结|交)", after
        ):
            kind = "charge"
        elif (
            re.search("税额|增值税", local)
            and re.search("不含税|未税", q)
            and re.search("(?<!不)含税", q)
        ):
            kind = "charge"
            l.note("将明示税额计入未税价")
        elif re.search("价税合计", local) and re.search("期|阶段|批", local):
            kind = "charge"
        elif _HOLD.search(local) and re.search("扣|留", local):
            kind = "credit"
        elif re.search("累计|累付|截至|到目前共", local):
            kind = "checkpoint"
        elif (
            l.actual is not None
            and _TOTAL.search(local)
            and not (
                t.unit == "time"
                and re.fullmatch("[一-龥]{2,5}合计", local)
                and not re.search("总|实|最终|工时|加起来", local)
            )
            and not re.search("另|又|还有|额外|再付|补付|再花|另外", local)
            and not (
                local.endswith("一共")
                and l.charges == 1
                and re.fullmatch("[一-龥]{2,6}一共", local)
                and not re.search(
                    "最终|两笔|全部|总共|最终|合计|加起来|共计|最后|实际|实付|结账|总额",
                    local,
                )
            )
        ):
            kind = "total"
        elif (
            (
                t.unit == "time"
                and l.actual is not None
                and re.fullmatch(r"[一-龥]{2,8}(?:合计|共)", local)
            )
            or re.search("按量", b)
            or _ACTUAL.search(b)
            or (
                _CLOSED_LINES.search(q)
                and re.search(r"^[一-龥、]{1,8}$", local)
                and not re.search(
                    "拟|待|预估|预计|报价|发票|含有|折扣|原先|差额|余额|剩余|增长|不含|未税|转出|预算|上期",
                    local,
                )
            )
            or (
                l.actual is not None
                and re.search(
                    r"另|又|末笔|分别报|补打|再补|加上|费|一共|第.{1,3}(?:个?月|季度|年|期|周|天)|第.{1,3}笔|最后一笔|最后一批|^和|^、|^与|^及|^\+|班|组",
                    b,
                )
            )
        ):
            kind = "charge"
        else:
            return False
        if kind == "part" and l.actual is None:
            return False
        amount = t.value
        discount = re.match(
            r"(?:的|,)?(?:最后|再|统一)?(?:打|按)?([一二三四五六七八九0-9]{1,2}|\d\.\d)折",
            t.after,
        )
        if discount and kind == "charge":
            digits = discount[1]
            amount *= _number(digits) / (100 if len(digits) == 2 else 10)
            l.note("仅按折扣计算对应分项")
        l.record(amount, kind)
    return l.actual is not None and l.budget is not None


# A future promise or a different owner's outlay cannot establish a settlement,
# even when the earlier comparison had already classified it as equal.
_OPEN_PAYMENT = re.compile(
    r"(?:没(?:有)?|尚未|未(?:能|全部|实际)?|仍未|还未|待|尚待|需要|还需|以后再|明天再?|下周再?|下月再?|将要?|准备|预计|还要|等(?:待)?(?:对方|客户|银行|财务|公司|平台)?)"
    r"(?:正式|实际|完成|收到|确认|最终|再|安排|办理|全部|予以|全部完成|完全|能|给我们|给我方|给对方|给客户){0,2}"
    r"(?:到账|到帐|入账|进账|入帐|收回|收到|收齐|支付|付款|付清|打款|转账|退回|退还|退款|结清|结算|计入|算入|包含|记账|计费|算进|计进|扣款|汇款|退|付)"
    r"|(?:审批|申请|审核|退款|退费|退货|付款|支付|转账|汇款)(?:还)?(?:在途|处理中|进行中|申请中|审批中|中)"
    r"|(?:尾款|余款|退款|退费|手续费|运费|差旅费|服务费|税费|额外费用|支出)[^,。;?]{0,10}(?:未到|未清|没到|没收|另计|另算|待定|在路上|在途|不详|没算|未计|没计|尚欠|未含|不含|未包含)"
    r"|(?:另计|另算|未计入|尚欠|未含|未包含|不含|没算上|漏算|漏记)(?:的|了)?(?:运费|手续费|服务费|税费|差旅费|尾款|额外费用)"
)
_OWNER = re.compile(
    r"(我方|我们|本方|对方|客户|甲方|乙方|供应商|承包商|公司)(?:自己|自费|这边|的|项目|本期|本次|最终|实际|原|总|已|累计|净){0,4}(?=预算|计划|支出|实付|实耗|花了|支付|付了|付出|成本|费用|打款)"
)
_PROJECT = re.compile(
    r"(?:项目([甲乙丙丁戊己a-z]|\d+)|([甲乙丙丁戊己a-z]|\d+)项目|(?:另一个|另个|其他|别的|上个|本|这个)项目)"
)
_PERIOD = re.compile(
    r"(?:第?([一二三四五六七八九十\d]+)(期|阶段|季度)|([上本这当下前去今])(期|月|季度|年度|年))(?=项目|的|计划|最终|预算|实际|实付|支出|合计|共|共计|付|已|花|原|总|决算|费用|成本|实耗|完工|结算|结清|款|累计)"
)


def _preflight(q):
    if not _PLAN.search(q):
        return None
    if re.search("标准工时", q) and re.search(
        "没给|未知|未定|没定|不清楚|不确定|不详|没说明|没提供|未提供|还没核", q
    ):
        return _answer("unit")
    if re.search(
        r"\d+(?:新币|越南盾|卢比|卢布|马币|林吉特|法郎|披索|比索|台币|瑞典克朗)", q
    ):
        return _answer("unit")
    if not _MEASURE.search(q):
        return None
    if re.search(
        r"(?:金额|追加|抵扣|折扣|抵多少|代金券|抵用券|优惠|折算|单价|票据|尾款|另结|另计|另收|用量|税率|汇率|计租|计费|费用|工时|到账|核销|退款|已交|报销|退货|价格|结款|还需|结算价|结算单|加急|录时|待命|班次|收费|时长)[^。;]{0,18}(?:看不清|还没|待定|得看|还得|没写|没报|没定|没核|没说|没结|没出|未结|明天才|缺了|没拿到|不确定|还在等|在谈|未核|不详|不知道|另算|没有定|没填|待确认|没显示|没标|未计|不清楚|还要等|要等)|(?:不知|没说|未定|还没确定)[^。;]{0,8}(?:几个人|几小时|几天|多久|单价|汇率|税率|计费|多少)",
        q,
    ):
        return _answer("pending")
    if re.search(
        r"(?:数量|用量|合格率|时长|条数|件数|页数|人头|台数|家数|工时|时数|票据|耗时|定价|价格|费用|收费|款|余款|天数|增购|单价|尾款|结算)[^,。;]{0,9}(?:待定|未定|未知|未核|在谈|在查|不明确|没敲定|没最终|要等|得等|再定|才定|没齐|没核|没报|没给|待确认|还没|还在谈|没填|没定|没写|没出|尚未|还缺)"
        r"|(?:待定|再定|等[^,。;]{1,12}才|尚不清楚|缺少|没填|未填|没登记|还在谈|没记录|还没报|尚未统计|没写|未知|没记|尚未确定|没核)[^,。;]{0,7}(?:条数|页数|用量|单价|数量|耗时|时长|收费|实际费用|费用|工时|合格率|天数|金额)"
        r"|(?:批|部分|余下|剩下|尾款|材料|费用|发票|账单|单据|报销|工时|记录|订单|款项)[^。;]{0,10}(?:正在|尚在|还在|仍在|待)(?:质检|审核|核账|复核|验收|审价|定价|收货|清算|分摊|谈价|对账|计费)",
        q,
    ):
        return _answer("pending")
    # Check both labels even when they disagree. Otherwise a rejected
    # product could accidentally fall back to the old unit-price comparison.
    for pair in re.finditer(
        rf"{_VOLUME},?(?:按)?每(?:[十百千万亿]|\d+)?({_VOLUME_UNIT})\d+(?:\.\d+)?(?:元|角|毛|分钱)",
        q,
    ):
        if pair["kind"] != pair[4]:
            return _answer("unit")
    if re.search(
        r"(?:还在|待|在等|等月底|在核|尚在|仍在)[^。;,]{0,7}(?:核|算|审|定价|计费|核量|考勤)|有争议|(?:考勤|票据|费用|补贴|单价|税额|质保金)[^。;]{0,12}(?:在查|在谈|等核|还在|未到|没核|没算)",
        q,
    ):
        return _answer("pending")
    if "质保金" in q:
        guarantee = re.split("[,。;?!]", q)
        related = [part for part in guarantee if "质保金" in part]
        if not re.search(
            "付款|已付|又付|付清|已结|补付|也付|支付|实付|付掉|付了|结清|打款|退还|退回",
            ",".join(related),
        ) and not re.search(
            "净付|现金流|已付金额|实际付出|实际打款|全部结清|均已付", q
        ):
            return _answer("pending")
    if re.search(
        r"(?:缺|漏|未填|未报|没给|没填|没报|没记|未提供|没交|没登记|待确认|没查到|需要补|未录|待补|还等|待核)[^,。;]{0,7}(?:工时|用时|耗时|人时|时长|时间记录|费用|余额|金额|数量|单价|税率|核量|分摊|实耗)|(?:尾款|工时|明细|时长|工单|费用|实耗|用时|记录|金额)[^,。;]{0,9}(?:还等|没核|未核|缺少|还缺|有遗漏|没报齐|没记全|没交齐|未补齐|没确认|待录|待补|还在等)",
        q,
    ):
        return _answer("pending")
    if re.search(
        "折扣[^,。;]{0,8}(?:基数不明|未定|还没|待确认)|不知道[^,。;]{0,8}(?:几折|打折|折扣)|哪些[^,。;]{0,8}(?:打折|享受折扣)|折扣范围不明|(?:新增|增项|减项|取消)[^。;,]{0,9}(?:未批|申请中|待批|未通过)",
        q,
    ):
        return _answer("pending")
    if _OPEN_PAYMENT.search(q) or re.search(
        r"退款[^。;]{0,12}(?:只|仅)?(?:审批|审核)通过(?![^。;]{0,10}(?:已到账|已收到|已入账))",
        q,
    ):
        return _answer("pending")
    checks = {"owners": set(), "projects": set()}
    plan_periods, paid_periods = set(), set()
    covered = {}
    for part in re.split(r"[,。;?!、]", q):
        if not _MEASURE.search(part):
            continue
        for match in _OWNER.finditer(part):
            owner = match[1]
            checks["owners"].add("我方" if owner in ("我方", "本方", "我们") else owner)
        if not re.search(
            "转出|转入|调进|调出|拨入|拨给|划给|调入|转给|划出|挪入|挪出", part
        ):
            for match in _PROJECT.finditer(part):
                checks["projects"].add(match[1] or match[2] or match[0])
        for match in _PERIOD.finditer(part):
            n, kind, relative, period = match.groups()
            tag = (
                (_number(n), kind)
                if n
                else ("本" if relative in "本这当" else relative, period)
            )
            if (
                _PLAN.search(part)
                and n
                and _number(n) > 1
                and not match[0].startswith("第")
                and re.match("合计|总预算|合并|总计|整体", part[match.end() :])
            ):
                covered[kind] = _number(n)
            (plan_periods if _PLAN.search(part) else paid_periods).add(tag)
    if any(len(ids) > 1 for ids in checks.values()) or re.search(
        r"不同项目|别的项目|另一(?:个)?项目|不同主体|其他项目|不要(?:看|算|用|参考)[^,。;]{0,10}(?:预算|计划)",
        q,
    ):
        return {
            "status": "ambiguous",
            "basis": "预算和实耗的归属需要确认",
            "scope": "budget",
            "clarify": "要核对哪一方、哪个项目的预算和已结实耗？",
        }
    unmatched = paid_periods - plan_periods
    if plan_periods and any(
        not isinstance(idx, (Fraction, int)) or not 0 < idx <= covered.get(kind, 0)
        for idx, kind in unmatched
    ):
        return _answer("phase")
    return None


def assess(raw, previous):
    """Pure refinement. Unsupported grammar leaves the previous comparison intact."""
    if not raw or len(raw) > 160:
        return previous
    q = _normalized(raw).replace(" ", "").replace("工日", "人日")
    # Extending occupancy is distinct from an unprocessed cash refund.
    q = re.sub(r"没退(?:棚|场|房|班|出)", "连续占用", q)
    q = re.sub(r"批(?=[零一二三四五六七八九十]+[万千])", "批了", q)
    if (
        _PLAN.search(q)
        and not _INEXACT.search(q)
        and not _OUTSIDE.search(q)
        and not _preflight(q)
        and re.search("统筹|一起算|合并核|合并算|合起来算", q)
        and re.search("结算|决算|关账|结清", q)
        and not re.search(
            "待|没|未|不确定|在途|还在|另外|其他|不许|不允许|不能|不要|不可以|不合并|单看|各自|逐期",
            q,
        )
    ):
        net = _spoken(q)
        gaps = re.findall(r"(多花|多用|超出|超支|少用|少花|省|节约)了?(\d+)元", net)
        if (
            len(gaps) >= 2
            and len(_MEASURE.findall(net)) == 2 * len(gaps)
            and len(
                set(
                    re.findall(
                        r"([一二三四五六七八九十]+)期(?:多花|多用|超出|超支|少用|少花|省|节约)",
                        net,
                    )
                )
            )
            == len(gaps)
        ):
            delta = sum(
                int(amount) * (1 if verb.startswith(("多", "超")) else -1)
                for verb, amount in gaps
            )
            return {
                **_answer("equal" if not delta else "different"),
                "operations": ["按获准统筹的范围汇总各期差额"],
            }
    if blocked := _preflight(q):
        return blocked
    if (
        re.search(
            r"剩[下余].{0,6}归|共用|不同项目|不在同|是否已退|是否入账|跨项目|不含税.*未税|申请报销|申请单|意向价|没批|待审批|暂支|想调|试算|仅是|只列|只有.*明细|不清楚|省[了掉下](?!多少)|一半|每店|合同外|一共节约|人均|人头|上个项目|同比|下期|编制|新增接口|白送|只有.*实际|只报了|仅有|没写的",
            q,
        )
        or not _PLAN.search(q)
        or _OUTSIDE.search(
            re.sub(
                r"(?:公司|厂商|商家|厂家|工厂|店家|酒店|餐厅|供应商|施工方|乙方)(?:最后|实际|一共|最终|累计|分|已|总共|共|[一二三四五六七八九十0-9]+笔){0,4}收款",
                "收了",
                q,
            )
        )
        or _INEXACT.search(q)
        or not _MEASURE.search(q)
    ):
        return previous
    dimensional = bool(
        re.search(
            "标准工时|每(?:张卡|卡|台|人|个账号|套)每|每季|词元|美元|欧元|新元|加元|日元|英镑|韩元|澳元|泰铢|瑞郎|港币|按每人天|小时单价|税率|不含税",
            q,
        )
    )
    l = Ledger()
    terms = []
    try:
        q = _prepare(q, l)
        terms = _terms(q, l)
        if not terms or re.search(r"\d", terms[-1].after):
            return _answer("unit") if dimensional else previous
        _guard(q)
        if not _evaluate(q, terms, l):
            if (
                re.search("增项|减项|新增|取消|合同价的|缺工时|打.{1,2}折", q)
                and previous["status"] == "equal"
            ):
                return _answer("sum")
            return (
                _answer("unit")
                if dimensional and previous["status"] not in ("ambiguous",)
                else previous
            )
    except Unclear as err:
        if re.search("增项|减项|新增|取消|合同价的|缺工时", q):
            return _answer(err.args[0])
        if dimensional or re.search("每月|每场|每班|各做|每轮", q):
            return _answer(err.args[0])
        if (
            err.args[0] == "sum"
            and len(terms) >= 3
            and re.search("合计|总计|累计|最终一共", q)
        ):
            return _answer("sum")
        if _INTERVAL.search(q) or _HOLD.search(q) or re.search("原价退|按原价", q):
            return _answer(err.args[0])
        if (
            previous["status"] == "ambiguous"
            or len(terms) < 2
            or not re.search(
                r"(?:调整|累计|另收|调增|调减|暂扣|质保|押金|定金|退款|尾款|未入账|待付|未付|未结|预付|汇率|合计|金额|利率|退回|单价|重叠|重复|明细|预算申请)",
                q,
            )
        ):
            return previous
        if re.search(
            "客户|合同外|白送|模板|运营|免费|依赖|故障|还在等银行|进场|园区", q
        ) and not re.search("退款|未结|未付|待付|核账|重复计费|运费|尾款", q):
            return previous
        if previous["scope"] != "budget" or not re.search(
            "费|尾款|定金|退款|退回|预付|押金|质保|交叉|核算|调|入账|累计|合计|实耗|净额|实付|工时表",
            q,
        ):
            return previous
        return _answer(err.args[0])
    if not l.steps and not re.search(
        r"最终支出|工时单合起|最后实付|最终实耗|最终结清|实际签认", q
    ):
        return previous
    return {
        **_answer("equal" if l.budget == l.actual else "different"),
        "operations": [*l.steps, "核对同口径实耗与额度"],
    }
