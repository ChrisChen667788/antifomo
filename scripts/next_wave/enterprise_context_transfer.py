"""Ephemeral V20 candidate IDs for confirmation only, on server-authorized peers.

Input is the business focus *after* local routing and exclusion checks. Never
cache a shared snapshot, accept peers from the client or publish match traces.
"""

import re
from unicodedata import normalize

from enterprise_calibration import EXCLUDE, LIMIT
from enterprise_variance import ROLES
from enterprise_vocabulary import NEG, matches

# Some actions need both a precondition and its consequence. Limit gaps so
# tokens from unrelated work items do not act as evidence for each other.
_REJECT = r"(?:错了|有误|偏了|出错|漏了|被退|退下|退了|驳回|未过|未通过|不合格|拆掉|撤下|下架|拒收|退还|不达标|不满意)"
_MISSING = r"(?:尚未|迟迟没|不给|没|未)(?:把|给|提供|批|签|出|交|发|放|接通|开通|办下|送到|到位|到|开|回复|就绪)"
_DELAY = r"(?:等着|干等|只能等|卡[着在住]|没法|无法|不能|不了|不下去|不起来|停工|停摆|动不了|过不去|进不去|耽搁|干不了|停在|停着|暂停|没处|搁置|[接进读取传登验连收]不[进出上到通])"
_RESTRICTED = r"(?:没(?:有)?(?:谈|提|讲|签|约|写|含)|只(?:签|有|说|谈|订|含|包含|写|买|约定|包括|做|负责)|原(?:单|价|约定|合同|协议)|压根没|不在.{0,7}(?:合同|清单|范围)|价[格钱](?:不动|不变))"
_EXTRA = r"(?:也(?:一|给|得|要|顺)|一块[儿做]|一并|顺手|顺路|一道|顺道|顺便|顺带|再给|捎上|搭上|附送|还想|又想|还叫|追加|附加|再送|多做|多给|又要|也做|也接|免费|赠送|再搭)"
_PRIOR = r"(?:上回|上次|上个|过去(?!了|的)|从前|先前|之前|以前|原先|已有|原有|现成|去年|上季|上一|旧版|旧的|前次|老版|老的)"
_ADAPT = r"(?:改[改了几下完一过个两三]|复制过|替换|换[上掉了几一成过个两三]|翻新|套上|继续用|搬过|拿来|搬来|挪用|接着用|照用|沿用|借来|抄来|当底|直接用|接着讲)"

