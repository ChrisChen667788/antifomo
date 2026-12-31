"""Chinese work events. Text is transient; projections include only fixed public enums."""

import re
from dataclasses import dataclass
from unicodedata import normalize

from enterprise_intent_context import _QUOTE, _clauses, _kind
from enterprise_request_model import predict, purpose

# Each pattern binds a predicate to a compatible subject/object in its own clause.
# Causal and contrast markers are retained separately from temporal information.
PARTY = r"(?:对面|客户|甲方|对方|业主|校方|院方|局方|物业|厂商|厂家|原厂|乙方|伙伴|承包商|供应商|提供商|供货商|厂方|渠道|总部|代理商|集成商|上游|外协|外包|运营商|园区|外部|第三方|总包|实验室|制片方|站方|银行|分行|信息科|数据方|现场方)"
RESOURCE = r"(?:授权码|施工证|测试账号|公章|盖章|签字|签批|样本|样件|清单|批复|账号|环境|授权|权限|钥匙|白名单|令牌|材料|接口|图纸|资料|样例|协议|证件|数据|端口|证书|名单|线路|机柜|网络|测试库|许可|排期|窗口|场地|签章|设备|回执|凭证|通道|文件|地址|原件|报告|原稿|画面|货|卡号|密钥|介质|场所|代码表|字典|点位|样机)"
ASSET = r"(?:组件|成果|合同范本|底稿|模版|模板|方案|清单|样例|文档|旧版|脚手架|框架|案例|模块|接口|资料|基线|用例|模型|轮子|表格|脚本|流程|图纸|工具|做法|代码|知识库|资产|架构|零件|底座|课件|纸样|底子|模子|程序|包|适配器|配置|一套|那套|版本|这套|引擎|话术|图|文案|看板)"
HOURS = r"(?:个人|人手|人力|人日|工日|人天|人工|人时|人月|人周|个人日|工时|小时|钟头|工程师|实施|顾问|开发|测试|工作日|天|周|个班|位|名|人|班次|工期|工作量|投入|同事)"
WAIT = r"(?:迟迟|没|未|拖着|压着|扣着|卡着|不肯|不让|不批|不放|不给|不发|不回|不到账|没能|待定|缺|还得等|一直等|还在等|拿不到|等不到|等着|等了)"
WRONG = r"(?:不合格|失败|出错|报错|做反|弄反|印反|做短|没按|颠倒|掉线|重复扣|漏[记掉数导发了填]|算错|错位|错了|[贴接写签填印标画抄敲输对绑配导装]错|不对劲|不通过|没过|没通过|有误|乱码|跑偏|偏了|对不上|不达标|不符合|不准|装反|坏了|打回|打了回来|被退|驳回|被拒|故障|崩了|崩溃)"
FIX = r"(?:要换|得换|换掉|拆了重|重[写做跑装来导验测排画算刷搭修打发查录配建]|返场|再[做跑测验改查来走刷打修过]|重新|从头来|推倒|修[正改复补好完掉了]|回炉|返修|返工|改了|要改|补救|整改|修一下|修一遍|拆回|订正|复查|复验|复测|回归测试)"
DOMAIN = re.compile(
    r"客户|项目|需求|合同|方案|报价|预算|签约|标书|签单|部署|投产|试点|交付|工程|上线|实施|安装|验收|对接|联调|迁移|投标|联测|接口|接入|适配|变更|工单|咨询|开工|人天|排期|商机|测试|复盘|卡住|进场|招标|甲方|系统|门店|原厂|运维|售后|服务商|提测|定制|开发|签字|工作量|现场"
)
_FAILURE = re.compile(WRONG)
_REPAIR = re.compile(FIX)
_SCOPE = re.compile(
    rf"{PARTY}.{{0,13}}(?:又|还(?!没|未|在等)|临时|突然|另外|额外|新|顺便|顺手|再).{{0,6}}(?:加|增|搭|要|提(?!供|交)|塞|做|想|送|带|让|要求|希望)|"
    r"(?:新提|临时|额外|白送|多加|加做|追加|赠送|附带|顺带|捎带|免费|顺手|顺便|再送|搭送).{0,8}(?:一|两|[0-9]|也|把|份|开通|支持|需求|服务|功能|版|做|加|送|接)|"
    r"(?:合同|原[来约签有]|之前|当初|清单|标书|报价|约定|签的|签过|范围|原单|原包).{0,14}(?:没(?:有)?[写提包列算含约报涵承]|不(?:包含|包括|含|在)|之外|以外|未[含列包写]|只[写包含列约签算]|以外|外的)|"
    r"合同外|超出.{0,6}(?:承诺|合同|原|范围)|不(?:在|属于).{0,6}(?:合同|报价|原有|约定|范围)|白送|白干|不加钱|一分(?:钱)?(?:也|都)?不加|分文不加|不另收|不另付|不肯加价|不想加钱|走增补|单独报价|另签|变更单|另算钱|扩围|加项|增项|新增需求|超范围|免费加|无偿加|范围蔓延"
)
_REWORK = re.compile(
    rf"{WRONG}.{{0,15}}{FIX}|(?:验收|交付|提测|联测|客户|测试|检查|结果|上线|版本|试运行|系统|对账|程序|导出|演示|试装|联调|现场).{{0,14}}{WRONG}|"
    rf"{FIX}.{{0,12}}(?:一遍|一轮|一趟|确认|问题|再验|再测|故障|缺陷|错误|核验|复核|重新|重跑|复测|修复)|"
    r"返工|返修|修复|修补|返场|整改|回炉|重测|复测|复验|重新验收|修好再|退回来改|推倒重来|重新做|重新部署|修完|重新测|打回|补丁.{0,6}(?:再|必须|重)|被退回|缺陷|验不过|验不掉"
)
_ESTIMATE = re.compile(
    rf"(?:需要|估|要|得|留|安排|耗|投|派|干|配|花|有|占|用|腾|搭|报|预备|出动|还缺|算|准备|再加|加派|喊|上).{{0,11}}(?:几|多少|多长|多久|多大).{{0,5}}{HOURS}|"
    rf"(?:几|多少).{{0,4}}{HOURS}.{{0,7}}(?:能|够|合适|才|搞定|起步|来做)|"
    rf"(?:估|预算下|测算|粗算|算下|算算|核一下|估摸|报个数|预估|算一算|排一下|先算|预算一下|估计).{{0,13}}{HOURS}|"
    rf"{HOURS}.{{0,9}}(?:怎么估|够不够|还差|得多|预估|估一|要报|缺口|怎么排|要几|估个|怎么算|要多少|得几)|"
    r"低估|估少|高估|估漏|漏估|估错|赶得上吗|要不要.{0,6}(?:人手|加人|增援|增派)|(?:大概|预计|还要|还得|需要|得花|要花|估).{0,9}(?:多久|几天|多长时间|多少工)|估工|估时|重新估|估算(?:下|一|工作)|工期多长|人力缺口|多少人天|得来几人"
)
_DEPENDENCY = re.compile(
    rf"{PARTY}.{{0,14}}{WAIT}|{RESOURCE}.{{0,10}}{WAIT}.{{0,8}}(?:发|通|到|给|下|交|来|开|批|回|出|放|齐|提|寄|好|拿|确认|定|传|签|准备|拨|提供|就绪|办)|"
    rf"(?:等(?:待|着|到|了|不到)?|卡在|卡着|缺了?|少了|没拿到|未收到|未提供|没给|没发|没交|就差|要靠|要看|得靠|取决于|指望|卡死在).{{0,9}}(?:{PARTY}|{RESOURCE})|"
    rf"{RESOURCE}.{{0,9}}(?:攥在|捏在|扣在|掌握在|卡在|悬着|没着落|被卡|批不下|拿不到|要等|还差|要靠|断供)|"
    rf"(?:另一家公司|承建方|外协方).{{0,6}}(?:尚未|还未|还没|未)(?:提供|提交|发送).{{0,5}}{RESOURCE}|"
    rf"(?:拿到|收到|取得).{{0,5}}{PARTY}.{{0,8}}{RESOURCE}.{{0,6}}(?:才能|方可)|"
    rf"(?:{PARTY}|他们).{{0,8}}(?:收回|撤销|撤了|撤掉|关停).{{0,5}}{RESOURCE}|"
    r"外部依赖|前置条件没|受阻于|等批复|等审批|迟迟不[给回发放批]"
)
_REUSE = re.compile(
    rf"(?:复用|套用|沿用|照搬|利旧|搬来|抄用|借用|直接拿|拿来改|移植|复刻|照抄|拿现成|照着改|不必重写|不用从头|免得从头|旧的拿|少写了|省掉了重|不从零|了老项目|省去重|免去重)|"
    rf"(?:旧|老|上回|前次|上次|上个|去年|之前|以前|现有|已有|做过|现成|统一|原有|前一个|存量|通用|前一版|库里的|原先|过往|成熟).{{0,13}}{ASSET}.{{0,13}}(?:拿|搬|用|套|改|省|节约|借|节省|少|继续|移|顶|照|抄|带过来|接着|拼|重写)|"
    rf"(?:用|拿|抄|搬|调|套|借|拷|照着|直接上).{{0,8}}(?:旧|前次|上个|别的|别家|以前|那套|现成|之前|做过|上次|隔壁|上回|原来的|去年|过去|老).{{0,10}}{ASSET}|{ASSET}.{{0,9}}(?:省去|少写|再用|直接套|省下|省掉|拿来|搬来|接着用|省了|直接用|改一改)"
)
PATTERNS = {
    "scope": _SCOPE,
    "estimate": _ESTIMATE,
    "rework": _REWORK,
    "dependency": _DEPENDENCY,
    "reuse": _REUSE,
}
_META = {
    "field": re.compile(
        r"改名|改成必填|显示名|必填项|下拉|菜单|字体|按钮|弹窗|图标|标签页|表头|选项|字段|输入框|占位符|提示语|字段值|侧栏|筛选器|控件|改颜色|默认值|列宽|改文案|筛选项|表单里|勾选|哪里点|点哪里|帮助页|哪一栏|填在哪|在哪填|怎么填|怎么录入|在哪修改|在哪里改"
    ),
    "definition": re.compile(
        r"(?<!不)(?:解释下|怎么解释|含义|啥意思|什么意思|指的?是啥|定义|区别|什么叫|什么是|是指什么|术语|名词|概念|怎么理解|怎么算作|二者|有啥不同|这个词|有何不同|英文怎么说|怎么翻译|打个比方|通俗.{0,8}讲)"
    ),
    "report": re.compile(
        r"导出|下载|列出|查找|查询|统计|排行|看板|总数|占比|报表|台账|汇总|次数|清单里|数据透视|项目数|有几单|有多少单|按.{1,6}分组|明细表|列表|趋势|月报|日报|筛出来|筛出|占多少|分布|哪儿查|在哪查|一共有多少|查一下|查一查|柱状图"
    ),
}
# These are uses of the same nouns in other domains, not project events.
_OFF = re.compile(
    r"连接池|连接复用|多路复用|内存复用|依赖包|软件依赖|包依赖|依赖库|依赖树|网络依赖|循环依赖|依赖注入|传递依赖|第三方库|编译依赖|插件依赖|外部依赖项|npm|pip install|端口复用|信道|套接字|tcp|词典|教科书|试题|选择题|考题|词条|造句|成语|例句|翻译|拼音|英文名|反义词|近义词|同义词|电影|小说|歌词|游戏|菜谱|健身|减肥|球赛|天气|家里|自家|做饭|旅游|旅行|周末去哪|儿子|女儿|家用|私房钱|个人预算|生活费|房贷|家庭|我家|免费试用|免费版|免费资料|免费领|优惠券|会员积分|充值卡|会费|赠品|促销|登录密码|账户余额|账号密码|车间|流水线|质检员|生产线|产品批次|零件返工|返工率|复用率|报销流程|填报|打卡记录|病假|调休|请假|加班费|考勤|年假|工资|员工手册|上班打卡|迟到|收件箱|班车|食堂|会议室预订|快递到哪|快递单号|打印机|wifi密码|名片"
)
_DELIVERABLE = re.compile(
    r"(?:验收|上线|交付|试用|联调|部署).{0,10}(?:打回|失败|报错|错了|没过|通过不了|不通过|修复|要改)|(?:开发|适配|定制|重做|迁移|另做|做错|损坏|重构|改造|重写|新增|加做).{0,12}(?:报表|表单|看板|界面|模块|系统|功能|页面|按钮|导出)|(?:报表|看板|导出|界面|页面|系统).{0,10}(?:算错|乱码|漏数据|有误|跑偏|错位|失败|崩溃|返工|重做)|(?:要|让).{0,7}(?:白送|免费|加做|再加|顺带|额外|新增)|合同外|临时要求|合同没写"
)
_MONEY = re.compile(
    r"预算|批复|报销|工时|结清|实付|实耗|用量|成本|花费|额度|用掉|净额|结算|批了|开销|支出|花了|核算|实际|实记|计划|持平|平账|打平|一分不差|分毫不差|刚好|偏差|入账|账单"
)
_MEASURE = re.compile(
    r"(?:[\d零一二两三四五六七八九十百千万]+)(?:个?小时|人[天时日月]|天|个?工时|分钟|块|元|万|千|%)"
)
_IGNORED = re.compile(
    r"不查|别提|别查|不要看|不再考虑|不考虑|不谈|先不说|不管|忽略|排除|别算|不讨论|不关心|不涉及|不用管|无需再|无需考虑|不是在问|已经解决|问题已解决|不必再|无需返工|无需复测|不要再|不需要再|不用再|没有返工|不用等|没提新|没有新增|没要求|没有要求|没发生|不再需要"
)
_IN_SCOPE = re.compile(
    r"原本就|原来就[包在有]|合同(?:中|里)?已|本就[属在]|明确(?:写明|包含)|已含|没有新增|原价[包含]|不用额外|合同范围内|本来就[有含包]|已在.{0,8}范围|已明确包含|原合同包含"
)
_TIME_PATTERNS = (
    (
        "next",
        re.compile(
            r"下一|下个|接下来|下期|下批|后续|以后|将来|二期|下周|明天|明年|下一轮|下轮|再往后"
        ),
    ),
    (
        "prior",
        re.compile(
            r"上一|上次|上个|之前|以前|上回|上期|一期|原先|前期|昨日|上周|去年|上一轮|上轮|上批"
        ),
    ),
    (
        "closed",
        re.compile(
            r"最终|实付|实记|结算|完工|结清|已付|已验收|实际|封账|关账|已经|实耗|结项|刚刚"
        ),
    ),
)
_BLOCK = re.compile(
    r"耽误|卡住|干等|等着|搁置|搁着|耽搁|没法|动不了|开不了|进不去|不能进|做不了|无法|启动不了|堵住|推迟|拖住|停在|受阻|停摆|没动|延期|还没法|没法开|停工|没戏|延误"
)
_OBJECTS = (
    ("access", re.compile(RESOURCE)),
    ("asset", re.compile(ASSET)),
    ("terms", re.compile("合同|约定|报价|标书|范围|签约")),
    ("cost", _MONEY),
    ("labor", re.compile(HOURS)),
    (
        "acceptance",
        re.compile(r"质量|交付|测试|验收|复验|返工|缺陷|修|改|装反|重跑|试运行"),
    ),
)
_ORDER = ("scope", "rework", "dependency", "estimate", "reuse")
_LOCAL_NEG = {
    "scope": re.compile(
        "没提加项|没提增项|拒绝新增|没有追加|没让|没有让|没要求|没有要求|没新增|没有额外|不要求|无需新增"
    ),
    "dependency": re.compile(
        "没在等|不需要等|没卡|没有阻塞|不用等|不再等|不用再等|无需等|不受阻|不依赖|已[经]?给齐|已[经]?开通|已经放行|已经拿到|不缺|无需等待|不用等待"
    ),
    "estimate": re.compile(
        "不再估|先不估|不用估|不准备估|不用再估|不估算|不需要估|不必估|无需估"
    ),
    "reuse": re.compile(
        "不能用|无法复用|没用上|没复用|不再复用|没沿用|没拿|不沿用|不复用|不能复用|不套用|放弃复用"
    ),
    "rework": re.compile(
        "没留下任何|没留下.*缺陷|没有问题|没出问题|没有缺陷|没出错|没返工|没有返工|无需整改|不用重[做测跑]|不用重新|不用再[做测验]|不必重|避免返工|省得重|省了重|省下了重|不用重|免去重|无需重|一次通过|一次就过"
    ),
}


