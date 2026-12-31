"""Ephemeral V20 candidate IDs for confirmation only, on server-authorized peers.

Input is the business focus *after* local routing and exclusion checks. Never
cache a shared snapshot, accept peers from the client or publish match traces.
"""

import re
from unicodedata import normalize

from enterprise_calibration import EXCLUDE, LIMIT
from enterprise_variance import ROLES
from enterprise_vocabulary import NEG, matches

# Independent of the reviewed cause ID. Group related actions rather than
# equating unseen code names. A bare generic noun is never enough evidence.
_FRAMES = {
    "repeat": (
        r"折返|折回|折了回来|回炉|回锅|返场|回头[路跑]|返程|返跑|返身|掉头|调头|走回头|"
        r"回头再|退回|退单|退件|退稿|打回|退回来|退了回来|发回|重来|重走|重跑|重过|"
        r"返工|返修|回修|复验|重验|重测|补测|翻工|推倒重|回到起点|从头再|"
        r"(?:重[新头]|从头|回去|重返|又得|再来|再走|再跑|再过|再做|重新来).{0,7}(?:一[回遍次趟轮道]|验|流程|测试|再来)|"
        r"(?:退|回去|回来|返|反复|驳回|退了|被拒|有误|过不了|没过|未过).{0,8}(?:再走|再来|重新|再跑|改|再交|再送|再验|补交|走一遍)"
    ),
    "gate": (
        r"候闸|候批|待批|等批|等闸|等门|候门|闸口|候签|待签|待放行|等放行|等绿灯|等开闸|等开门|卡口|卡闸|卡审批|等批文|"
        r"(?:闸|门禁|通行|外面|对面|章|口子|权限|批文|许可|手续|对方|甲方|业主|外部|签字|绿灯|审批|授权).{0,8}"
        r"(?:没开|未开|没给|未批|迟迟|一直|卡着|卡住|没放|未放|未到|没到|没落|不开|不放|未亮|没亮|还差|才能|才让|才行|等着)|"
        r"(?:等|候|卡在|卡着|还差|就差|缺|迟迟|尚未|还没|等着|没等到|还得).{0,9}"
        r"(?:放行|开门|解锁|开闸|抬杆|开绿灯|盖章|批复|权限|许可|批准|同意|点头|签字|签批|开口子|通行|让进|答复)"
    ),
    "bundle": (
        r"搭单|搭车|搭便车|搭售|搭送|捎单|蹭单|夹单|带单子|顺带|顺捎|顺手捎|顺路带|捎带|搭进去|夹带|塞单|搭个便车|顺车|"
        r"(?:顺手|顺路|一道|一并|顺道|白搭|附带|顺便|临时|再给|再往|一起|还想|又想).{0,7}"
        r"(?:捎|带|送|搭|做|弄|塞|加|添|包)|"
        r"(?:原单|单子|原价|订单|原合同|原约定|原来只).{0,10}(?:捎|塞|搭|多带|多包|加上|也要|顺便|再给)"
    ),
    "plan": (
        r"脚程|估工|估时|盘工|估个工|算人头|盘人手|算工期|掂量工期|人手预算|工期摸底|掐工期|盘工期|盘算用工|"
        r"(?:盘|算|估|摸|核|掂|掐|匡|备|配|派|拨|留|排|打算|安排|要|需要|得).{0,7}"
        r"(?:人手|几位|几号人|用工|几个?人|多少人|几天|几晚|几周|多久|多长时间|多少天|多少时间|多少日|工期|工夫|功夫|人头|班次|几班|人日)|"
        r"(?:人手|人头|用工|时间|工期|脚程|排班).{0,7}(?:盘|算|估|摸底|掂|留多少|够不够)"
    ),
    "adapt": (
        r"借旧|借老|借底|借壳|吃老本|旧底|老底|旧框架|老方子|旧方子|旧瓶|借用旧|旧料新用|旧物新用|利旧|旧件新用|搬旧|"
        r"(?:老|旧|上次|上回|上家|前次|前一|之前|原有|原先|原来|现成|以前|过往|上个).{0,10}"
        r"(?:挪|改改|再用|接着|拿来|套|借|照搬|拿过来|搬来|接上|直接用|还能用)|"
        r"(?:搬|拿|借|用|套|挪|照着|套上|改改|抄).{0,6}(?:以前|之前|上次|上回|上个|前次|现成|原来|老的|旧的|老版|旧版|底子|底稿|底板|老本)"
    ),
}
_PATTERNS = {key: re.compile(body) for key, body in _FRAMES.items()}
_WORK = re.compile(
    r"客户|甲方|工单|订单|这单|单子|交付|项目|进场|进度|合同|验收|方案|上线|需求|部署|接手|售后|"
    r"现场|流程|评审|报价|实施|团队|开工|排期|签约|签收|报价|开发|对接|交差|交件|复盘|"
    r"经验|求助|如何应对|怎么(?:办|处理|做|推进|应对)|下一步|what should|how to"
)
_VETO = re.compile(
    r"除外|跳过|不必|不要|别再|别问|不管|不理|不予|不提|不说|不讨论|不聊|不考虑|用不着|算了|并无|并没|"
    r"没发生|未发生|取消|撤销|撤回|撤掉|作废|已解决|已结束|已完成|已放行|已通过|假设|假如|如果|要是|万一|"
    r"演练|演示|模拟|示例|例句|测试数据|培训|练习|排练|彩排|术语|释义|什么意思|什么叫|是啥|怎么读|"
    r"字段|按钮|标题|界面|报表|统计|导出|筛选|编号|改名|观鸟|鸟类|候鸟|风景|景点|车票|出游|旅游|"
    r"跑步|跑道|马拉松|徒步|登山|物流|快递|顺风车|交通|航班|预算持平|结算|实际用|已耗"
)


def _compact(text):
    return re.sub(r"(?<=[\u3400-\u9fff])[\s·_-]+(?=[\u3400-\u9fff])", "", text)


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
    if not body or NEG.search(body) or EXCLUDE.search(body) or _VETO.search(body):
        return []
    context = bool(_WORK.search(body))
    frames = _frames(body)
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
