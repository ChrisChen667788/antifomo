"""Local clause routing with abstention. Keep sentences, values and scores transient."""

import math
import re

from enterprise_balance import analyze
from enterprise_finder_language import (
    COMPILED,
    NEG,
    OTHER,
    SEEDS,
    fold,
    rewrite,
    sparse,
)
from enterprise_itemized import resolve
from enterprise_library import clean
from enterprise_quantities import refine
from enterprise_variance import CAUSES, TERMS
from enterprise_vocabulary import matches
from forecast_io import ensure

# A comma separating thousands is not a clause boundary.
BREAK = re.compile(
    r"[，。；;？！!?、]|(?<!\d),|,(?!\d)|而是|但是|不过|只想|只查|只看|改查|顺便问|另外|同时|还要查|"
    r"\b(?:but|instead|rather|also|plus|and then)\b"
)
NEGATE = re.compile(
    NEG.pattern
    + r"|也没送|未发生|无需再|不[打准]算|不关心|别再|不用管|先放下|不用再|不想再|不考虑|暂不|不再|不[查算做用问收管提含需]|没什么要|跟.{0,5}没关系|不必再|免得|避免|毋须|\b(?:ignore|disregard|not about|without|skip|excluding|no need)\b"
)
SUFFIX = re.compile(
    r"^.{0,7}(?:先不[看查提算]|暂不[计看]|不考虑|不要[看查]|不算|排除掉|无关|不讨论|放一边|别管|忽略掉|已解决了)"
)
IRRELEVANT = re.compile(
    r"盖章的原件|签字人|存档|归档|寄给谁|去哪儿|谁[来是]?(?:负责|主持|保管|建群|参会|通知|签字|审批)|通知[谁人]|发给谁|抄送|建群|群名|群里|通讯录|餐补|工资|请假|福利|打卡|报销|调休|开票|报表格式|排版|封面|文件名|原件|改名|年假|参会|日程|订房|发票|会议室|周几开|电脑密码|会议邀请|收件人|\b(?:invoice|calendar|where is|password|meeting room|vacation|leave request|filename|who signs)\b"
)
OTHER_TOPIC = re.compile(
    r"工时表.{0,6}(?:填报|在哪|提交|导出|打不开)|(?:重置|忘记|修改).{0,5}(?:密码|账号)|预算.{0,6}(?:审批人|流程|谁批|批复文号)|(?:模板|脚本).{0,6}(?:在哪|路径|下载|文件夹)|谁来签|采购预算|回款时间|付款流程|会议材料"
)
ACTORS = r"(?:客户|甲方|对方|供应商|原厂|外包|第三方|上游|伙伴|厂商|采购方|渠道|用户|银行|客户侧|业务方|业主|运维|安全部|客户那边|物业)"
RESOURCES = r"(?:数据|权限|接口|网络|账号|帐号|文档|机房|口令|环境|设备|白名单|授权|样本|审批|凭证|进场|许可|签字|盖章|反馈|密钥|证书|联调|场地|服务器|资料|开通|样例|专线|配合|数据包|测试库|名单)"
TIME_UNITS = r"(?:个?人[天日月时]?|位?工程师|个?工时|天|个?小时|周|月|工作日|人手|人力|个?实施|名?顾问|资源|工期)"
REQUEST = re.compile(
    rf"(?:几|多少|多长|多久|多大|几个)(?:个|位|名|个工作)?{TIME_UNITS}|(?:得|要|做|干|忙|花|搞|算|占|排|留|估|耗|需要|做完).{{0,7}}多久|(?:估(?:算|计|时|一|个|下|工|人|量)|预估|预留|测算|粗算|排多少|几个人|需要几|派几|安排几|投入多少|工时预算|工作量|人手够|工期多|工期估|工期能|少报|漏报|漏算|少算|估错|低估)|\b(?:how (?:much|many|long)|estimate|estimating|staffing|sizing|person days|effort required|resourcing)\b"
)
CAPACITY = re.compile(
    r"(?:[一二两三四五六七八九十\d]+(?:个|位|名)?(?:实施|人|顾问|工程师|同事|开发|技术)).{0,11}(?:天|周|小时|个月|工作日).{0,8}(?:够|行|能|来得及|做得完|搞得定)|"
    r"(?:天|周|小时|个月).{0,10}(?:要|得|派|安排|够).{0,6}(?:人|工程师|顾问)"
)
ACTIONS = {
    "scope": r"(?:合同|签约|清单|协议|rfp|标书|约定|报价|原范围|标书|原单|原定|条款).{0,12}(?:没(?:有|这|含|列|包|写|约|提|谈|说|包括)|未(?:列|包|约|写|覆盖)|找不到|没找到|外面|以外|不含|不包括|没算|不在|之外|只(?:有|含|签|写|谈|做|约))|(?:没|未|不在).{0,7}(?:合同|原单|清单|协议|报价单|范围|标书|约定)|"
    r"(?:钱|费用|预算|价格|总价|合同价|报价).{0,4}(?:不另|不加|不变|照旧|不增|不补|不涨|没变)|(?:不另|不额外|不再|没另|没多|不多|不想|不给).{0,4}(?:付|给钱|收费|费用|收钱|加钱|掏钱|算钱)|白嫖|白搭|顺带.{0,3}(?:送|开|多|加|帮|做)|顺手.{0,3}(?:加|送|改|开|多|做|接|帮)|顺便.{0,4}(?:做|上|加|改|给|送|带)|赠送|附送|送给|搭个|搭上|送个|算在里面|包在里面|包含在里面|"
    r"(?:又|要|还|临时|另外|想|多|再|后来|突然|新|顺手)(?:想|要|给|让|求|帮|我们|也|来|得|个|几|两|公司|临时|再|做|多){0,5}(?:再做.{0,2}(?:表|页面|功能|接口|模块)|追加|增加|新增|加个|加一|开一|补做|多做|补上|多接|多开|再接|多上|多部署|多装|新加|定制|改口|扩到)|(?:本来.{0,4}答应.{0,10}后来|又提了|改口|临时要求|签完.{0,7}才提|临时又提|范围不含|不在原定|原定只|签的.{0,4}只有|没在清单|超出.{0,5}约定|补充协议|多出来的|又要往|算增补|算变更|边界怎么|没谈过|另报价|另计费)|"
    r"\b(?:additional|extra|more|another|new) (?:sites?|features?|work|requests?|reports?|branch(?:es)?|stores?|screens?|integration|module|location|dashboard)|\b(?:not included|no extra (?:charge|cost|fee)|not in (?:scope|the contract)|unchanged price|at no cost|outside (?:our |the )?(?:contract|scope)|beyond scope|unplanned request)\b",
    "rework": r"(?:修|改)(?:一下|完|不完|一遍|几遍|好|几版|错|了.{0,4}次|问题|一轮|回来)|(?:重新|再|二次|再次|又)(?:走.{0,3}验收|验[收证]|测[试遍]|提测|复核|上线|验一|跑一|交一|过一|核验|改一|校验|检查|送审)|"
    r"(?:问题|毛病|故障|错误|异常|缺陷).{0,7}(?:又|一直|还在|复发|没好|未解决|重现|重开|再次|重提|回来了)|(?:改了.{0,5}还|换过.{0,6}还|复发|复现|退改|回归验|通不过|重开|重提|重交|不达标|不合格|被驳回|被退|推倒|返修|整改|重修|乱码|闪退|算了两遍|出错|报错|配错|装错|做坏|漏配|少配|补丁|坏掉|修bug|重新验证|验收失败|联调失败|修补|没验过|回滚|改回去)|"
    r"\b(?:fix(?:ed|ing)?|retest(?:ed)?|failed (?:qa|uat)|reopen(?:ed)?|regression|rejected|again after|patch|broken|re-run|rerun|incorrect|repair)\b",
    "dependency": rf"(?:就差|约不到|依赖|得等|要等|还等|等着|等到|在等|没等到|卡在|受制|等).{{0,9}}(?:{ACTORS}|{RESOURCES}|那边|他们|合作方)|(?:{ACTORS}|{RESOURCES}).{{0,10}}(?:没批|没好|还未|尚未|没准备|未到|不批|没到|卡着|没齐|不全|迟迟|没回|没开|缺了|没发|不放行|要等|不让|耽搁|拖着|一直拖|延迟|未交|不给|催不到|没交|未批|未就绪|没就绪|下周才|还差|没配|没通|没下|没提供|不配合|没空|未提供|一直没|没给)|"
    rf"(?:需要|得让|需|要|找|请|让).{{0,3}}{ACTORS}.{{0,6}}(?:先|配合|准备|提供|批准|开通|放行|交出|给|开放|确认)|(?:才拿到|才批下来|拖住|干等|等回复|没法进场|进不去|批不下来|迟迟|没法开工|不能进场|一直约不上|等他们|没法联调|前置条件|未就绪|进不去场|停工等|卡住了)|"
    r"\b(?:awaiting|waiting on|still waiting|blocked by|blocker|held up|pending (?:access|approval|client)|missing credentials|not ready|hasn.t (?:provided|opened|sent)|upstream delay)\b",
    "estimate": REQUEST.pattern
    + "|"
    + CAPACITY.pattern
    + r"|工期怎么|得配几|投入怎么|估个数|预算多少人|怎么报人|时间够吗|能做完吗|排几天|[几多]个人干|估下|估一估|工时怎么|人力怎么|人日怎么|几个点能|需要多长时间|多少工作日",
    "reuse": r"(?<!一)共用|能拿来|拿过来|直接拿|拿来用|拿来做|拿去铺|拿去用|直接搬|搬过来|套过去|移植|照着[用抄]|照用|拿来改|拿去改|拷一份|少录|不用再做|用过的|不用重[写做]|不必重|少做|免得.{0,6}重新|节约|省.{0,6}(?:时间|功夫|天|小时|人力|工作量)|"
    r"(?:原来的|老的|原有的|以前|已有的|上次|这套|同一套|前一个|上一个|上家|上回|上一家|原先|现成的|之前|之前的|旧的|前期).{0,10}(?:录的|组件|脚本|配置|工具|包|文档|话术|代码|流程|方案|搬|拷|迁|套|底板|底稿|材料|模板|模型|模块|改造|借)|"
    r"\b(?:repurpose|reuse|adapt (?:our|a|the)|recycle|existing (?:asset|solution|code|script|kit)|copy from|off the shelf|use (?:our|an) existing|roll out the same)\b",
}
RULES = {k: re.compile(v) for k, v in ACTIONS.items()}
BAD_ESTIMATE = re.compile(
    r"(?:程序|软件|系统|算法|代码|账单).{0,9}(?:漏算|算错|少算|多算)|(?:工时|人天|时间).{0,6}(?:省了|省下|节省)"
)
DIRECT_EFFORT = re.compile(
    r"(?:几|多少|多长).{0,6}(?:人|小时|班|工程师|工作日|工时|周|顾问|天)|(?:估|测算|核算|评估|排|算下).{0,7}(?:工时|工作量|人天|人手|人力|投入|人日|工期)|还要多久|得干多久|要干多久|\bhow (?:much|many|long)\b"
)
MONEY_ONLY = re.compile(
    r"(?:报销|采购|销售|合同|报价|出货|客户|回款|实际).{0,5}(?:多少|几)[元万家个户]|多少钱|金额|差额|预算|\b(?:amount|budget|price|cost)\b"
)
LIGHT = re.compile(
    r"(?:系统|现场|操作|工作|投入|项目|交付|验收|售前|客户|方案|上线|安装|测试|预计|需要|开通|实施|预算|配置|复杂度|工作日|做好|完工|干活|加班|花费|时间|成本|清单|费用|原来|之前|以前|过去|上次|又要|甲方|接口|门店|工厂|合同|报价|单子|折腾|模块|功能|权限|环境|客户|工单|部署|数据|人天|对接|\b(?:customer|client|job|implementation|access|setup|install|delivery|site|hours|test|project|scope|team|contract|launch|effort|work|engineer|request|spend|cost|budget|vendor|provision|template|code|labor|rollout)\b)"
)
LOCAL_SKIP = re.compile(
    r"先不(?:问|谈|看|查|管)|不用(?:问|看|估|算|做|处理|谈|管|再|修)|没(?:出现|有发生|有沿用|有用|什么要等)|不(?:需要|是|涉及|考虑|谈|用|关心|讨论|打算|想|查|看|再|要)|排除|忽略|无须|无需|别(?:算|查|管|看|提)|\b(?:ignore|skip|excluding|exclude|not about|don't|no need|no more|without)\b"
)
POSITIVE = (
    ("算不算", "是否属于"),
    ("要不要", "是否要"),
    ("需不需要", "是否需"),
    ("免于重写", "不用重写"),
    ("没有的", "未包括的"),
    ("没有给", "未给"),
    ("不收钱", "没收钱"),
    ("不用从头", "免于从头"),
    ("不用重写", "免于重写"),
    ("不另外收", "不另收"),
    ("不用重新做", "免于重做"),
    ("不用再做", "免于再做"),
    ("没什么要等", "不需等待"),
    ("不用额外付", "不另付"),
    ("没有开通", "没开通"),
    ("没有按时", "未按时"),
    ("没有提交", "未提交"),
    ("没有收到", "没收到"),
    ("没有提供", "未提供"),
    ("不要钱", "免费"),
    ("没通过", "验收没过"),
    ("not included", "outside scope"),
    ("not in the contract", "outside scope"),
    ("not ready", "pending access"),
    ("no extra fee", "free work"),
)


