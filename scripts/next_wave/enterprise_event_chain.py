"""Bind work predicates across adjacent clauses. No verbatim data leaves the request."""

import re

from enterprise_frames import ASSET, HOURS, PARTY, RESOURCE, WRONG

# Charge changes are not necessarily requests for additional work. Look for
# deliverables, the requesting party or a boundary on the original agreement.
_EXTENSION = re.compile(
    r"只做|只买|只包|只含|原单之外|合同之外|又想|临时又要|没签过|没谈过|未签过|原.{0,4}只(?:谈|定|订|承诺|约|答应|签)|不在.{0,8}(?:单子|范围|协议|约定|报价|承诺|清单|计划|合同)|"
    r"合同.{0,5}(?:没写|没含|不含|未列)|另外送|临时加|又加了|合同以外|合同外|报价外|没在报价|"
    r"(?:又|新|还|临时|另外).{0,4}(?:提了|想要|要一|想让|想把|加上|加个).{0,16}(?:一套|一份|一个|一项|再加|一起|打包|也做|另做|顺便|也要)"
)
_EXTRA = re.compile(
    "附送|塞进|照旧|也包|临时又|又要|原单之外|新活|另加|顺便|顺手|多要|多做|免费|白送|增项|合同外|价格不动|顺带|又加|加一|加个|新增|再加|附送|超出|追加需求|另做|加上|还要|另外|再做|扩到|报价外|没签过|另签|搭送|赠送|新提|变更"
)
_ESTIMATE = re.compile(
    rf"(?:预留|算算|估一估|估估|预估|粗估|报一下|估个|掂量|安排|评估|估计|盘一下|盘算|算下|估算|估下|估摸|要用|得派).{{0,15}}{HOURS}|"
    rf"{HOURS}.{{0,10}}(?:怎么估|估出来|估个|估一下|估算|够不够|怎么排)|"
    r"多少(?:个)?(?:实施|测试|同事|工程师|人|开发|人天|工时|工作日|小时)|几个人.{0,8}几天|得上几|得几人|得花多久|几个工程师"
)
_PAST = re.compile(
    "实际花了|总预算|已结|已付|已经花|实付|结清|已用|实耗|登记了|用了多少|用了几|花了几"
)
_FAILURE = re.compile(
    WRONG
    + "|错[了位把]|[写用导配接做算填弄印编]反|写漏|不一致|[算画印写记装导配]漏|不正确|不完整|有问题|出了问题|缺了|有缺|交错|少画|被退|退到|重复计|漏算|误拦|误判|异常|错字|漏掉|漏列|搞反|多算|少算|错把|反了|漏发|驳回|丢了|出[了]?错|发现.{0,15}把"
)
_REDO = re.compile(
    r"重[新出编写发装交投跑做建排算测印录刷配打导签写绘修]|补齐|重绘|再交|返修|返工|修订|改好|得改|改一遍|得换|推倒|回炉|退回|复测|复验|整改|补丁|再来一遍|再验|再测|拆了重"
)
_MISSING = re.compile(
    "没给|没批|没发|没开|未开|没通|未提供|未给|未回|还没|没有给|没把|找不到|没拿到|没出|迟迟|没办|没法拿|还在等|没确认|没放行|不肯|不让|等不到|没停|未到|被卡|没交|未放行|不给|未授权|没送"
)
_CONSEQUENCE = re.compile(
    "没法|不了|动不了|无法|卡住|卡着|停工|进不去|进不了|干等|开不了|被卡|接不进|不能开|不能进|走不下去|不下去|连不上|搁着|延误|只好等|停在|停了|中断|进不去"
)
_RESOURCE = re.compile(
    RESOURCE
    + "|专线|测试证书|原文|施工证|入场手续|专用纸|网关|白名单|授权码|电梯|场地|原始读数|网络组"
)
_OWNER = re.compile(
    PARTY + "|设备商|接口商|运营商|供应方|工厂|厂里|机房|学校|校方|网络组|技术部|信息部"
)
_REUSE_SRC = re.compile(
    rf"(?:上次|上回|老|先前|当初|以前|前次|其他项目|原有|现成|之前|去年|旧|过去|上一|前一|上个|别的).{{0,14}}(?:{ASSET}|手册|指南|思路|样板|题库|报表|表|讲义|方案|流程|东西|资料|经验|成果|素材)"
)
_REUSE_OP = re.compile(
    "接着用|复用|沿用|拿来|搬过来|套[到用过]|直接用|省一|省下|省掉|省得|省[事时工钱力]|省了|能用|拿去|改几|改一|改改|接着|直接导|省些|免去|不必重|借用|减少|少开发|不用从头|别从头|少做|少写|照搬"
)
_NEG = re.compile(
    "无需|不必|不要|不查|不考虑|不用再|忽略|没有发生|没被|并未|不用重|不需要|已经解决|不涉及|不聊|并非|并没有|用不着|没发生|不是|没要求|不用等|不缺"
)
_OWN = re.compile(
    "(?:我方|我们|咱们|我司|团队).{0,6}(?:没给|没交|没开|忘了给|没发|还没提交|还没给|尚未提交|没提供|没批)"
)
_OLD_COST = re.compile(
    "原计划|立项|预算|原定|原来排|原来定|计划|排班|排了|预留|核定|原估"
)
_REAL_COST = re.compile(
    "结清|已结|收尾|结项|结账|实际|登记|实耗|实付|用了|用掉|已付|实记|成本|完工|报了"
)
_LABOR = re.compile(
    r"([零一二两三四五六七八九十百千万\d.]+)个?(人天|天|人日|工时|小时|班次|工日|人时|分钟)"
)
_HAZARD = re.compile(
    "未结|未付|未计|未报|有待|还欠|没算|未确认|没报|没付|尚欠|追加|调[高低减增]|调了|估计|还要算|还没结|大约|可能|另计|少了|多了|还差|不同项目|超支|不到|差不多|应该|大概|是否|[?？]|至少|最多|预计|退[款费]|扣|另外支付|分别|不含|不一样|没用完|不一致|[+-]"
)


