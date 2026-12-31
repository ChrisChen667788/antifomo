"""Identify the object of a request before looking up lessons.

Only reason and kind are public. Never persist, log or display focus.
"""

import re
import unicodedata

from enterprise_library import clean

_REASONS = {
    "field": "提问涉及界面操作或显示文字，未据此推断项目经历。",
    "report": "提问涉及查表或填报记录，未据此推断项目经历。",
    "definition": "提问涉及术语含义，未据此推断项目经历。",
    "unrelated": "提到的事项已排除或与项目复盘无关。",
    "business": "已按提问中的项目事项查找复盘原因。",
    "uncertain": "暂时无法确定提问对象，请补充发生了什么。",
}
# Preserve grouping marks between digits, decimals and quoted UI strings.
_PARTS = re.compile(
    r'“[^”]*”|「[^」]*」|"[^"]*"|'
    r"(?P<cut>[。；;？！!?]|(?<!\d)[,，]|[,，](?!\d)|(?<!\d)\.(?=\s)|"
    r"而是|但是|不过|另外|反而|只想问|只查|只看|\b(?:but|instead|also)\b)",
    re.IGNORECASE,
)
_QUOTE = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"')
_DEFINITION = re.compile(
    r"什么叫|啥叫|何谓|什么意思|啥意思|(?:具体|是)?指(?:什么|啥)|怎么定义|"
    r"(?:人天|人月|人日|工时|返工|复用|复测|依赖).{0,10}(?:区别|区分|在这里怎么解释)|"
    r"大白话.{0,5}解释|(?:这|那).{0,3}个词|名词|术语|词语|词条|这个词|概念(?!验证)|(?<!自)定义|含义|释义|词义|"
    r"^(?:请问|想问下|解释一下)?什么是|"
    r"\b(?:define|definition of|meaning of|what (?:does .+ mean|is (?:a |an )?\w+[ ?]*$))\b"
)
# Controls and aggregate lookups often contain real cause names as values.
# Identify the requested operation before matching the words in those names.
_CONTROL = re.compile(
    r"(?:问号|提示|帮助|状态)图标.{0,8}(?:挪|移动|改|隐藏|换)|输入框|复选框|勾选框|选择框|单选框|下拉框|字段名|键盘挡|"
    r"(?:这|那)(?:个字段|一栏|列|个开关)|(?:详情|登记|设置|审批)页(?:上|里|的)"
)
_AGGREGATE = re.compile(
    r"(?:周报|月报|年报|报表|看板).{0,12}(?:拉|导|查|取|下载|筛).{0,35}(?:清单|列表|明细|排名|排行|台账)|"
    r"(?:查到|查看|查一下|能查|统计).{0,36}(?:总数|排名|排行|单量|数量|有几[笔单个])|"
    r"(?:单量|数量|金额)(?:排行|排名)|(?:工单|订单|商机|客户|项目)按.{1,8}(?:汇总|统计|分组)|"
    r"(?:查|看|筛选|统计|下载|汇总|导出).{0,34}"
    r"(?:次数|合同数|订单数|项目数|通过率|排行榜|对照表|统计图|趋势图|汇总表|项目名单)|"
    r"(?:按.{1,6}(?:汇总|分组|拆分)|订单|项目).{0,8}导出|"
    r"(?:趋势图|按.{1,6}分组|按.{1,5}(?:做|出)图)|"
    r"(?:报表|周报|月报|年报|看板).{0,10}(?:筛出|查找|查询|查看)"
)
_EVENT = re.compile(
    r"乱码|偏差|拿过来|能用|沿用旧|直接用|贴反|做反|映射错|贴错|做错|出错|报错|漏掉|打回|返修了|验收(?:没过|失败)(?!次数|率)|"
    r"重新(?:测|验|做)|重做|提测|补丁|(?:甲方|客户).{0,6}(?:临时|又要|希望|要求)|"
    r"要(?:做|开发|加|改造|定制)|还得|预留|估[几多]|要多少|(?:迁移|开发).{0,8}工时"
)
_FIELD = re.compile(
    r"按钮|文案|标签|提示语|提示文字|页签|状态栏|下拉|菜单|枚举|字段名|^字段$|"
    r"(?:这[个一]?|那[个一]?|的|列|表|库|状态|名称|选项|[”」\"])(?:字段|状态值)|"
    r"(?:字段|状态|界面|页面|标题|表头|图标|开关|选项|图表|提示).{0,12}"
    r"(?:名称|叫|显示|文字|里|上|颜色|英文|中文|切换|翻译|改成|选哪|可见|在哪|怎么填)|"
    r"(?:改|切换|换).{0,8}(?:字号|颜色|名称|浅灰|字体|英文|中文)|"
    r"(?:后台|系统里).{0,9}(?:选哪个|在哪点|新增.{0,5}角色)|"
    r"\b(?:button|label|tooltip|dropdown|menu|caption|field|status text)\b"
)
# Explicit lookups refer to existing data, even if a column is named
# after a project event. Building or fixing an export is still project work.
_LOOKUP = re.compile(
    r"(?:导出|打印|查[询看]?|调取|下载|筛选|检索).{0,18}"
    r"(?:报表|台账|审批号|编号|单号|流水号|历史明细|归档记录)|"
    r"(?:台账|清单|报表|登记簿).{0,16}(?:筛选|排序|查询|过滤|模糊查)"
)
_REPORT = re.compile(
    r"(?:报表|统计表|明细表|预测表|进度表|看板|工时表|表格|大屏|图表|月报|周报|记录表|报工单)"
    r".{0,12}(?:里|筛选|统计|显示|查询|导出|排序|口径|查看|按(?:班组|部门|地区|月|天)|填|写)|"
    r"(?:查[看询]?|统计|导出|汇总|筛选|下载|打印|按.{1,5}分组).{0,14}"
    r"(?:报表|数据表|明细|记录|[年月周]报|看板|已填|已报|实际投入|实际工时|工时表)|"
    r"(?:工时|人天|人日|工作量).{0,9}(?:登记|填报|填哪|补录|记在|怎么填|已报|统计表|记录|明细)|"
    r"(?:填报|补录|补报|登记(?!的)|填了|填本|已报|补填).{0,10}(?:人天|工时|小时|工作量)|"
    r"工时(?:已经|都)?在系统里|报了多少|报工(?!作量|时差)|缺陷等级|缺陷率|返工率|平均等待|等待时长|"
    r"\b(?:timesheets?|time sheet|log hours|export|filter|reporting dashboard)\b"
)
_OTHER = re.compile(
    r"(?:车间|生产线|零件|实物|工厂|产线|商品|工件|质检).{0,9}(?:返工|复验|返修|重检)|"
    r"(?:返工|复验|返修).{0,9}(?:批次|零件|车间|工件|批号)|免复验|返工单|"
    r"(?:连接|多路|端口|线程|信道|频分|时分|网络|会员号|号码|tcp|http)\s*复用|"
    r"(?:股权|函数|软件包|包管理|循环|传递)依赖|依赖(?:包|库|树|版本)|"
    r"免费(?:版|试用|券|会员)|赠品管理|登录地址|租户隔离|含不含税|"
    r"(?:续签|转化|续费|完成|出勤|在线|复用|达成|回款|命中)率|"
    r"\b(?:connection reuse|multiplexing|factory rework|package dependencies)\b"
)

