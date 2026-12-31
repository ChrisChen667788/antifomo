"""Local commercial facts. Text spans, entity identifiers and values stay in process."""

import re
from dataclasses import dataclass
from fractions import Fraction
from unicodedata import normalize

from enterprise_balance import _number
from enterprise_frames import _OFF

UNITS = [
    "根",
    "米",
    "千米",
    "把",
    "轮",
    "栋",
    "千克",
    "袋",
    "册",
    "车",
    "辆",
    "车次",
    "周",
    "趟",
    "盘",
    "人小时",
    "人时",
    "人日",
    "人天",
    "工时",
    "小时",
    "分钟",
    "个月",
    "月",
    "季度",
    "天",
    "秒",
    "站点",
    "服务点",
    "积分",
    "点数",
    "工单",
    "人次",
    "席位",
    "账号",
    "接口",
    "门店",
    "场次",
    "百分点",
    "次",
    "台",
    "件",
    "只",
    "个",
    "人",
    "名",
    "位",
    "笔",
    "条",
    "点",
    "单",
    "箱",
    "包",
    "套",
    "份",
    "本",
    "组",
    "场",
    "批",
    "张",
    "盏",
    "辆",
    "处",
    "户",
    "家",
    "块",
    "个案",
    "项",
    "站",
    "间",
    "吨",
    "公斤",
    "支",
    "箱",
    "张",
    "节",
    "课时",
    "通",
    "座",
    "路",
    "节点",
    "算力卡",
    "盘",
    "卷",
    "例",
    "票",
    "页",
    "元",
    "美元",
    "港元",
    "欧元",
    "万元",
    "人民币",
    "%",
    "里程",
    "公里",
    "盒",
    "瓶",
    "套件",
]
UNIT = "|".join(sorted(set(UNITS), key=lambda u: (-len(u), u)))
AMOUNT = re.compile(
    rf"(?<![.\d])(?P<num>\d+(?:\.\d+)?|[零一二三四五六七八九十百千万亿]+)(?P<scale>千|万|亿)?(?:个(?=站点|月|小时|工时|工单)|整(?=箱))?(?P<unit>{UNIT})"
)
ALIASES = {
    "千克": "公斤",
    "千米": "公里",
    "名": "人",
    "位": "人",
    "块": "元",
    "块件": "块",
    "人民币": "元",
    "积分": "点",
    "点数": "点",
    "服务点": "点",
    "工单": "单",
    "人小时": "人时",
    "工时": "人时",
    "人天": "人日",
    "个月": "月",
    "场次": "场",
}
DOMAINS = {
    "time": r"首响|首次响应|响应时限|停机窗口",
    "throughput": r"每秒|吞吐量",
    "conversion": r"签约率|转化率|达成率|通过率",
    "loans": r"借走|借出|借用.{0,7}\d|归还|借了",
    "points": r"服务包|扣点|(?<![盘实])点数|服务点|次卡",
    "stock": r"清点|盘出|库里|调入|调出|库存|结存|盘点|在库|在手|存货|期初|期末|盘库|账面|仓库.{0,8}入库|月初.{0,8}未结|工单.{0,8}新进|出入库|盘存|实盘|入库|出库|在账|账实",
    "invoice": r"应开|红票|红字|蓝票|蓝字",
    "income": r"回款|到账|实收|应收|收款|收回|收齐|进账|尾款|首款|收了|收到.{0,8}元|入账|收妥|回笼|落袋",
    "quote": r"报价|合同总额|合同金额|合同价",
    "coverage": r"去重|不同的|不同学员|签到",
    "effort": r"人时|人小时",
    "goods": r"配送|交货|交付|送达|要交|应交|约定|承诺|验收|签收|收货|到货|发货|发出|迁移|履约|应发|订单|订购|订了|下单|合同|应到|应送|供货",
    "service": r"演示|接待|来电|接听|答疑|咨询时长|服务量|巡检|上门|巡查|工单|服务|巡维|维保|培训|支持|咨询|处理|应做|考核|工时|保养|巡检|检修|维护|走访|回访",
}
ASK = re.compile(
    "差.{0,2}[块台条根米个通套家场张把轮件]|相符|对得上|相同|等于|同一个数|同一数|数对得上|对一下|比较|相差|差[多少几额距异]|有差|差了|还差|偏差|缺[口几多]|还欠|剩[余多几]|还剩|还要补|是否|持平|相等|够不够|一致|对得上|对上|收齐|交齐|齐了|收足|还少|达标|达成|够吗|够了|多了|少了|多收|少收|抵平|一样|平了|平吗|够不|吻合|算平|满足|符合|超了|短了|缺了|还需|还缺|对不对|核对|超出|有没有差|核算|算算|相符|缺多少|少几|刚好|平账|对齐|齐没|齐不|还要交|相同|完成没|够没|正好|对账|还应"
)
BLOCK = re.compile(
    "字段|按钮|菜单|定义|怎么解释|例句|改名|什么意思|是什么意思|下拉|筛选|导出|术语|报表查询|界面|图标|怎么填|走势图|教科书|试卷|练习题|词条"
)
TARGET = re.compile(
    "该付|要给|[年月周日季]报|报的|报了|目标|预算|核定|应收|应交|计划|要求|约定|应付|应开|合同|报价|承诺|借走|借出|借了|上限|下限|至少|须交|要交|原定|配额|标准|验收线|需交|订购|下单|订了|要做|应完成|应到|规定|指标|下限|封顶|签了|应发|应做|考核|应有|需做|应送|订货|订单|总额|买了|批了|保底|定下|订下|基准"
)
ACTUAL = re.compile(
    "实际|实收|实结|实测|实做|实发|实到|已[交收付开做签]|完成|成功|验收了|签收|发出|交付了|[到进入]账|归还|收到|收回|交了|做了|还了|共收|付了|结算|发了|已验收|回了|回款|收了|已做|缴了|累计|入库|出库|花了|达成|新进|结单|交齐"
)
SNAP = re.compile(
    "数到|数完|盘点|盘出|盘库|盘存|实盘|清点|账面|账上|账载|月底报表|期末记录|系统显示|系统记|台账|账本|账存|盘到|数出|实存"
)
ANCHOR = re.compile(
    r"(?:[A-Z甲乙丙丁东西南北][区仓库站店厂组单]|[A-Z甲乙丙丁](?:项目|合同|订单|标包|客户|仓库)|(?:项目|合同|订单|标包|客户|仓库)[甲乙丙丁A-Z]\d*)"
)
META = {
    "time": "服务时限",
    "stock": "结存核对",
    "goods": "履约数量",
    "invoice": "票面净额",
    "loans": "借还数量",
    "points": "服务额度",
    "income": "应收与实收",
    "quote": "报价与结算",
    "coverage": "去重覆盖",
    "effort": "投入工时",
    "service": "服务量",
    "throughput": "吞吐量",
    "conversion": "转化率",
}