_INCOMPLETE = re.compile(
    "没附|未附|表找不到|没给[^，。；,;]{0,8}(?:费用|投入|支出|工时|数(?!据字典))|没注明|漏报|只写|手上只有|待确认|待定|未定|没定(?!名单|门店|会议|时间|场地|日期|窗口|客户|方案)|不详|待摊|没到[账帐]|正在.{0,4}(?:核对|走审批)|另外付|还要付|找不到|未纳入|没计入|不确定|还是没|(?:全年|整年).{0,18}(?:季度|半年)|只算了|另有.{0,10}(?:费|支出|款|工时)|未结|未到账|仍欠|另一个项目|不同项目|[甲乙AB]项目.{0,30}[甲乙AB]项目|未给|未报销|尚待|另外.{0,10}付|待批|待退|没到账|未退款|尚未结|缺少|未提交|未支付|没入账|没计|没结|仍有|争议|还未结|尚未付|可能重复|含不含|包括吗|待复核|[0-9]折|扣除|退款|退了|无法确认"
)


def close_effort(text):
    """Normalize only explicit same-period labor comparisons, including unit ellipsis."""
    if _INCOMPLETE.search(text):
        return False
    for sentence in re.split("[。；;!?？]", text):
        if not (
            _OLD_COST.search(sentence) and _REAL_COST.search(sentence)
        ) or _HAZARD.search(sentence):
            continue
        hits = list(_LABOR.finditer(sentence))
        if len(hits) != 1 or re.search(
            "元|块钱|万元|[甲乙AB]项目|上期.{0,12}下期|一期.{0,10}二期", sentence
        ):
            continue
        match = hits[0]
        tail = sentence[match.end() :]
        explicit = re.search(
            r"(?:实际|登记|实做|实耗|结算|汇总|实记|完工|最终)(?:也|是|了|好|为|用|算|记|总共|正好|刚好|刚巧|花|去|正|合计|最终|一共|消耗|投入|花费|\s){0,7}([零一二两三四五六七八九十百千万\d.]+)(?=$|[，,])",
            tail,
        )
        same_words = re.search(
            "跟原计划一模一样|和原来排的一样|跟计划一样|与计划相同|与预算完全一致|和原定一样|与原计划一致",
            sentence,
        )
        if not (same_words or (explicit and explicit[1] == match[1])):
            continue
        # Additional billable quantities or unsettled clauses prevent this
        # shortcut. Do not project equality between unrelated projects.
        others = text.replace(sentence, "", 1)
        if not re.search(
            "未结|另付|还欠|尚未|没算|预算|待付|未计入|未报|没报|未入账|欠款|已付|尚欠|实际|未付|漏[算报]|尾款|另计|补录|[零一二两三四五六七八九十百千万\\d](?:人天|人日|小时|工时|元|万|分钟)",
            others,
        ):
            return True
    return False