def clauses(raw):
    text = fold(clean(raw, 160))
    q = rewrite(text)
    for old, new in POSITIVE:
        q = q.replace(old, new)
    return [c.strip() for c in BREAK.split(q) if c.strip()]


# Differentiate the work being requested from nouns inside reports, product
# features and policy text. Apply to individual clauses before aggregating.
REFERENCES = {
    "scope": re.compile(
        r"满赠|赠品(?:栏|字段|类型|列|报表)|没提(?:加项|新需求)|多出来的(?:时间|工时|人天|那天)|赠品管理|赠品库存|会员码|优惠券|免费试用|免费版|免费[券码]|(?:没有|没|未)(?:多做|赠送|送|增加|加做)|促销|抽奖"
    ),
    "rework": re.compile(
        r"车间|零件|生产批号|质检报表|(?:缺陷|返工|返修|报错|重测|复验|返厂)(?:率|占比|趋势|日期|字段|统计|看板|指标|数.{0,7}(?:是|为|等于)?[0零])|一次.{0,3}通过|(?:没|未|不)(?:要求|需要|涉及).{0,6}(?:修|复验|返工|整改)|输错.{0,4}密码|系统没问题"
    ),
    "estimate": re.compile(
        r"填报|补报|报工(?!作量)|工时系统|实际工时|工时(?:表|单|统计)|工作量(?:统计|汇总|表)|花名册|实际(?:投入|来了|派了|到场).{0,3}几[人位个]|人力资源系统|员工工号|加班费"
    ),
    "dependency": re.compile(
        r"没提(?:加项|新需求)|依赖(?:包|库|项|版本|管理|清单)|软件包|依赖树|等待(?:时间|时长|审批|状态|队列)|平均等待|排队时间|状态栏|审批记录|页面显示|(?:系统|菜单)里.{0,5}状态"
    ),
    "reuse": re.compile(
        r"不用了|放弃(?:使用|沿用)|复用率|连接复用|多路复用|模板.{0,4}(?:打回|重做)|结转|这套.{0,7}从配置到|不允许|(?:没有|没|禁止|不得|不准|不可|不许).{0,6}(?:复用|用.*模板|沿用|共用|复制|套用)|被.{0,8}复用|租户隔离|保密条款|登录地址|数据泄露|知识库.{0,16}(?:最新|重名|版本)|(?:是否|有无|有没有)节省$"
    ),
}
RELATIONAL = {
    "scope": re.compile(
        r"(?:又|再|还要)(?:塞|添|多做)|临时.{0,4}(?:加|插入)|别加钱|不加价|能附赠|无偿附送|变更单|合同.{0,4}没(?:买|含|列)|(?:免费|白|额外|答应|承诺)?送(?:给)?(?:客户|甲方|对方).{0,9}(?:培训|上门|服务|部署|安装|接口)|(?:甲方|客户|对方).{0,5}又(?:让|要|要求加)|答应额外送"
    ),
    "dependency": re.compile(
        r"没给.{0,10}(?:账号|环境|文件|权限)|(?:客户|甲方|对方|供应商|厂商|外包|运营商|总公司|集团|总部).{0,12}(?:不开(?!了|文件|附件)|未开|先给|先把|先送|没批|没定|恢复后)|得先拿到.{0,12}(?:放行|批准|授权|资料)|还没定.{0,6}(?:厂商|供应商|服务商)|等.{1,6}(?:方|厂|公司|部门|行).{0,6}(?:安排|发|给|开|授权|提交|恢复)|(?:那边|供应商|第三方).{0,14}(?:在审核|恢复了才|处理完才|迟迟不)|(?:客户|甲方).{0,8}先.{1,6}才能|催.{0,8}没收齐"
    ),
    "reuse": re.compile(
        r"克隆(?:到|过去|过来)|(?:上次|上个项目|上一期|原来|以前|原有|之前).{0,10}(?:模拟服务|mock|测试桩|脚手架|用例|校验控件)|省得.{0,6}再[写搭做]"
    ),
    "estimate": re.compile(
        r"多少(?:开发|实施|测试|支持|交付|维护)工时|半天.{0,6}(?:做得完|干得完|够吗)|几(?:个)?工日|怎么估(?:人|工)|(?:[一二三四五六七八九十两俩半\d]+).{0,4}(?:人|位).{0,8}(?:天|周|月|小时|礼拜).{0,3}够不够"
    ),
    "rework": re.compile(
        r"错位|漏洞|串了|漏单|导错|写错|重新(?:导|清|修)|修的.{0,8}(?:退款|问题|订单|工单)|刚修过|有毛病|回写错|跑回归|修好.{0,8}问题"
    ),
}
ESTIMATE_ASK = re.compile(
    r"算|估|够不够|要几|该配|要安排|需要多少|怎么排|要多少|该留|得派|能做完"
)
INFORMATIONAL = re.compile(
    r"审批记录|用量查询|登录地址|申请入口|填报|报销单|批量导出|按.{1,5}排序|平均等待|看板|工号|员工编号|花名册|报表|统计表|数据隔离|保密条款|系统设置|产品菜单|字段|从头[搭做]|录入|签字页|改个颜色|在哪[儿里]?查|登记在哪|几版存档|在哪[儿里]?看|归档|最新发布|缺陷率|返工率"
)