# Independent of the reviewed cause ID. Group related actions rather than
# equating unseen code names. A bare generic noun is never enough evidence.
_FRAMES = {
    "repeat": (
        rf"{_REJECT}.{{0,20}}(?:重新|再[走做跑排装画改写发交提交审送配来]|重[画整修写编做装配排印制提发测验打]|一遍|一次)|"
        r"折返|折回|折了回来|回炉|回锅|返场|回头[路跑]|返程|返跑|返身|掉头|调头|走回头|"
        r"回头再|退回|退单|退件|退稿|打回|退回来|退了回来|发回|重来|重走|重跑|重过|"
        r"返工|返修|回修|复验|重验|重测|补测|翻工|推倒重|回到起点|从头再|"
        r"(?:重[新头]|从头|回去|重返|又得|再来|再走|再跑|再过|再做|重新来).{0,7}(?:一[回遍次趟轮道]|验|流程|测试|再来)|"
        r"(?:退|回去|回来|返|反复|驳回|退了|被拒|有误|过不了|没过|未过).{0,8}(?:再走|再来|重新|再跑|改|再交|再送|再验|补交|走一遍)"
    ),
    "gate": (
        r"(?:只[有等]|先让|还得|还在等).{1,12}(?:批|开通|签|发|给|提供|到位|到货|寄).{0,8}(?:才[能可行]|方可)|"
        rf"{_MISSING}.{{0,18}}{_DELAY}|{_DELAY}.{{0,18}}{_MISSING}|"
        r"(?:还?得等|先等|要等|等到|只能等|要待).{1,18}(?:才|再[走动做开]|之后|方可)|"
        r"候闸|候批|待批|等批|等闸|等门|候门|闸口|候签|待签|待放行|等放行|等绿灯|等开闸|等开门|卡口|卡闸|卡审批|等批文|"
        r"(?:闸|门禁|通行|外面|对面|章|口子|权限|批文|许可|手续|对方|甲方|业主|外部|签字|绿灯|审批|授权).{0,8}"
        r"(?:没开|未开|没给|未批|迟迟|一直|卡着|卡住|没放|未放|未到|没到|没落|不开|不放|未亮|没亮|还差|才能|才让|才行|等着)|"
        r"(?:等|候|卡在|卡着|还差|就差|缺|迟迟|尚未|还没|等着|没等到|还得).{0,9}"
        r"(?:放行|开门|解锁|开闸|抬杆|开绿灯|盖章|批复|权限|许可|批准|同意|点头|签字|签批|开口子|通行|让进|答复)"
    ),
    "bundle": (
        r"(?:也做|也包|也弄|也接|也收|也放|一并加|一并放)(?:进|进去|上|起来|到).{0,9}(?:系统|平台|应用|方案|服务|清单|软件|产品|助手)|"
        r"(?:也|又|还|再|多)(?:要|想|让|给|来|做|加|添|送|塞).{0,15}(?:赠品|免费|白送|不收费|不加钱)|"
        rf"{_RESTRICTED}.{{0,24}}{_EXTRA}|{_EXTRA}.{{0,24}}{_RESTRICTED}|"
        r"搭单|搭车|搭便车|搭售|搭送|捎单|蹭单|夹单|带单子|顺带|顺捎|顺手捎|顺路带|捎带|搭进去|夹带|塞单|搭个便车|顺车|"
        r"(?:顺手|顺路|一道|一并|顺道|白搭|附带|顺便|临时|再给|再往|一起|还想|又想).{0,7}"
        r"(?:捎|带|送|搭|做|弄|塞|加|添|包|接上|开通|接进|接入)|"
        r"(?:原单|单子|原价|订单|原合同|原约定|原来只).{0,10}(?:捎|塞|搭|多带|多包|加上|也要|顺便|再给)"
    ),
    "plan": (
        r"(?:要|得|需|预计|预留|投入|还剩|安排|大概).{0,6}(?:多少|几)(?:个)?(?:人天|人日|人时|工时|小时|班次|人月)|"
        r"(?:推[敲算一测]|预[测判留]|测一|摸一|粗算|测算|推推).{0,12}(?:人手|用时|工时|工期|天数|人数|人头)|"
        r"脚程|估工|估时|盘工|估个工|算人头|盘人手|算工期|掂量工期|人手预算|工期摸底|掐工期|盘工期|盘算用工|"
        r"(?:盘|算|估|摸|核|掂|掐|匡|备|配|派|拨|留|排|打算|安排|要|需要|得).{0,7}"
        r"(?:人手|几位|几号人|用工|几个?人|多少人|几天|几晚|几周|多久|多长时间|多少天|多少时间|多少日|工期|工夫|功夫|人头|班次|几班|人日)|"
        r"(?:人手|人头|用工|时间|工期|脚程|排班).{0,7}(?:盘|算|估|摸底|掂|留多少|够不够)"
    ),
    "adapt": (
        rf"{_ADAPT}.{{0,15}}(?:省[去下事]|免[去掉]|不必另[写做]|不用再[写做]|就能[给发用跑讲])|"
        rf"{_PRIOR}.{{0,19}}{_ADAPT}|{_ADAPT}.{{0,7}}{_PRIOR}|"
        r"(?:借|拿|搬|用|套|挪)(?:来|了)?(?:去年|老|旧|过往|上回).{0,5}(?:版|套|模|底|表|方案|稿|册|资料|脚本)|"
        r"借旧|借老|借底|借壳|吃老本|旧底|老底|旧框架|老方子|旧方子|旧瓶|借用旧|旧料新用|旧物新用|利旧|旧件新用|搬旧|"
        r"(?:老|旧|上次|上回|上家|前次|前一|之前|原有|原先|原来|现成|以前|过往|上个).{0,10}"
        r"(?:挪|改改|再用|接着|拿来|套|借|照搬|拿过来|搬来|接上|直接用|还能用)|"
        r"(?:搬|拿|借|用|套|挪|照着|套上|改改|抄).{0,6}(?:以前|之前|上次|上回|上个|前次|现成|原来|老的|旧的|老版|旧版|底子|底稿|底板|老本)"
    ),
}
_PATTERNS = {key: re.compile(body) for key, body in _FRAMES.items()}
_WORK = re.compile(
    r"客户|甲方|工单|订单|这单|单子|交付|项目|进场|进度|合同|验收|方案|上线|需求|部署|接手|售后|"
    r"现场|流程|评审|报价|实施|团队|开工|排期|签约|签收|投标|开发|对接|交差|交件|复盘|"
    r"售前|销售|服务(?:部|人员|团队|这边|岗|组|同事|经理)|做服务|负责服务|招标|提案|签单|运维|"
    r"试点|续约|谈判|物业|采购|工期|催办|签字|谈定|约定|价格|周会|晨会|日报|周报|审核|抽查|抽检|"
    r"联调|权限|对账|开通|接入|验单|送审|交[给出过掉]|发版|返单|店长|运营商|厂商|"
    r"巡检|巡查|工时|人天|服务记录|业务|使用说明|操作手册|操作指引|操作提示|清单|设备商|"
    r"(?:总结|分享|说明|介绍|推广).{0,10}(?:做法|办法|经验|过程|方法)|"
    r"经验|求助|如何应对|怎么(?:办|处理|做|推进|应对)|下一步|what should|how to"
)
# A metaphor used literally may appear alongside real work nouns in the
# background. Identify the requested activity, not merely the location.
_PLACE_NAME = r"(?:店名|地名|取名|起名|餐馆|饭店|餐厅|会议室的名字|名字叫|咖啡馆|面馆)"
_MEET = (
    r"(?:集合|碰头|吃饭|吃[早午晚]饭|订桌|聚餐|导航|在哪|路口|怎么去|几点见|地址|指路)"
)
_TRIP = r"(?:搭.{0,3}车|走路|地图|地铁[站口]|车站|导航|打车|步行|换乘|公交|自驾|骑车)"
_DISTANCE = r"(?:路线|路程|车程|脚程|多远|几站|多长|怎么走|几公里|多少公里|多少米|几分钟|路费|票价)"
_NON_WORK = re.compile(
    rf"{_PLACE_NAME}.{{0,32}}{_MEET}|{_MEET}.{{0,32}}{_PLACE_NAME}|"
    rf"{_TRIP}.{{0,25}}{_DISTANCE}|{_DISTANCE}.{{0,25}}{_TRIP}|"
    r"(?:起名|取名|叫作|名字|命名).{0,24}(?:招牌|牌子|导览|路标|门牌|醒目|标识牌|告示)|"
    r"(?:沙盘|模拟|假装|示例|演示).{0,32}(?:讲师|练习|练了|练完|教学|试讲|签到表|课堂|实训)|"
    r"演练|演习|角色扮演|彩排|模拟(?:场景|题|训练|练习|案例|客户|一[次下])|举例说明|"
    r"虚构|假想|假扮|排练|练习题|课堂作业|情景剧|剧本|情境题|"
    r"(?:周[末日六天]|下班|放假|休假|家人|亲戚|朋友|孩子|自家|邻居|家里|私下|假期|暑假|寒假)"
    r".{0,28}(?:自驾|出游|打球|玩|散步|郊游|拍照|鞋|旅行|搭车|出行|钓鱼|爬山|骑行|露营|骑车|逛街|做饭|装修|摄影|徒步)|"
    r"(?:观鸟|跑步|徒步|登山|旅游|骑行|自驾|马拉松|郊游|旅行).{0,18}(?:路线|爱好|视频|比赛|跑道|沿途|攻略|照片|游记|公里|拍照|去玩)|"
    r"(?:邻居|朋友|家人|同学).{0,12}(?:上车|搭车|顺路|拼车|开车)|"
    r"(?:只(?:有|听[到见]|说|写|留)|就[写说留]|仅有).{0,14}[“「][^”」]{2,10}[”」].{0,18}(?:哪件事|听出|看出|什么意思|什么操作|说什么|判断|猜出)"
)
_VETO = re.compile(
    r"(?:不缺|没缺|未缺|已经有).{0,8}(?:权限|许可|授权|文件|批复|签章)|"
    r"(?:未被|没被|没让|没叫|未让|没打算|不打算).{0,4}(?:卡|挡|阻|退|返|改|重做|搭|借用|复用|多做)|"
    r"除外|跳过|不必|不要|别再|别问|不管|不理|不予|不提|不说|不讨论|不聊|不考虑|用不着|算了|并无|并没|"
    r"没发生|未发生|取消|撤销|撤回|撤掉|作废|已解决|已结束|已完成|已放行|已通过|假设|假如|如果|要是|万一|"
    r"演示|模拟|示例|例句|测试数据|培训(?:题|班|中|时)|练习|术语|释义|什么意思|什么叫|是啥|怎么读|"
    r"(?:已经|已|刚刚)(?:拿到|获批|批下|给了|放行|办好|签收(?!.*(?:退|驳回|打回))|通过)|照常(?:施工|进场|推进|开工)|"
    r"(?:没什么|没人|无须|没再|并不|不曾|并未|从未|未曾).{0,8}(?:卡|挡|阻|等|退|打回|多要|重|搭|再|用|借)|"
    r"(?:本来|原本|原来|一开始|早就|原先|本就|已在).{0,9}(?:就含|已含|包括|包含|约定[内里]|范围[内里]|清单[里内]|合同[里内])|"
    r"没多要|一次(?:就)?(?:通过|验过)|实际(?:投入|出勤|天数|耗时)|从(?:头|零|空白).{0,8}(?:新写|开始写|新建|起草)|"
    r"字段(?:名|设置|显示|怎么|在哪|放哪|[?？]?$)|按钮|标题|界面|报表|统计|导出|筛选|编号|改名|观鸟|鸟类|候鸟|风景|景点|车票|出游|旅游|"
    r"跑步|跑道|马拉松|徒步|登山|物流(?!园|项目|客户)|快递|搭顺风车|航班|预算持平|结算|实际用|已耗"
)


