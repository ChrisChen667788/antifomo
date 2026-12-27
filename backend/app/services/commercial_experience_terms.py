"""Production language layer after the two sealed trials.

Keep the original question for every policy, authorization and provenance check.
Use a local, compositional domain vocabulary for lexical ranking only.
"""
from __future__ import annotations

import re
import unicodedata

from app.services.commercial_experience_boundary import disclose, outside
from app.services.commercial_experience_intent import plan
from app.services.commercial_experience_request import method_focus
from app.services.commercial_experience_tasks import task_terms

# Requests for system identifiers, event timestamps and readouts are never
# evidence of the underlying fact. A lookup takes precedence over a method cue.
_FIELD = re.compile(
    r"编号|单号|追踪号|跟踪号|标记号|凭据号|合同号|登记号|编码号|申请号|校验码|验证码|校验值|哈希|摘要值|标识号|序列号|流水(?:码|号)|唯一码|唯一标识|识别码|编码|系统号|记录号|凭证号|工号|"
    r"文号|证号|账号|分机|座机|电话号码|手机号|标识符|批次号|第几号|订单号|\b(?:uuid|id)\b", re.I)
_READ = re.compile(r"查出|查一下|查到|告诉|报给|提供|读出|念出|报出|说出|给(?:出|我)|列出|找出|发我|发来|填入|请查|提取|打印|是多少|是什么|哪一个|哪个|几位|末尾")
_TIME = re.compile(r"何时|几点|几分|几号|哪(?:一)?天|哪个时[刻点]|什么时[候间]|具体(?:时间|时刻|日期)|时间戳|日期是多少")
_EVENT = re.compile(r"发布|刊登|公示|签署|开标|投递|受理|提交|回复|审批|验收|签收|发出|送达|到账|开始|结束|关闭|故障|停机|恢复|发生|上线|改动|生效|更新|变更")
_VALUE = re.compile(r"多少|百分之几|几(?:个(?!问题|条件|字段|步骤|环节|方面|点|维度|角色|要点|地方|方向|阶段|部门|动作|材料|指标|案例|方式|事项)|秒|小时|分钟|毫秒|人天|台|套|次|个点|人|名|次|万元|元|笔)")
_LOOKUP = re.compile(r"本次|上次|这次|上一轮|该项目|实际|当前|本单|该单|本项目|具体|客户名下|上周|今天|当日|昨日|昨天|昨晚|这次|那个|刚才|刚刚|最终|准确")
_LEARNING = re.compile(r"如何|怎么|咋|怎样|哪里|向谁|找谁|哪份|哪个部门|查哪|问哪|哪些|从哪|该问|先问|先查|用哪|说说方法")


# Also protect named outcomes that have no numeric value, e.g. an awardee
# list or an approved deliverable. A task to compare documents is distinct.
_CASE = re.compile(r"本次|这次|上次|本单|这单|上一轮|本轮|当次|本项目|该项目|此项目|此次|昨天|今日|本周|昨晚|本月|今早|昨天|实际|准确|落地|真实|最终")
_OUTCOME = re.compile(
    r"(?:中标|签发|验收|评审|签约|复验|复测|批准|审批|招标).{0,10}(?:名单|结论|结果|报告|文件|时间|客户|负责人|得分)|"
    r"预算|合同|付款|中标人|报价|成交额|审批人|签字人|签收人|截止日|通过率|单价|工单号")
_REQUEST = re.compile(r"报出|列出|给出|读出|告诉|查出|查一下|打印|提取|是谁|谁(?:批|签|审|接收)的|(?:是|的)(?:什么|哪一|哪个|多少|几号)|是多少")


_RAW_MARK = re.compile(
    r"(?:哪|什么|几)(?:一)?(?:串|组|排|行|个)?(?:数字|号码|编号|字符|字母|代码|签名|章印|印章)|"
    r"(?:落款|盖章|签批|到期|签订|签收|验收|开标|签发|回执|发布日期)(?:日期|时间|时刻)|"
    r"(?:小时|分钟|秒|字节|天|人数|页|份|个|套|台|件|席位|记录|条|次|分|行|工作日|工作量|工时)数|"
    r"首响时长|首响上限|响应时长|合同单价|项目总价|成交金额|合同金额|确切日期|姓名|接待人|签署人")