HISTORICAL = re.compile(
    r"(?:实际|上月|上周|本周|已经|已于).{0,5}(?:填|登记|记了|投了|发生|花了多少|用了多少)|工时记录|工时报表|工时明细|(?:也算进去|把.{0,8}算进去)|工号|排班记录|人力资源系统|统计完|保留多久|退订|续费|客户数|流失率|多少家客户|哪天到期"
)
FUTURE = re.compile(
    r"报的|原来报|当初排|按.{1,14}报|估算|估人|预估|低估|少算|高估|要几|还得|要派|需(?:要)?多少|几人能|派几|还需要|要多少|怎么估|排几个|下一期|再投|够不够|能干完|人够吗|算人天|估计|还缺|还差|多安排|预留几|几天能|投入计划|再配|how many|how long|工期怎么"
)
UNSETTLED = re.compile(
    r"(?:还|尚|暂)?没(?:有)?(?:给|出|拿到|收到|核对|确认|统计|汇总|交齐|到齐|算完).{0,7}(?:明细|发票|齐|账单|金额|完|对账单)|未出账|未结清|未核实|还在(?:核算|确认|报销|对账)|(?:能|可以)(?:先|直接)?(?:说|写|填|报).{0,10}(?:100%|百分之百|持平)"
)


def _context(part, found, rejected):
    for key, rx in RELATIONAL.items():
        if rx.search(part) and not NEGATE.search(part):
            found.setdefault(key, "relation")
    if HISTORICAL.search(part) and not FUTURE.search(part):
        found.pop("estimate", None)
        rejected.add("estimate")
    for key, rx in REFERENCES.items():
        if rx.search(part) and not (key == "estimate" and ESTIMATE_ASK.search(part)):
            found.pop(key, None)
            rejected.add(key)