@dataclass(frozen=True)
class Frame:
    part: int
    intent: str
    when: str
    subject: str
    target: str
    evidence: tuple
    denied: tuple
    link: str
    # Used in process only. Never serialize the clause, identifiers or quantities.
    text: str

    def public(self, chosen):
        return {
            "part": self.part,
            "kind": self.intent,
            "period": self.when,
            "actor": self.subject,
            "object": self.target,
            "link": self.link,
            "causes": [x for x in self.evidence if x in chosen],
        }


def parse(raw):
    frames = []
    last = ""
    for i, clause in enumerate((c for c in _clauses(raw) if c), 1):
        plain = normalize("NFKC", clause).casefold().strip()
        q = _QUOTE.sub("", plain)
        when = next((key for key, rx in _TIME_PATTERNS if rx.search(q)), "current")
        speaker = re.search(
            f"(?P<team>我们|项目组|售前|同事|工程师|团队|咱们|我方|这边|研发|我司)|{PARTY}",
            q,
        )
        actor = (
            ("team" if speaker["team"] else "external") if speaker else "unspecified"
        )
        obj = next((k for k, r in _OBJECTS if r.search(q)), "other")
        found = {k for k, r in PATTERNS.items() if r.search(q)}
        # “能不能用” asks for an assessment, while “不能用” rejects it.
        polarity = re.sub("能不能|可不可以|是否可以", "可以", q)
        denied = {k for k, r in _LOCAL_NEG.items() if r.search(polarity)}
        if _IN_SCOPE.search(q) and not re.search("另|又|算不算|吗|是否|外", q):
            denied.add("scope")
        if _IGNORED.search(q) and not re.search(
            "无需从头|不用再写|不用再做一套|不必再开发", q
        ):
            for k, r in {
                "scope": "范围|加项|合同外|追加|增项|需求",
                "estimate": "估|多少人|工时",
                "dependency": "外部|依赖|等|卡",
                "rework": "改|返工|复[测验]|修|重做",
                "reuse": "复用|沿用|模板|借|旧",
            }.items():
                if re.search(r, q):
                    denied.add(k)
        link = (
            "condition"
            if re.search("如果|要是|只有|前提|才能|要等|等到", q)
            else "consequence"
            if re.search("所以|因此|只能|结果|导致|害得|才好|于是|拖了|没法", q)
            else "reason"
            if re.search("因为|由于|被.{1,6}卡|卡在", q)
            else "independent"
        )
        if (
            last
            and _BLOCK.search(q)
            and re.search(PARTY + "|" + RESOURCE + "|没给|没拿到|没出|没办", last)
            and re.search(WAIT, last)
        ):
            found.add("dependency")
            link = "consequence"
        if (
            _REPAIR.search(q)
            and _FAILURE.search(last)
            and not re.search("不必|不用|不需", q)
        ):
            found.add("rework")
            link = "consequence"
        if re.search("没拿到|没批|没给|没出|未到|没开", q + last) and re.search(
            "开不了工|卡着|没法|干不了|做不了|开不起来", q
        ):
            found.add("dependency")
            link = "consequence"
        if _FAILURE.search(q) and re.search(
            "上次|上线|测试|版本|一批|我们|颠倒|写错|印反|交给|驳回|修|导入|账|联调|验收|交付",
            q + last,
        ):
            found.add("rework")
        if (
            re.search(r"省|不必|少做|不用从头|不重写", q)
            and re.search(ASSET, last)
            and re.search("现成|套|上次|原有|借|前|拿|搬|旧|已有", last)
        ):
            found.add("reuse")
        if (
            "estimate" in found
            and re.search(
                "已报|实付|最终|实耗|实际用了|已花|实记|实做|已经用了|实际投入", q
            )
            and not re.search("再|还|估|以后|后续|下次|下个", q)
        ):
            denied.add("estimate")
        if "dependency" in found and not re.search(
            RESOURCE
            + "|"
            + _BLOCK.pattern
            + "|等|审批|消息|答复|确认|对接|没拿到|没给|没把|未给|未批|没批|没回|没签|不批|不发|放行|答应|没进|没有交|没交|未交|不交|给不了|不配合|不让|没下|未下|不开放|不开|不给|审批|迟迟",
            q,
        ):
            found.discard("dependency")
        if actor == "team" and re.search(
            "(?:我们|我方|团队|我司).{0,5}(?:没给|没交|未给|没开|未提供|忘了给)", q
        ):
            denied.add("dependency")
        if (
            link == "consequence"
            and frames
            and frames[-1].subject == "team"
            and "dependency" in frames[-1].denied
        ):
            denied.add("dependency")
        found -= denied
        meta = next((k for k, p in _META.items() if p.search(q)), None)
        if not meta and _QUOTE.search(plain):
            meta = purpose(plain, predict(plain))
        kind = _kind(plain)
        if (
            meta
            and not _DELIVERABLE.search(q)
            and not (_MEASURE.search(q) and _MONEY.search(q) and meta == "report")
            and not ("estimate" in found and meta == "report")
        ):
            kind = meta
        elif (
            _OFF.search(q)
            and not _DELIVERABLE.search(q)
            and not re.search("实施|部署|交付|安装|项目组|客户要求", q)
        ):
            kind = "unrelated"
        elif found or (_MEASURE.search(q) and _MONEY.search(q)):
            kind = "business"
        if kind not in ("business", "uncertain"):
            found.clear()
        frames.append(
            Frame(
                i,
                kind,
                when,
                actor,
                obj,
                tuple(k for k in _ORDER if k in found),
                tuple(sorted(denied)),
                link,
                q,
            )
        )
        last = q if kind in ("business", "uncertain") else ""
    return frames