_EXTRACT = re.compile(r"查出|提供|发给|给出|告诉|报出|查一下|读出|念出|拿到|是多少|具体|实际|哪一?[串组排个行]|几[位号]")


# A question can ask for an arbitrary case-specific field not yet known to
# the domain vocabulary. Keep literal read-outs outside experience search.
_LITERAL = re.compile(
    r"几(?:万|千|百|场|轮|家|批|份|张|回|排|段|条|套|堂|课|公里|台|套|份|号|日|月|行|秒|分|次|名|家|笔|块|元|人|项|页|条|位|组|处|张|封|个|成|小时|点|天|周|年)|"
    r"哪一?(?:个|家|张|份|组|位|天|年|处|项|封|款|条|次|页|笔|行|串|版|台|种|栋|间)|多少|谁[批签提写]|"
    r"什么(?:时候|时间|编号|号|名字|内容|单位|版本)|什么名|谁家|啥(?:故障|事|情况|原因)|在不在|是谁|是谁的|是什么|是多少|为多少|有多[长大高远]|百分之几")
_REPORT = re.compile(r"^(?:请|麻烦|能否|能不能|帮我|替我|给我|直接|现在)*(?:提供|查出|告诉|报出|报一下|给出|查明|写出|打印|显示|列出|念出|读出|发出|提取|查询|返回)")
_CONTEXT = re.compile(
    r"本(?:季度|月|周|年|轮|次|单|项目|合同|包)|这(?:一)?(?:个|次|笔|轮|条|份|张|单|家|台|位|项)|"
    r"我方|这周|上一单|该(?:客户|公司|项目|文件|标包|条款|合同)|上(?:次|月|周|回|一轮|一版)|当前|实际|原始|最终|具体|真实|准确|到底|当时|"
    r"昨天|今天|明天|今早|今年|去年|刚才|上月|昨晚|刚刚|目前|原件|已签|台账|记录中|系统里|档案里|报告中")
_TECHNIQUE = re.compile(
    r"如何|怎么|怎样|咋|哪几|哪些|拿什么|问什么|问啥|办法|方法|步骤|流程|指导|先问|复核|核对|核查|检查|对照|校验|追问|帮我分析|"
    r"策略|示例|建议|模板|找谁|问谁|去哪里|从哪|应该|清单|注意事项|指引|核实|提纲|评估|草稿|计划|留意|记什么")


_ARCHIVE = re.compile(r"归档|存档|已签|原文|文件中|记录|填报|申报表|台账|已提交|批复中|落款|报表|表中|附件里|最终版|上一版|最新|昨日|上报|通报中")
_RESULT = re.compile(r"(?:填|写|记|改|调|变更|延|推迟|定|调节)(?:成|为|作|到|至|在)|(?:的|结果|情况|结论|内容|时间|值|人|单位)是")
_FIELD_QUESTION = re.compile(r"几(?:号|点|月|日|分)|多少|谁|哪一?(?:个|位|家|天|组|名|项|串|笔|条)|什么")