# Scope is already covered only on an affirmative statement. Questions about
# coverage, requests for free work and missing access still need business review.
_COVERED = re.compile(
    r"(?<!不)(?<!不在)(?<!不在原)(?:合同|原定|签约|约定)范围内(?:的|了|$)|"
    r"(?:本来|原本|早就|已经|明确|一直|本就|原先).{0,9}(?:合同[内里]|范围[内里]|清单[内里])(?!没|不|未)|"
    r"(?:原合同|合同里?|原约定|原清单|协议|原范围|原报价).{0,5}"
    r"(?:本来就|已|原本就|本就|明确|写明)(?:经)?(?:包?含|约定|写|列|送|覆盖)|"
    r"(?:属于|就在|仍在|已在|算在)(?:原定?|原有|现有)?(?:合同|约定|范围|清单|报价)(?:范围)?[里内]|"
    r"\balready (?:in scope|included|covered)\b"
)
_NEGATIVE = re.compile(
    r"(?<![是要需能可算分])(?:先不[看问估谈查算管提]|别再?(?:查|讲|看|提|估|算|管|推)|"
    r"不(?:要|用|必|想|需要)(?:再)?(?:查|看|问|讲|谈|估|算|管|提|推)|"
    r"不(?:测算|估算|讨论|关心|考虑|涉及|打算|想看|查|谈|看)|排除|先放一边|忽略|不是(?:在|要|想|让|说|问)?)|"
    r"(?:明确|一概|这次|此次|这回|先|暂时)(?:不再|不用|不需要|不估)(?!重|从头|加钱|付费)|"
    r"(?<![有需要])(?:不(?:再)?(?:沿用|复用|追加|增项)|没(?:有)?(?:要求|让|叫).{0,5}(?:加|送|增)|"
    r"(?:没|未)(?:有)?(?:留下|遗留|发现)(?:任何|新的)?(?:整改|返工|缺陷))|"
    r"(?<![有需])(?:没(?:有)?|未|不需(?:要)?|不用|无需|不允许|禁止|不用再)(?:再|任何|安排|发现|提|出现过?|发生|要求)?"
    r"(?:新增|追加|多做|赠送|缺陷|故障|返工|返修|整改|复验|重测|外部依赖|等待|沿用|复用|用旧|加项)|"
    r"(?:与|跟|和).{1,8}无关|\b(?:ignore|skip|exclude|not about|no need to|not a blocker|don't show|didn't reuse)\b"
)
# Strong evidence that the object itself is work, even if it is a UI or report.
_WORK = re.compile(
    r"(?:合同|清单)(?:里没|中没|之外|以外|外|没写|未列|不含)|超出.{0,4}(?:约定|合同)|"
    r"(?:临时|又|额外|免费|要求|希望|还要|另外|再).{0,4}(?:加|增|做|开发|送|定制|改造)|"
    r"装反|重贴|贴错|贴反|重新打标|增补(?!协议号)|追加|变更单|增项|白做|重做|推倒|退回|打回|丢记录|打错|漏掉|做错|写错|映射错|算错|故障复发|"
    r"验收(?:没过|失败|未过|不通过|没通过|挂了)|(?:要|得|需|又|被迫)返工|重新(?:验证|验收|测试|部署)|"
    r"没(?:给|发|开|批|交|到)|未(?:给|开|批|到|就绪)|(?:还在|在|一直|只能|要|干)等|卡在|卡住|"
    r"(?:上个项目|现成|原有|旧).{0,12}(?:脚本|模块|模板).{0,12}(?:能用|可用|能套)|"
    r"漏估|少估|低估|估少|估低|估错|预估|预留|怎么估|"
    r"(?:需要|估|还要|得|要|安排|再派|耗费|占用).{0,7}(?:多少|几|多久)|"
    r"(?:复用|沿用|套用|借用).{0,9}(?:老|旧|原有|上次|现成|模块|脚本|组件|代码)|省下|节省|"
    r"\b(?:failed acceptance|blocked by|waiting for|(?:vendor|client|supplier) (?:hasn't|has not|didn't)|out of scope|estimate effort|no extra (?:charge|fee))\b"
)
_TOPIC = re.compile(
    r"返工(?!单)|补丁|回归测试|修掉|整改|复验|复测|重测|缺陷|延期|修复|打回|"
    r"联调|卡点|阻塞|迟了|等了|等.{0,5}(?:客户|合作方|供应商|接口|授权|审批)|"
    r"加项|新需求|新增|白送|加需求|超范围|免费加|赠送|复用|沿用|节约|省工|"
    r"计划投|实际(?:用|比|也|投|花)|原定.{0,5}人|用了|小时|工期|人天|人日|工时|排期|"
    r"还没出|还没来|没到位|没收到|估算|预算|实耗|花了|持平|差额|成本|工作量|"
    r"\b(?:rework|reuse|budget|estimate|retest|dependency|scope|effort|blocked)\b"
)