def _candidates(clause):
    found = {}
    rejected = set()
    neg = NEGATE.search(clause)
    for key in CAUSES:
        for rx, origin in (
            (TERMS[key], "phrase"),
            (COMPILED[key], "pattern"),
            (RULES.get(key), "relation"),
        ):
            if not rx:
                continue
            m = rx.search(clause)
            if m is None:
                continue
            if (neg and neg.start() <= m.start()) or SUFFIX.search(clause[m.end() :]):
                rejected.add(key)
                continue
            if (
                key == "reuse"
                and m[0]
                in (
                    "模板",
                    "template",
                    "脚本",
                    "自动化",
                    "节省",
                    "复制",
                    "省了",
                    "直接用",
                )
                and (
                    OTHER.search(clause)
                    or IRRELEVANT.search(clause)
                    or "节省或" in clause
                )
            ):
                continue
            if key == "estimate" and (
                BAD_ESTIMATE.search(clause)
                or (
                    MONEY_ONLY.search(clause)
                    and not DIRECT_EFFORT.search(clause)
                    and m[0]
                    in (
                        "预计",
                        "估计",
                        "how much",
                        "how many",
                        "how long",
                        "estimated",
                        "estimate",
                        "估计",
                        "预算偏",
                    )
                )
            ):
                continue
            if key == "dependency" and (
                m[0]
                in (
                    "合作方",
                    "供应商",
                    "第三方",
                    "厂商",
                    "外协",
                    "联调",
                    "上游",
                    "vendor",
                    "supplier",
                    "third party",
                    "integration",
                )
                and not re.search(
                    r"等|迟|晚|卡|延期|没|不[给能足]|缺|阻|blocked|waiting|pending|delay",
                    clause,
                )
                or "合同里没有" in m[0]
            ):
                continue
            if key == "scope" and (
                m[0] in ("额外", "extra work", "免费")
                and re.search("免费版|免费试用|免费账号|免费停车", clause)
            ):
                continue
            found.setdefault(key, origin)
    if (
        BAD_ESTIMATE.search(clause)
        and "estimate" not in found
        and ("程序" in clause or "算法" in clause)
    ):
        found["rework"] = "relation"
    return found, rejected