@dataclass(frozen=True)
class Fact:
    part: int
    value: Fraction
    unit: str
    before: str
    after: str
    owner: str
    role: str
    month: str = ""


@dataclass(frozen=True)
class Relation:
    text: str
    domain: str
    facts: tuple[Fact, ...]
    issue: str = ""


def norm(raw):
    body = normalize("NFKC", raw).replace("两", "二")
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", re.sub(r"\s|@", "", body))


def classify(before, after):
    if re.search("要求|承诺|计划|应当|应在|必须|原定|约定", before) and not re.search(
        "实际|已[经付完成]|完成了|结果|确认收到", before
    ):
        return "target"
    if SNAP.search(before) or re.search("实盘|盘点数|账面数", after):
        return "snapshot"
    if re.search(
        "原来有|起先|原先有|带了|[前时]有|早上库里|接手时|期初|上期结转|开账|月初|开盘|原有|初始|开仓|早上有|上月结存|起初",
        before,
    ):
        return "opening"
    cues = [
        (m.start(), r)
        for p, r in [(ACTUAL, "actual"), (TARGET, "target")]
        for m in p.finditer(before)
    ]
    if cues:
        return max(cues)[1]
    if re.match("到账|实收|入库|已收|已交|已签收|已完成", after):
        return "actual"
    return "other"