def _compact(text):
    return re.sub(r"(?<=[\u3400-\u9fff])[\s·_-]+(?=[\u3400-\u9fff])", "", text)


def blocked(text):
    """Exclude explicit drills, private activities and context-free guessing.

    This narrow check may precede local routing. Work negations and negative
    evidence for individual actions remain local to the relevant route.
    """
    return isinstance(text, str) and bool(
        _NON_WORK.search(_compact(normalize("NFKC", text)))
    )


def _frames(body):
    return {
        name
        for part in re.split(r"[。;!?\n]", body)
        for name, pattern in _PATTERNS.items()
        if pattern.search(part)
    }


def _exception(entry, body):
    anchor = entry["phrase"]
    for phrase in entry["exceptions"]:
        if matches(phrase, body):
            return True
        # Preserve reviewed qualifiers even when the central term is paraphrased.
        left, _, right = phrase.partition(anchor)
        if any(piece and piece in body for piece in (left.strip(), right.strip())):
            return True
    return False


# Avoiding work on a *new* artifact can support adapting an existing one.
# Strip only these narrow cost-saving predicates; never strip a negated
# request to retrieve a cause, e.g. “不用查” or “不用旧版”.
_SAVED = re.compile(
    r"(?:不用|无需|不必|没必要)(?:另起炉灶|再起炉灶|(?:再|另)?(?:从空白页?|从头|从零|重新)[写做编画建]|再(?:写|做|编|画|建)一[份套版])"
)