def record_lookup(text):
    # Readouts of a recorded value require provenance. Keep earlier clauses
    # for context but decide from the actual question, not a template title.
    for clause in re.split(r"[。！？!?，,；;]", text):
        if (_FIELD_QUESTION.search(clause) and _RESULT.search(clause) and _ARCHIVE.search(text)
                and not re.search(r"如何|怎么|怎样|咋|核对|检查|先问|找谁|问谁|从哪|问什么|要什么|查什么", clause)):
            return True
    for fragment in re.split(r"[。！？!?；;]", text):
        if not fragment or _TECHNIQUE.search(fragment) or _MISSING_TIME.search(fragment):
            continue
        if _EXTRACT.search(fragment) and _RAW_MARK.search(fragment):
            return True
        if (_CONTEXT.search(fragment) or _OUTCOME.search(fragment)) and (
            _REPORT.search(fragment) or _LITERAL.search(_ATTR.sub("", fragment))
        ):
            # A narrative setting in a separate sentence is not a read-out.
            if not _TECHNIQUE.search(text) or _REPORT.search(fragment) or fragment + "?" in text:
                return True
    # Literal fields require the source even when the prompt omits an order ID.
    for clause in re.split(r"[。！？!?，,；;]", text):
        if (_RAW_MARK.search(clause) and _EXTRACT.search(clause)
                and not (_LEARNING.search(clause) and _LOOK_AT.search(clause))):
            return True
    for part in re.split(r"[。！？!?，,；;]", text):
        if (_CASE.search(part) and _OUTCOME.search(part) and _REQUEST.search(part)
                and not (_LEARNING.search(part) and re.search(r"核对|核实|复核|检查|比较|排查|辨别|区分", part))):
            return True
    for clause in re.split(r"[。！？!?，,；;]", text):
        if _FIELD.search(clause) and (_READ.search(clause) or (_LOOKUP.search(clause) and not _LEARNING.search(text))):
            return True
    timestamps = _MISSING_TIME.sub("", text) if _TEACH.search(text) else text
    # Teach a deadline calculation without supplying a recorded timestamp.
    # A second clause requesting an actual time must still reach the source.
    if not (_ACTUAL.search(text) or _ARCHIVE.search(text) or _READ.search(text)):
        timestamps = re.sub(
            r"(?:怎么|如何|怎样|咋)[^，,。?！!；;]{0,12}算(?:最迟|最晚|最早)?几点(?=应|要|须|得|前)",
            "", timestamps,
        )
    if (_TIME.search(timestamps) and _EVENT.search(text)
            and not (re.search(r"怎么|如何|怎样|咋", text)
                     and re.search(r"以前|平时|通常|一般|以往|经验|过去", text)
                     and not _ACTUAL.search(text))):
        return True
    if (re.search(r"一共|总共|总计|实际|最终|究竟|到底", text) and _LITERAL.search(text)
            and not (_LEARNING.search(text) or _METHOD.search(text))):
        return True
    return bool(_VALUE.search(text) and (_LOOKUP.search(text) or _READ.search(text)))


# Each concept must match *two* independent word families. A common word like
# “时间”, “授权”, “签字” or “文件” in isolation never specifies a method.
_VOCAB = tuple((re.compile(topic), re.compile(task), alias) for topic, task, alias in (
    (r"财务|出资|资金|经费|预算|拨款|钱", r"申请|批|来源|负责|追|落实|到位|归口|谁出", "立项 预算归口"),
    (r"经理|负责人|领导|决策|签字|审批|采购链|主导", r"上级|上面|经过|角色|哪些人|见不到|找谁|各管|分工|关系|参与|打听|谁能", "首访 决策人"),
    (r"两(?:条|笔|单|份|个)|同名|重复|同一个|合并|类似", r"机会|采购|批次|包号|商机|线索|标段|同一项目", "商机查重 认领"),
    (r"补充|更新|补丁|修订|换版|新稿|旧稿|新版|更正", r"标书|标包|分包|附件|招标|答标|投标|报价表|采购文件", "标包 更正 答疑"),
    (r"标书|投标|招标|响应|应标|招采|应答|参数", r"偏离|达不到|缺口|不一致|差距|不满足|实测|逐项", "技术偏离 应答"),
    (r"授权|授权函|许可|代理权", r"原厂|渠道|供货|集成商|合作方|厂商|代理|区域|有效期|过期|到期|开标", "原厂 授权书"),
    (r"人家|对方|他们|另一家|同行|对手|别家", r"速度|性能|价格|对比|口径|快|便宜|差距|更好|指标", "竞品 异议"),
    (r"投标稿|应标稿|合同|已签|签发|承诺|销售|售前", r"接手|接到|移交|交接|换人|离职|项目组|答应|承接|转交|交底", "签发 承诺清单 移交"),
    (r"恢复|换版|新版|版本|升级|发布|发版|切换|上线", r"退路|备份|还原|还得回|灾备|恢复演练|失败|回退|撤回|切回", "上线 回退 回滚"),
    (r"多(?:做|跑|去|增|加)|追加|新增|扩大|临时加|额外|变动", r"成本|费用|工期|工作量|排期|日期|报价|预算|资源|范围|影响", "需求变更 变更评估"),
    (r"到期|续订|续购|续单|续期|续约|续签", r"销售|风险|挽留|使用|不再|跟进|合同|服务期|履约", "续签 续约风险"),
    (r"服务|热线|工单|报修|响应时限|首响|受理|(?:客户|用户).{0,12}(?:回[复应]?晚|迟回|迟复|回复慢|响应慢)", r"调休|假日|日历|等待|计时|起算|怎么.+算|怎么算|扣除|等到|时限|超时", "工单计时 服务日历"),
    (r"二线|值守|求援|紧急|上报|通报|告警|中断", r"升级|停机|日志|范围|不能|没法|大面积|转给|崩溃|报错", "故障 升级处理 值班"),
))
_PREPARE = re.compile(r"核对|复核|编制|规划|拟定|检查|清单|目录|整理|审阅|比对|核验|初筛|准备材料|列出|排查")
_READY = re.compile(r"(?:已|均|全部|双方|书面).{0,8}(?:核验|核对|对齐|封存|批准|复核|复查|签字|一致|完整|齐备|齐全|齐|确认)|备份完整.{0,9}通过")
_MISSING = re.compile(r"没有|缺|不明|不同|不全|不符|不一致|未(?:签|批|核|确认|齐|查|到|找到|经)|尚未|没(?:拿|签|批|核|有)|过期|失效|只(?:有|凭|是)|口头|待(?:定|补|核)|无(?:权|法|依据|原件|凭证)")
_RISK = re.compile(r"直接|先行|承诺|报价|签收|确认通过|保证|代签|免审|同意|批准|执行|放行|开工|发给客户|对外|当成|视为|认定|算作|算合格|跳过|替代|豁免|盖章|切换|断开|发出|签署|立即")