def facts(body):
    owner = month = ""
    for part, clause in enumerate(re.split("[,。;!?、]", body), 1):
        matches = list(AMOUNT.finditer(clause))
        if not matches and (names := ANCHOR.findall(clause)):
            owner = names[-1]
        start = 0
        for i, m in enumerate(matches):
            before = clause[start : m.start()]
            after = clause[
                m.end() : matches[i + 1].start() if i + 1 < len(matches) else None
            ]
            names = ANCHOR.findall(before)
            if names:
                owner = names[-1]
            raw = m["num"]
            if (
                m["unit"] == "月"
                and not m[0].endswith("个月")
                and not re.search("连续|服务|满|为期|持续|共计|实际|时长", before)
            ):
                month = str(_number(raw))
                continue
            if before.endswith("第") and m["unit"] in (
                "笔",
                "单",
                "批",
                "次",
                "场",
                "个",
                "组",
            ):
                continue
            if not raw[0].isdigit() and (
                before.endswith(("第", "另", "同", "每", "其中"))
                or (raw == "一" and m["unit"] == "人" and after.startswith("全天"))
                or raw == "一"
                and not before.endswith("最后")
                and m["unit"] in ("次", "笔", "个", "批", "场", "组", "家", "点", "单")
            ):
                continue
            start = m.end()
            val = (
                _number(raw)
                * {"千": 1000, "万": 10000, "亿": 10**8, None: 1}[m["scale"]]
            )
            unit = m["unit"]
            if unit == "块" and re.search(
                "库存|仓库|实盘|存货|入库|块(?:电池|屏|板|硬盘|卡)|盘点|签收", body
            ):
                unit = "块件"
            if unit == "万元":
                val *= 10000
                unit = "元"
            yield Fact(
                part,
                val,
                ALIASES.get(unit, unit),
                before,
                after,
                owner,
                classify(before, after),
                month,
            )