def suggest(peers, text, role):
    """One unopposed cause supported by independent sources, or abstain."""
    if (
        role not in ROLES
        or not isinstance(text, str)
        or not 0 < len(text) <= 160
        or not peers
        or not 2 <= len(peers) <= 30
    ):
        return []
    body = _compact(normalize("NFKC", text).casefold()).strip("。,! ?")
    frames = _frames(body)
    negation_context = _SAVED.sub("", body) if frames == {"adapt"} else body
    if (
        not body
        or blocked(body)
        or NEG.search(negation_context)
        or EXCLUDE.search(body)
        or _VETO.search(negation_context)
    ):
        return []
    context = bool(_WORK.search(body))
    if len(frames) > 1:
        return []
    support = {}
    seen = set()
    for peer in peers:
        if (
            not peer
            or not peer.get("source")
            or not peer.get("seal")
            or peer["source"] in seen
            or not 1 <= len(peer["entries"]) <= LIMIT
        ):
            return []
        seen.add(peer["source"])
        for entry in peer["entries"]:
            if entry["role"] != role:
                continue
            anchor = entry["phrase"]
            exact = matches(anchor, body)
            family = _frames(anchor)
            overlap = family & frames
            if not exact and not overlap:
                continue
            if not exact and entry.get("literal_only"):
                return []
            if exact and family and frames and not overlap:
                return []
            cause = entry["add"]
            if (
                cause not in {"scope", "dependency", "estimate", "reuse", "rework"}
                or entry["remove"] in ("stable", cause)
                or _exception(entry, body)
                or (not context and body != anchor)
            ):
                return []
            # A paraphrase must share the same unambiguous action with both
            # sources. For opaque terms, only identical reviewed phrases count.
            if exact:
                support.setdefault(("literal", anchor, cause), set()).add(
                    peer["source"]
                )
            if (
                context
                and overlap
                and len(family) == 1
                and not entry.get("literal_only")
            ):
                support.setdefault(("action", next(iter(overlap)), cause), set()).add(
                    peer["source"]
                )
    if len({cause for _, _, cause in support}) != 1:
        return []
    return sorted({cause for (_, _, cause), ids in support.items() if len(ids) >= 2})