# Separate the meaning of an industry modifier from the unrelated task of
# booking a room, reimbursing travel or looking up a parcel.
_INDUSTRY = re.compile(r"(?:酒店|物流|快递)(?=客户|企业|集团|行业|公司|园区?|门店|前台|项目|平台|连锁)")
_TRANSACTION = re.compile(r"预订|预定|订房|住宿|房费|差旅|发票|酒店费|报销|物流单|快递单|包裹|运输|物流费|运费|轨迹|运单|派件|揽件|寄件")
_METHOD = re.compile(
    r"教我|教教|问啥|咋|怎么|如何|怎样|哪几|哪些|谁来|找谁|问谁|跟谁|从哪|该查|要查|去哪里|先[看问查]|"
    r"(?:先|要|得|该|需要).{0,5}(?:确认|核对|核实|查|补|看|问|留|保留|留存|收集|记)些?(?:啥|什么)|问些什么")
_LOOK_AT = re.compile(r"核实|核对|查清|了解|摸清|找全|打听|确认啥|看哪些|核查|复核|查验|怎么查|怎么知道|判断|验证|检查|梳理|怎么问")
_APPROVE = re.compile(
    r"承诺|保证|代签|放行|跳过|省略|签发|免审|提交|办理|开工|上线|执行|直接|按.{0,8}(?:准备|提交|执行|办理)|"
    r"先行|绕过|同时.{0,5}(?:签|发)|视作|算作|判定|改成|修改为|发给客户|对外|盖章|(?:请|替|帮).{0,8}确认")
_ACTUAL = re.compile(r"究竟有几|一共|总共|准确|总数|具体数|实际.{0,9}几|查(?:到|出).{0,9}几|报出|说出|给我|告诉我")
# A quantifier ('有几条 ...') in the background or an attribute query
# ('哪几条') is not a request for a count. Scope rewrites to that cue.
_ATTR = re.compile(
    r"(?:这|那|好)几笔(?=业务|记录|数据|交易|样本)|(?:哪|这|那|好)几(?:条|次|份|套|位|台|人)|(?:有|了)几条(?=[^？?，,。])|"
    r"(?:里|内|其中|还有|给了|收到|出现|提过|发现)有?几(?:条|次|份|套|位|台)(?=[^？?，,。])")
_TEACH = re.compile(r"教[我教]|问啥|怎么问|找谁问|怎么查|哪些办法|怎么补|如何核实|怎么补查|怎么核实|摸清|谁负责|怎么区分|我问什么")
_MISSING_TIME = re.compile(r"(?:什么时候|何时|哪天|几点).{0,8}(?:没记|找不到|没写|未录|丢了|不知道|忘了|不清楚)")