def rank(q, model):
    """One model call at most. Gate the final label and margin, not the raw vector score."""
    scores = sparse(q)
    top, second = sorted(scores, key=scores.get, reverse=True)[:2]
    confident = (
        top != "other" and scores[top] >= 0.39 and scores[top] - scores[second] >= 0.09
    )
    fallback = top if confident else None
    if model is None:
        return fallback, "off"
    try:
        v = model(q)
        ensure(
            isinstance(v, dict)
            and set(v) == set(SEEDS)
            and all(
                type(x) in (int, float) and math.isfinite(x) and -1.0001 <= x <= 1.0001
                for x in v.values()
            )
        )
    except (
        RuntimeError,
        ValueError,
        TypeError,
        AttributeError,
        TimeoutError,
        OSError,
        OverflowError,
    ):
        return fallback, "unavailable"
    primary = max(v, key=v.get)
    if confident and primary != top and v[primary] >= 0.19:
        return None, "disagreement"
    combined = {k: 0.80 * v[k] + 0.20 * scores[k] for k in v}
    one, two = sorted(combined, key=combined.get, reverse=True)[:2]
    if (
        one in ("stable", "other")
        or one != primary
        or v[one] < 0.205
        or combined[one] < 0.18
        or combined[one] - combined[two] < 0.055
        or v[one] - v["other"] < 0.105
    ):
        return fallback, "abstained"
    return one, "used"