def relations(frames):
    """Return action -> evidence clause positions for completed predicate bindings."""
    found = {}
    previous = ""
    for f in frames:
        q = f.text
        if _NEG.search(q):
            previous = ""
            continue
        pair = previous + "，" + q

        def bind(action, frame=f):
            if action not in frame.denied:
                found.setdefault(action, set()).add(frame.part)

        if (
            (_EXTENSION.search(q) or _EXTRA.search(q))
            and _EXTENSION.search(pair)
            and _EXTRA.search(pair)
            and not re.search(
                "原本就包含|合同内|没新增|没有新增|不再加|未新增|取消|变化不大", pair
            )
        ):
            bind("scope")
        if (
            (
                _FAILURE.search(pair)
                or re.search(
                    "已[经]?交|发出去|交过去|已[经]?发|客户退|验收|上线后", pair
                )
            )
            and (_REDO.search(q) or re.search("修好|补齐|重打|重调", q))
            and not re.search("省|沿用|替代|免去|无需|避免|从头估", q)
        ):
            bind("rework")
        if (
            (_MISSING.search(q) or _CONSEQUENCE.search(q))
            and _MISSING.search(pair)
            and (_OWNER.search(pair) or _RESOURCE.search(pair))
            and (
                _CONSEQUENCE.search(pair)
                or (_RESOURCE.search(pair) and _OWNER.search(pair))
            )
            and not _OWN.search(pair)
            and not re.search(
                "还没交.{0,6}先|没签合同|还没签|还没开始|原本没有|之前没|还没上线|还没验收|没办法估|没有问题|还没动工",
                pair,
            )
        ):
            bind("dependency")
        if (
            (_REUSE_SRC.search(q) or _REUSE_OP.search(q))
            and _REUSE_SRC.search(pair)
            and _REUSE_OP.search(pair)
            and not re.search(
                "不能用|没用上|没复用|放弃|不用旧|不可用|不能沿用|不能复用", pair
            )
        ):
            bind("reuse")
        if (
            _ESTIMATE.search(q)
            and not re.search("周[一二三四五六日]|星期[一二三四五六天日]|会议时间", q)
            and re.search(
                "几个|几位|多少|多久|多长|预估|估算|需要|大致|估个|估出|够不够|先估|大概|估计|得几|帮我预留|估下|估一下|算算|怎么估|要几",
                q,
            )
            and not _PAST.search(q)
            and re.search(
                "要|估|算算|要用|工作量|以后|预计|得|预留|安排|派|多久|打算", q
            )
        ):
            bind("estimate")
        if re.search(
            "工单退回|验收退回|驳回重|打回重|退回重|退回返修|被退回|客户打回|验收不通过",
            q,
        ):
            bind("rework")
        if re.search(
            "未签约|协议外|约定外|未约定|没约定|报价之外|未承诺|无偿扩展|超出约定|额外赠|原先没包含|原合同不包|没列在合同|新增了|另行收费|没列入|合同外|超出范围|不在原单|没谈过|免费多|原来没报|没在原|没算在合同|没列在",
            q,
        ) and not re.search(
            "已签约|不是|没有新增|原本就|已在|不再|不需|不加|合同外不", q
        ):
            bind("scope")
        if (
            re.search("估|预测|算算|数数|预留|估摸|预判|摸底|需要.{0,5}范围", q)
            and re.search(
                "人手|人力|工时|工日|人日|人时|个人|工程师|工作量|实施人员|人天|几天|多久",
                q,
            )
            and re.search(
                "后面|后续|后期|预留多少|下一|估个|估计|估算|估一下|估本期|帮估|得预测|先估|再估|估后续|需要.{0,7}范围|多少个工日|预估|给.{0,5}估",
                q,
            )
            and not re.search("实际|已经|预算|估过|总数|名单|报表|列|当初", q)
        ):
            bind("estimate")
        if re.search(
            "原单上加|顺带提|另提|临时加|约定外|在.{0,8}(?:清单|合同|原单)上.{0,5}(?:加|增)|超出(?:原|清单|合同|协议)|合同(?:外|之外|以外)|额外.{0,5}(?:加|做|送)|范围以外|未签的|原来没签|原本没|追加需求|不在报价",
            q,
        ):
            bind("scope")
        if (
            re.search(
                "重复计|交出去|交付|已交|已上线|交的|有误|出现故障|误拦|错了|当成|没过",
                pair,
            )
            and re.search(
                "重新核|重跑|重制|改完|修复|调整再|复验|再验|再交|再测|重发|重新做|补交|返修|补发|修好",
                q,
            )
            and not re.search("不用|不必|无需|免得|省", q)
        ):
            bind("rework")
        if (
            re.search(
                "还差|还没|还缺|缺少|在等|等着|尚未|还不给|催下|迟迟|卡着|被卡", pair
            )
            and re.search(
                "资源配额|客户|原厂|甲方|厂商|供应商|运营商|业主|渠道|审批|机房|接口|白名单",
                pair,
            )
            and re.search(
                "开不了|接不上|跑不动|用不了|进不了|起不来|没法|受阻|不了工|卡住|停着|干不了|不能|停了",
                q,
            )
        ):
            bind("dependency")
        if (
            re.search("旧|老项目|以前|上次|上回|现成|已有|留给下一|下次|下一期|之前", q)
            and re.search(
                "能不能用|能用以前|能接着用|挪过去用|拿过来|顶哪些|来做|留给.{0,6}用|继续套|拿来|接着用",
                q,
            )
            and re.search(ASSET + "|巡检工具|稿件|程序|脚本|视频|录好|课件", q)
        ):
            bind("reuse")
        previous = q
    return found