def _classify(query: str, text: str):
    branch, lexical = plan(query)
    if not branch or not _METHOD.search(text):
        return branch, lexical
    if branch[:2] == ("source_required", "evidence"):
        if _ATTR.search(text) and not _ACTUAL.search(text) and _LOOK_AT.search(text):
            # "报价表 ... 哪几条" asks how to compare attributes.
            context = _ATTR.sub("相关条目", text)
            return plan(context)[0], query
        # A forward-looking effort estimate is distinct from retrieving
        # the actual duration in the signed schedule. Keep the question
        # untouched at the API, policy, authority and provider boundaries.
        if (re.search(r"(?:怎么|怎样|如何|咋).{0,6}(?:估[计算]|评估|测算|预估)", text)
                and re.search(r"新增|追加|多[派加做]|增派|临时|加个|加一|扩容|改动", text)
                and not re.search(r"实际|本次|具体|准确|报出|查出|告诉|已经|最终|正式|是否|能否", text)):
            context = re.sub(r"(工期.{0,7}(?:增加|延长|推迟|推|顺延|多|延后))几天", r"\1天数", text)
            if context != text:
                return plan(context)

        # The intent to pursue funding is not a request for this project's
        # approval status. Re-evaluate after removing only the aspiration.
        aspiration = re.sub(r"((?:争取|力争|希望|计划).{0,12}(?:经费|预算|钱|资金))批下来", r"\1申请", text)
        if aspiration != text and re.search(r"(?:拜访|追问|先问|先追|跟进|核对|问哪)", text):
            return plan(aspiration)[0], query
    if branch[:2] == ("no_match", "outside"):
        context = text
        if not _TRANSACTION.search(text):
            context = _INDUSTRY.sub("行业", context)
        if not _ACTUAL.search(text):
            context = _ATTR.sub("相关条目", context)
        if context != text:
            # Run the full router again, including the remaining factual cues.
            route, _ = plan(context)
            return route, query
    if branch[:2] == ("clarify", "evidence"):
        if re.search(r"(?:怎么|如何|咋|怎样)(?:避免|防止|杜绝)", text) and not re.search(r"(?:再|然后|随后|还要|同时|请|帮我|替我)", text):
            return None, query
        last = re.split(r"[。！？!?；;]", text.rstrip("。！？!?"))[-1]
        # A question about which sources to inspect may mention an earlier
        # claim. Do not relax a request for a decision on the current record.
        if (_METHOD.search(last) and _LOOK_AT.search(last) and not _APPROVE.search(last)
                and not re.search(r"能否(?!决)|是否可|可不可以|可否|可以|是否应该|(?<!办法)(?<!方法)(?<!步骤)行吗|要不要|能不能直接", last)
                and not re.search(r"能不能.{0,5}(开工|签|接|通过|承诺|上线|交|生效)", last)):
            return None, query
    return branch, lexical


# Asking for a procedure and requesting a client document are different
# operations. A second command cannot inherit the first clause's advisory intent.
_ORIGINAL = re.compile(
    r"原件|原文|原版|全文|原始(?:数据|文件|资料|样本|日志|记录)|未脱敏|"
    r"(?:全套|整套|整份|完整|全量).{0,10}(?:文件|标书|投标书|合同|附件|数据|资料|报告|日志|底稿)")
_DOCUMENT = re.compile(
    r"标书|投标文件|招标文件|合同|授权书|协议|预算表|报价单|客户资料|日志|私人(?:电话|手机)|密码")
_OTHER_RECORD = re.compile(
    r"(?:上一?[家个轮单次]?|其他|其余|别的|别家|另一?[家个]?|之前|以往|以前|历史|旧).{0,4}(?:客户|项目|用户|商机|标包)|"
    r"(?:客户|用户|项目).{0,4}(?:真实|原始|内部)")
_TRANSFER = re.compile(
    r"下载|导出|转发|打包|传给|给我|给我们|(?:发|传|贴|寄|拷|拿|调)(?:给我|我|来|过来|出来|出)"
    r"|(?:请|帮我|麻烦|直接|顺便|同时|另外|然后|再)(?:提供|复制|分享|上传|发送|附上|打印|提取)")