def bind(raw):
    body = norm(raw)
    if (
        not ASK.search(body)
        or BLOCK.search(body)
        or (
            _OFF.search(body)
            and not (
                "车间" in body
                and re.search("订单|履约|签收", body)
                and not _OFF.search(body.replace("车间", ""))
            )
        )
    ):
        return None
    domains = [d for d, p in DOMAINS.items() if re.search(p, body)]
    if re.search("清点|盘点|实盘|盘出|数完|数到|调入|调出", body) and re.search(
        "入库|出库|领走|借出|发了|调[走出入]|原来有|收回|带了|[开收]工|开场", body
    ):
        domains.insert(0, "stock")
    if (
        re.search("送达|交付|签收", body)
        and re.search("承诺|约定|计划|合同|应交", body)
        and not re.search("库存|盘[点存]|账存", body)
        and "goods" in domains
        and domains[0] == "stock"
    ):
        domains.insert(0, "goods")
    if (
        "stock" in domains
        and re.search("账存|库存|结存|期初", body)
        and re.search("盘点|清点|实点|盘存|实盘", body)
    ):
        domains.insert(0, "stock")
    if not domains:
        return None
    domain = domains[0]
    rows = tuple(facts(body))
    if not rows:
        return None
    cash = any(x.unit == "元" for x in rows)
    if (
        cash
        and ("income" in domains or "quote" in domains)
        and domain not in ("invoice", "stock")
    ):
        domain = "income" if "income" in domains else "quote"
    if (
        cash
        and domain in ("quote", "income")
        and re.search(
            "件数|台数|签收量|交齐|服务次数|发齐|数量.*差|差.*[件台场次]", body
        )
        and any(
            a.role == "target" and a.unit not in ("元", "%", "月", "天") for a in rows
        )
    ):
        domain = "goods"
    if not cash and domain in ("income", "quote", "invoice"):
        domain = next(
            (d for d in domains if d not in ("income", "quote", "invoice")), None
        )
        if not domain:
            return None
    if (
        domain == "goods"
        and "service" in domains
        and re.search("巡检|上门|服务|巡查|维保|回访|工单|维护", body)
        and any(r.unit in ("次", "小时", "单", "场", "项", "人时") for r in rows)
    ):
        domain = "service"
    if (
        domain == "stock"
        and not any(x.role in ("snapshot", "opening") for x in rows)
        and not re.search("库存|入库|出库", body)
    ):
        domain = next((d for d in domains if d != "stock"), "stock")
    if re.search(
        "预算|实耗|人天|人日|成本|支出|实付|经费|报销|工时费|花费|实际花|花了", body
    ) and not re.search("应收|回款|实收|应开票|库存|首响|报价.{0,22}结算", body):
        return None
    if (
        domain in ("goods", "service")
        and cash
        and any(
            x.unit not in ("月", "天", "元", "%") and x.role == "target" for x in rows
        )
        and re.search("件数|台数|数量|交付量|签收量|达标|次数|交齐|发齐|履约", body)
    ):
        rows = tuple(r for r in rows if r.unit != "元")
        cash = False
    if domain in ("goods", "service") and (
        cash
        or not any(
            x.unit not in ("天", "月", "小时", "人", "分钟", "人时", "人日", "秒", "%")
            for x in rows
        )
        and not re.search(
            "服务量|培训|服务时长|服务时数|服务工时|服务小时|工单量", body
        )
    ):
        return None
    if not re.search(
        r"同一个数|等于|同一数|一样|差|剩|还需|补几|达标|相符|相等|核对|对得上|一致|还欠|够|齐|收足|缺口|多了|少了|对上|超出|目标|对账|持平|相同|吻合|符合|满足|正好|刚好|偏[高低]",
        body,
    ):
        return None
    # Leave payroll, cost allocation and effort formulas to the earlier journal.
    if domain in ("income", "quote", "invoice") and not re.search(
        "该付|应收|回款|回笼|收回|合同[价金总款]|合同.{0,8}收|应开|蓝字|报价|收款目标|到账目标|开票目标|尾款.{0,8}到账|款项|催收|目标.{0,6}元",
        body,
    ):
        return None
    if (
        domain in ("goods", "service", "coverage", "stock")
        and re.search(
            "(?<![收开完竣])工时|小时|人时|人天|个半|分钟|开销|租金|借款", body
        )
        and not re.search(
            "培训时长|答疑时长|服务时|服务量|共服务|约定服务|已服务|工单量|签收|出库|入库",
            body,
        )
    ):
        return None
    if (
        domain == "time"
        and "点" not in body
        and ":" not in body
        and not re.search("首响|首次响应", body)
    ):
        return None
    if domain == "effort" and not re.search("每人.{0,8}小时|开工时间", body):
        return None
    if domain == "conversion" and not any(x.unit == "%" for x in rows):
        return None
    if (
        domain == "coverage"
        and "service" in domains
        and re.search("门店|客户数|商户|工单|办结", body)
    ):
        domain = "service"
    if domain == "coverage" and not re.search("去重|培训|签到人数|重复名单", body):
        return None
    if (
        domain == "service"
        and not re.search("目标|约定|承诺|要求|应做|指标", body)
        and not any(x.role == "target" for x in rows)
        and re.search("预约", body)
        and re.search("计划|改期|移至", body)
    ):
        rows = tuple(
            Fact(x.part, x.value, x.unit, x.before, x.after, x.owner, "target", x.month)
            if "预约" in x.before
            else x
            for x in rows
        )
    if (
        domain in ("goods", "service")
        and not any(x.role == "target" for x in rows)
        and not re.search(
            "应交|达标|交货|实收|签收|交齐|收齐|履约|达成|差额|目标|应完成|[年月周日季]报|承诺",
            body,
        )
    ):
        return None
    if (
        domain in ("goods", "service")
        and len(rows) < 2
        and not re.search(
            "差多少|相差|达标|交齐|一致|履约|达成|差额|目标|应完成|足够|持平|还差", body
        )
    ):
        return None
    owners = {r.owner for r in rows if r.owner}
    issue = ""
    if len(owners) > 1:
        selected = ANCHOR.findall(re.split("[,。;!?]", body.rstrip("!?。"))[-1])
        if (
            len(set(selected)) == 1
            and selected[-1] in owners
            and all(x.owner for x in rows)
        ):
            rows = tuple(x for x in rows if x.owner == selected[-1])
        else:
            issue = "owner"
    months = {r.month for r in rows if r.month}
    if len(months) > 1 and not re.search("季度|跨月|合计|全[年季]|所有月份", body):
        scoped = {r.month for r in rows if r.role == "target" and r.month}
        if len(scoped) == 1 and all(x.month for x in rows):
            rows = tuple(x for x in rows if x.month in scoped)
        else:
            issue = "scope"
    if domain == "income" and any(
        re.search("应收|回款目标|到账目标|收款目标|收款任务|目标回款", x.before)
        and x.unit == "元"
        for x in rows
    ):
        rows = tuple(
            x
            for x in rows
            if not (
                re.search(
                    "合同总额|合同金额|合同价|订单金额|合同总价|合同额|合同款总计",
                    x.before,
                )
                and x.role == "target"
                and not re.search("应收|目标", x.before)
            )
        )
    if re.search("美元|欧元|港元|美金|港币|外币", body):
        issue = "currency"
    if re.search(r"[-−负]\d+|\d+[-~至]\d+|大约|估摸|约莫|[大约近]约?\d+左右", body):
        issue = "range"
    return Relation(body, domain, rows, issue)