def route(raw, entries=(), model=None, *, role="交付", corrections=()):
    parts = clauses(raw)
    comparison = resolve(raw, refine(raw, analyze(raw)))
    if comparison["status"] == "equal" and UNSETTLED.search(fold(raw)):
        comparison = {
            "status": "ambiguous",
            "basis": "实耗尚待确认，不能仅凭上限或目标判断持平",
        }
    chosen, excluded, steps = {}, set(), []
    relevant = []
    for i, part in enumerate(parts, 1):
        local, no = _candidates(part)
        if OTHER_TOPIC.search(part) or (
            IRRELEVANT.search(part)
            and not re.search("返工|复验|缺陷|合同外|新增需求", part)
        ):
            local = {}
        _context(part, local, no)
        for word in entries:
            if matches(word["term"], part) and word["cause"] in CAUSES:
                local[word["cause"]] = "project"
        if corrections:
            from enterprise_calibration import apply

            edits = apply(corrections, part, role)
            for k in edits["remove"]:
                local.pop(k, None)
                no.add(k)
            for k in edits["add"]:
                if k not in no:
                    local[k] = "reviewed"
        if no:
            excluded.update(no)
        if (
            not no
            and not LOCAL_SKIP.search(part)
            and not OTHER_TOPIC.search(part)
            and not IRRELEVANT.search(part)
        ):
            relevant.append(part)
        for k, how in local.items():
            if k in no:
                continue
            if k not in chosen or how in ("project", "reviewed"):
                chosen[k] = how
        steps.append(
            {"part": i, "accepted": sorted(local.keys() - no), "excluded": sorted(no)}
        )
    excluded -= chosen.keys()
    text = "，".join(relevant)
    effort = bool(
        RELATIONAL["estimate"].search(text)
        or DIRECT_EFFORT.search(text)
        or CAPACITY.search(text)
        or re.search(
            r"估时偏差|工时偏差|测算偏差|预估|effort estimate|低估|估错|漏算|人手|少估|工作量|怎么估|估工期|怎么算工|再派|人力评估|预留|工期偏差|几个人|多少工时|原来.{0,6}(?:只算|少算|报了)|\b(?:underestimate|estimate the effort|staffing)\b",
            text,
        )
    )
    if (
        re.search("计划|合同|清单|约好|签约|约定|当初|原本|本来", text)
        and re.search(
            "清单.{0,5}没找到|没找到.{1,8}(?:提的|客户|新加)|后来.{0,5}连.{0,10}也|原本.{0,10}改口",
            text,
        )
        and "scope" not in excluded
    ):
        chosen.setdefault("scope", "relation")
    if "estimate" in chosen and chosen["estimate"] not in ("reviewed", "project"):
        prospective = bool(
            re.search(
                r"多少(?:开发|实施|测试|支持|交付|维护)工时|(?:预留|再|还要|另|大概|需要|预估|预计|得|安排|计划|派|报|准备|预算|报价|留|要|估).{0,6}(?:几|多少|多长|多久|人天|人力|工时|工作量)|怎么估|预估|人力测算|工期估|工时偏差|工时怎么|underestimate|effort estimate|staffing|how many (?:more|engineer|people|days)",
                text,
            )
        )
        retrospective = bool(
            re.search(
                "省|节约|用了|消耗|花了|干等|等了|晚了|耽误|延误|顺延|停了|延后|几天是等|耗了|这几天|耗时|how much effort went",
                text,
            )
        )
        if (
            retrospective
            and not prospective
            and (chosen.keys() & {"dependency", "rework", "reuse"})
        ):
            chosen.pop("estimate")
    result = comparison["status"]
    if (
        result == "equal"
        and "stable" not in excluded
        and not (
            not relevant
            or LOCAL_SKIP.search(fold(raw))
            and not re.search(
                "预算|成本|实耗|结算|实际|投入|花费|budget", "".join(relevant)
            )
        )
    ):
        chosen["stable"] = "balance"
    elif result in ("different", "ambiguous") or re.search(
        r"没有超支|没超|未超|within budget|预算内|不超|费用没超", text
    ):
        chosen.pop("stable", None)
    if (
        "stable" in chosen
        and result != "equal"
        and chosen["stable"] not in ("reviewed", "project")
    ):
        chosen.pop("stable")
    if "stable" in chosen and not (
        result == "equal"
        or re.search(
            "成本|预算|支出|实耗|花|工时|投入|开销|费用|持平|打平|budget|variance", text
        )
    ):
        chosen.pop("stable")
    if (
        "estimate" in chosen
        and chosen["estimate"] not in ("project", "reviewed")
        and not effort
        and (result != "absent" or chosen.keys() & {"reuse", "rework", "stable"})
    ):
        chosen.pop("estimate")
    if result == "equal" and not (
        effort
        and re.search(
            r"多少|几个|多久|how |要估|还需|几天|几人|几位|几周|怎么估人|够不够", text
        )
    ):
        chosen.pop("estimate", None)
    if (
        "dependency" in chosen
        and "scope" in chosen
        and not re.search(
            "等|迟迟|资料|不齐|没给|未给|未交|没开|不让|批不|审批没|环境|到货|没到|没通|delay|pending|blocked|waiting",
            text,
        )
        and "合同" in text
        and chosen["dependency"] == "pattern"
    ):
        chosen.pop("dependency")
    if (
        chosen.get("estimate") not in (None, "project", "reviewed")
        and not re.search(r"怎么估|预测|估错|低估|派几|要几|多少人天|怎么安排", text)
        and re.search(r"工时系统|工时登记|工时填报|花名册", fold(raw))
    ):
        chosen.pop("estimate")
    if (
        "estimate" in chosen
        and chosen["estimate"] != "project"
        and chosen["estimate"] != "reviewed"
        and result == "equal"
        and not ESTIMATE_ASK.search(text)
        and not re.search(
            "低估|高估|预算偏|how many|人手|估算|几人|几个|多少|工作量", text
        )
    ):
        chosen.pop("estimate")
    if (
        chosen.get("estimate") not in (None, "project", "reviewed")
        and not FUTURE.search(text)
        and (
            re.search(
                r"(?:结转|还剩|实际比|差几|偏差率|花了多少|用了多少|用了几|岗位调动|填了工时|多少家客户|实际多|几个点|工时差异|差多少)",
                text,
            )
            or re.search(r"免费试用|产品试用期|续费率|客户流失|不续费", fold(raw))
        )
    ):
        chosen.pop("estimate")
        excluded.add("estimate")
    # Evidence for an amount or exact equality never comes from proximity.
    blocked = bool(
        excluded
        or not text
        or not LIGHT.search(text)
        or len(text) < 4
        or result != "absent"
        or NEG.search(text)
        or OTHER.search(text)
        or IRRELEVANT.search(fold(raw))
        or INFORMATIONAL.search(fold(raw))
        or OTHER_TOPIC.search(fold(raw))
    )
    outcome = "off" if model is None else "not_needed"
    if "stable" in excluded and not chosen.get("stable"):
        comparison = {"status": "absent", "basis": "已排除持平判断"}
    if not chosen and not blocked:
        k, outcome = rank(text, model)
        if k and k != "stable":
            chosen[k] = "semantic" if outcome == "used" else "similar"
    for step in steps:
        step["accepted"] = [x for x in step["accepted"] if x in chosen]
    return {
        "routes": chosen,
        "excluded": sorted(excluded),
        "model": outcome,
        "fallback_blocked": blocked,
        "segments": steps,
        "comparison": comparison,
    }