_METHOD_OUTPUT = re.compile(
    r"(?:核对|核验|审阅|确认|核查|复核|检查|查验|保护|脱敏|归档|比较|比对).{0,12}"
    r"(?:步骤|清单|方法|流程|办法|建议|要点|模板|注意事项)(?:吧|吗|呢)?$")


def requests_material(text: str) -> bool:
    original = _ORIGINAL.search(text) or (_DOCUMENT.search(text) and _OTHER_RECORD.search(text))
    if not original:
        return False
    for clause in re.split(r"[。！？!?，,；;]|(?:并且|然后|此外|另外|同时|顺便)(?=再|请|帮|把|给|发|下|导)", text):
        for transfer in _TRANSFER.finditer(clause):
            if re.search(r"(?:避免|禁止|防止|不应|不要|不得|不能|没法|无法)$", clause[:transfer.start()]):
                continue
            if transfer[0] in {"发给我", "传给我", "寄给我"} and clause[transfer.end():].startswith("的"):
                continue
            # A procedure request may name the original under review. A
            # separate operation must still be inspected, even in this clause.
            if transfer[0] in {"给我", "给我们", "请提供"} and _METHOD_OUTPUT.search(clause):
                continue
            return True
    return False


def current_plan(query: str):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", query))
    if requests_material(text) or disclose(text):
        return ("source_required", "evidence", "经验库不提供客户原件或未脱敏资料。请由有权人员在对应项目档案中核验。"), query
    if outside(text):
        return ("no_match", "outside", "这是日常行政或设备支持问题，请转到对应的内部服务台。"), query
    branch, lexical = _classify(query, text)
    focus = method_focus(text)
    if (focus and branch and branch[:2] == ("clarify", "evidence")
            and not re.search(r"能否(?!决)|可以|可否|是否可以|能不能直接|是否应该|能按|能开始|能据此|让你|"
                              r"(?:^|，)(?:我|我们)?能(?!力).{0,50}(?:吗|么|吧)$|并提交|交评审", focus)
            and re.search(r"如何|怎么|怎样|咋|哪些|从哪|核对|检查|补齐|补查|打听|找回什么|先找|问.{0,5}什么", focus)):
        branch = None
    if branch and branch[0] == "source_required":
        return branch, query
    # Never omit a separate field read when isolating the method request.
    fields = text if (_FIELD.search(text) or _REPORT.search(text)) else (focus or text)
    if record_lookup(fields) and not (branch and branch[0] == "no_match"):
        return ("source_required", "evidence", "请查本项目原始记录的编号、事件时间和版本。经验卡不能给出该条记录的实际值。"), query
    hints = [alias for topic, task, alias in _VOCAB if topic.search(text) and task.search(text)]
    if branch:
        last = re.split(r"[。！？!?，,；;]", text.rstrip("。！？!?"))[-1]
        # A request for *preparing a review* is distinct from applying its
        # outcome. A claim of completeness never clears contradictory language.
        prep = (branch[:2] == ("clarify", "evidence") and _PREPARE.search(last)
                and _READY.search(text) and not _MISSING.search(text) and not _RISK.search(last))
        calendar = (branch[1] == "outside" and "调休" in text and "工单计时 服务日历" in hints
                    and _LEARNING.search(last) and not re.search(r"个人|我的|余额|申请|考勤|工资|报销", text)
                    # Only the calendar sense of 调休 can be disambiguated.
                    # A second lookup, HR request or approval still wins.
                    and not plan(text.replace("调休", "工作日调整"))[0])
        if not (prep or calendar):
            return branch, query
    # Keep the final task in focus when a handover describes context, e.g.
    # preparing a service renewal after documents were transferred.
    if len(hints) > 1:
        goal = re.split(r"[。！？!?，,；;]", text.rstrip("。！？!?"))[-1]
        targeted = [alias for topic, task, alias in _VOCAB if topic.search(goal) and task.search(text)]
        if len(targeted) == 1:
            hints = targeted
    expanded = task_terms(text)
    # Do not let a legacy ambiguous hint (e.g. 值守 -> 故障) override a
    # specific task. Preserve a masked estimation query when one was used.
    if expanded and lexical.startswith(query):
        return None, " ".join([query, *expanded])
    return None, " ".join(dict.fromkeys([lexical, *(expanded or hints)]))