# A completed comparison is often embedded midway through a request. Extract
# a minimal plan + actual pair without letting a past tense in one project
# settle an unrelated or incomplete account in another.
_VALUE = r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十零百千万亿点]+)"
_UNIT = r"(?:万元|美元|元|千元|个?工时|个?小时|个?人[日天时]|工日|分钟|天|万|千)"
_AMOUNT = re.compile(rf"({_VALUE})({_UNIT})(?!名|台|户|条|个|人|件|次|家|份|单)")
_SUBJECT = re.compile(
    r"原定|原排|原批|原来定|核准|核定|预算|计划|预留|审批通过|批(?!次|次号)|立项|批复"
)
_POSTED = re.compile(
    r"完工|收工|实[际付做记耗]|已结|已付|结清|批准后付|花(?:费|掉|了|完)?|支付|已用|也用|付完|结账|用了|记账|登记|费用支出|付了|结了|支出|关账|付(?=[一二三四五六七八九十两百千万零\d])"
)
_UNSETTLED = re.compile(
    "未结|未付|未算|没收齐|没到[账帐]|未到账|还没结|没付|未核|没算|没结|待核|审核中|审批中|待[结付核退报查定]|没报|未报|未计|漏计|未入|没入|在途|含税|不含|另计|还欠|欠款|尾款|押金|应收|回款|漏报|下调|调增|调减|多付|少付|退[回款费].{0,3}(?:元|万|千)|追[加批]|超支了|预付款|首付款|尾款|垫付|外币|汇率|抵扣|另付|退还|补报|余款|折扣|暂估|预算上限|如果|假如|演练题|算术题|不一样|并非|没花|用不完|未花|预付|尚欠|还有.{0,5}费用|是否重复|已包含|扣税|补贴|亿|%|成比例|约[为有]|才付了一半|不同币种"
)
_DISJOINT = re.compile(
    r"(?:[甲乙丙A-Z]项目|项目[甲乙丙A-Z]|第[一二三四\d]期|[一二三四\d]期|[上下]期|标包[一二三\d甲乙丙]|去年|今年|[本前后]月|上个项目|另一个项目|另[一单个]|新项目)"
)


def paired_fact(text):
    if _UNSETTLED.search(text) or _INCOMPLETE.search(text):
        return False
    body = re.sub(r"\s+", "", text)
    same_unit = re.search(
        r"(?:工时|人天|人日|工日)(?:原)?计划("
        + _VALUE
        + r")(?:实耗|实记|实际|实做)(?:也|是|为)?("
        + _VALUE
        + r")(?![人天日元万千百小时\d])",
        body,
    )
    if same_unit and same_unit[1] == same_unit[2] and not _AMOUNT.search(body):
        return True
    # Exclude the count in a project name and rhetorical references to time.
    tokens = list(_AMOUNT.finditer(body))
    if len(tokens) > 2 or not tokens:
        return False
    first, last = tokens[0], tokens[-1]
    start = max(0, first.start() - 26)
    left = re.split(r"[。；!?？！]", body[start : first.start()])[-1]
    if re.search("已结清|已关账|已结束|另请核|再核对", left):
        left = re.split("已结清|已关账|已结束|另请核|再核对", left)[-1]
    right = body[last.end() : last.end() + 10]
    between = body[first.end() : last.start()]
    if (
        len(between) > 27
        or len(set(_DISJOINT.findall(left + between))) > 1
        or re.search(
            r"另[一单]|换成|调至|调[了为]|后来批|暂时|估计|第三方|下期|二期|这次[又要]|新厂|另一|下月|新一轮|大概|可能|预计|未来|尚未|另个|项目|\d|美元|预估|明年|对应|会花|预计|不确定|还是|打算|先付|明天",
            between,
        )
    ):
        return False
    if re.search("大概|可能|估计|拟付|预计|拟定|假设|不确定|模拟", left):
        return False
    if len(tokens) == 1:
        return bool(
            _SUBJECT.search(left)
            and _POSTED.search(left)
            and re.search("同为|都是|均为|皆为|全是", left)
        )
    if first.group().replace("个", "") != last.group().replace("个", ""):
        return False
    if re.search("另需|还有|再加|未|不含|剩余|可能|待|左右|暂定", right):
        return False
    return bool(
        (_SUBJECT.search(left) and (_POSTED.search(between) or between.endswith("付")))
        or (_POSTED.search(left) and _SUBJECT.search(between))
    )


