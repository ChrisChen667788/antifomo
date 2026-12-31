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
    + "|错[了位把]|[写用导配接做算填弄印编]反|写漏|不一致|[算画印写记装导配]漏|不正确|不完整|有问题|出了问题|漏掉|搞反|多算|少算|错把|反了|漏发|驳回|丢了|出[了]?错|发现.{0,15}把"
)
_REDO = re.compile(
    r"重[新出编写发装交投跑做建排算测印录刷配打导签写绘修]|返修|返工|修订|改好|得改|改一遍|得换|推倒|回炉|退回|复测|复验|整改|补丁|再来一遍|再验|再测|拆了重"
)
_MISSING = re.compile(
    "没给|没批|没发|没开|未开|没通|未提供|未给|未回|还没|没有给|没把|找不到|没拿到|没出|迟迟|没办|没法拿|还在等|没确认|没放行|不肯|不让|等不到|没停|未到|没交|未放行|不给|未授权|没送"
)
_CONSEQUENCE = re.compile(
    "没法|不了|动不了|无法|卡住|卡着|停工|进不去|进不了|干等|开不了|被卡|接不进|不能开|不能进|走不下去|不下去|连不上|搁着|延误|只好等|停在"
)
_RESOURCE = re.compile(
    RESOURCE + "|施工证|入场手续|专用纸|网关|白名单|授权码|电梯|场地|原始读数|网络组"
)
_OWNER = re.compile(PARTY + "|设备商|工厂|厂里|机房|学校|校方|网络组|技术部|信息部")
_REUSE_SRC = re.compile(
    rf"(?:上次|上回|老|先前|当初|以前|前次|其他项目|原有|现成|之前|去年|旧|过去|上一|前一|上个|别的).{{0,14}}(?:{ASSET}|手册|指南|思路|样板|题库|报表|表|讲义|方案|流程|东西|资料|经验|成果|素材)"
)
_REUSE_OP = re.compile(
    "接着用|复用|沿用|拿来|搬过来|套[到用过]|直接用|省一|省下|省掉|省得|省[事时工钱力]|省了|能用|拿去|改几|改一|改改|接着|直接导|省些|免去|不必重|借用|少开发|不用从头|别从头|少做|少写|照搬"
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
    "结清|已结|收尾|结项|结账|实际|登记|实耗|实付|用了|用掉|已付|实记|成本|报了"
)
_LABOR = re.compile(
    r"([零一二两三四五六七八九十百千万\d.]+)个?(人天|天|人日|工时|小时|班次|人时|分钟)"
)
_HAZARD = re.compile(
    "未结|未付|未计|未报|有待|还欠|没算|未确认|没报|没付|尚欠|追加|调[高低减增]|调了|估计|还要算|还没结|大约|可能|另计|少了|多了|还差|不同项目|超支|不到|差不多|应该|大概|是否|[?？]|至少|最多|预计|退[款费]|扣|另外支付|分别|不含|不一样|没用完|不一致|[+-]"
)


def close_effort(text):
    """Normalize only explicit same-period labor comparisons, including unit ellipsis."""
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
            r"(?:实际|登记|实做|实耗|结算|汇总|实记)(?:也|是|了|好|为|用|算|记|总共|正好|刚好|刚巧|花|去|正|合计|最终|一共|消耗|投入|花费|\s){0,7}([零一二两三四五六七八九十百千万\d.]+)(?=$|[，,])",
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
            and _REDO.search(q)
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
        previous = q
    return found