def _clauses(raw):
    start = 0
    for match in _PARTS.finditer(raw):
        if match["cut"]:
            yield raw[start : match.start()].strip()
            start = match.end()
    yield raw[start:].strip()


def _kind(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    # A button named "验收失败" is not evidence of an actual failed acceptance.
    body = _QUOTE.sub("", text)
    if _NEGATIVE.search(body):
        return "unrelated"
    if _DEFINITION.search(body) or (
        len(_QUOTE.findall(text)) >= 2
        and re.search("区别|怎么区分|差在哪|有何不同", body)
        and not _EVENT.search(body)
    ):
        return "definition"
    if not _EVENT.search(body):
        if _CONTROL.search(body):
            return "field"
        if _AGGREGATE.search(body):
            return "report"
    if _COVERED.search(body) and not re.search(
        "是否|是不是|算不算|有没有|吗|能否|又要|临时|额外|还要|合同外", body
    ):
        return "unrelated"
    if re.search(r"是字段|这.{1,2}个字|只是文案|just a label", body):
        return "field"
    if _OTHER.search(body) and not re.search(
        "开发|系统|接口|上线|软件|实施|验收失败|联调|做错", body
    ):
        return "unrelated"
    if _LOOKUP.search(text) and not re.search(
        "漏掉|做错|出错|有误|失败|重做|报错|验收|改造|工期|开发|上线|新增|定制|迁移|预留",
        body,
    ):
        return "report"
    if _WORK.search(body) or (
        re.search("刚好|刚巧|恰好|正好|相等|偏差", body) and _TOPIC.search(body)
    ):
        return "business"
    if re.search(
        r"(?:收工|最后|实际|结项|完工|最终|已合计|结算时).{0,6}"
        r"(?:记了|填了|报了|登记|投入|开支|支出|实付|核销|付了).{0,8}"
        r"[零一二两三四五六七八九十百千万半\d]\s*个?(?:小时|元|工时|人天|人日|人月)",
        body,
    ):
        return "business"
    if _FIELD.search(text) or (_QUOTE.search(text) and "状态" in text):
        return "field"
    if _OTHER.search(text):
        return "unrelated"
    if _REPORT.search(text):
        return "report"
    # Split budgets can omit the unit after the first installment.
    if re.search(
        r"(?:批了|排了|原排|实付|实录|支出|实际|结项|核销|计划|合计|一共|出账|入账|发生|人均|"
        r"总共|另外付|付款|报销|核准|支了|拨了|花掉|预留).{0,10}[一二两三四五六七八九十百千万半\d]|"
        r"[零一二两三四五六七八九十百千万半\d]\s*个?(?:人月|万元|元|块钱|美元|分钟)|"
        r"(?:尚未|还没|没有|没|未)(?:结清|计入|核清|入账|计完|算完|报齐)|"
        r"(?:只算|单看|只计|仅看).{1,12}(?:区|部|费|项目|单|成本|团队|站点)$",
        body,
    ):
        return "business"
    return "business" if _TOPIC.search(text) else "uncertain"


def interpret(raw: str) -> dict:
    """Keep ambiguous input available for project vocabulary and clarification."""
    clean(raw, 160)
    parts = [(part, _kind(part)) for part in _clauses(raw) if part]
    # Attach short continuations to their object without swallowing another
    # project event, a ledger amount or an unsettled-cost qualification.
    for index in range(1, len(parts)):
        prior, previous = parts[index - 1]
        text, kind = parts[index]
        if (
            previous == "report"
            and kind == "business"
            and re.search(
                r"(?:项目|合同|订单|工单|客户).{0,6}(?:几[个家单条]|多少[个家单条])",
                text,
            )
            and not _EVENT.search(text)
        ):
            parts[index] = (text, "report")
        if (
            kind == "definition"
            and previous == "business"
            and re.search(r"这.{0,3}(?:个词|种说法|个概念|个术语)", text)
            and not _EVENT.search(prior)
            and not re.search(r"实际|花了|预算|还没|未结|[0-9]", prior)
        ):
            parts[index - 1] = (prior, "definition")
    excluded = [kind for _, kind in parts if kind not in {"business", "uncertain"}]
    business = [part for part, kind in parts if kind == "business"]
    if not excluded:
        kind = "business" if business else "uncertain"
        return {"kind": kind, "focus": raw, "reason": _REASONS[kind]}
    if business:
        return {
            "kind": "business",
            "focus": "，".join(business),
            "reason": "已略过无关或排除的内容，仅按其余项目事项查找。",
        }
    kind = next((k for k in excluded if k != "unrelated"), "unrelated")
    return {"kind": kind, "focus": "", "reason": _REASONS[kind]}