_BUDGET = re.compile(
    "原计划|预算|计划|原来定|原定|原排|最初核的|核定|批了多少|批的|批复|批款|批准|核准|核的|当初批|排期|原估|原报|预留|批下来|原先排|先前批|原先报|排了|原本排|定的|核了|原批"
)
_SETTLED = re.compile(
    "已付|已结|结清|付清|结账|关账|对账|完工|完结|收工|已核|已完成|最终|结项|收尾|实[际付耗支记用做]|封账|核销|都付|付完|用掉|支出|花费|花完|用了|花了|花的|花光|记了|结算|验收完|报销完|确认过"
)
_PARITY = re.compile(
    "持平|刚好|正好|恰好|等于|相等|一致|相同|没差|无差|分毫不差|丝毫不差|没有差额|一样|不多不少|一分不差|没超也没省|全用完|严丝合缝|打平|对齐了|不差一分|没有偏差|完全相符|完全符合|没有出入|都[是为]|同为|刚刚好|用满|一分没多|原样花完|"
    "(?:批|核|给|定|排)了?多少.{0,5}(?:用|花|付|做|记)了?多少|"
    "(?:用|花|记|付)了?(?:计划|排期|批复|预算|核定|原来定|事先定)(?:里|中)?(?:定|批|排)?的"
)
_SPECULATIVE = re.compile(
    "是不是|是否|能否|能不能|吗|估计|大概|预计|预付|首付|余款|还没|没付|不确定|暂定|如果|假设|将要|才付|目前只|可能|还有|仅|只付|之内|不超过|不到|高于|低于|预算内|大约|不[是能再会可敢够]|看似|接近|差不多|几乎|表面|很难|应该|没有持平|不持平|不等|不相等|并没|还差|仍差|不一样|不一致|多[花付了]|少[用花了]|超过|超出|差了|节余|超支|拟|不相同|并不|大致|问题是|据说|需核实"
)


def stated_parity(text):
    """Recognize an explicit settled equality even if one or both values are omitted.

    Only for mixed work. Never repair a contradiction, answer a hypothetical
    or carry a comparison across a different project or a pending payment.
    """
    if _INCOMPLETE.search(text) or re.search(
        "另计|未清|暂扣|待付|未结|未付|尾款未|没到账|未收|退[款费]|预付|汇率|单价|税|尚欠|预算调整|调增|调减|项目[AB甲乙]|[AB甲乙]项目",
        text,
    ):
        return False
    # Two stated values must be evaluated numerically, even when someone
    # describes them as the same. This guard includes bare Chinese numerals.
    if len(list(_AMOUNT.finditer(text))) > 1:
        return False
    for sentence in re.split("[。；;!?？]", text):
        if re.search(
            r"按(?:照)?(?:原)?(?:计划|预算|约定额度|批准金额)(?:的)?(?:[一二三四五六七八九十两零百千万元块.\d]+)?(?:结清|全额付清|付清)",
            sentence,
        ) and not _SPECULATIVE.search(sentence):
            return True
        clauses = re.split("[，,]", sentence)
        for i, clause in enumerate(clauses):
            if not _PARITY.search(clause):
                continue
            for fragment in (clause, "，".join(clauses[max(0, i - 1) : i + 1])):
                if (
                    _SPECULATIVE.search(fragment)
                    or len(set(_DISJOINT.findall(fragment))) > 1
                ):
                    continue
                if not (_SETTLED.search(fragment) and _BUDGET.search(fragment)):
                    continue
                if re.search(
                    "能算|帮.{0,4}看看|问下|查一下|算不算|是不是|到底|有没有|想知道|可不可以|确定.{0,9}吗",
                    fragment,
                ):
                    continue
                values = re.findall(
                    r"\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万亿点]{2,}", fragment
                )
                if len(set(values)) > 1 and not re.search(
                    "分毫不差|一分不差|不多不少", fragment
                ):
                    continue
                return True
    return False
