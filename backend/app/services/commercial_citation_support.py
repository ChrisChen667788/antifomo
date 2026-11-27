"""Evidence requirements for named signatories and physical measurements.

Apply to the visible excerpt before selecting citations. Token overlap cannot
turn a proposed signature or a number with the wrong dimension into evidence.
"""

import re
import unicodedata


_SIGN = r"(?:签署|签字|签收|签名|签章|签认|签发|验签|盖章)"
_PERSON = re.compile(r"哪位|何人|谁|姓名|名字|签[字署名收]人(?:是|为|[?？]?$)")
_SIGNED = re.compile(
    rf"(?:已|完成|正式|实际|最终|亲自|本人).{{0,18}}?{_SIGN}|"
    rf"{_SIGN}.{{0,12}}?(?:通过|成功|完成|有效)|"
    rf"(?:由|经).{{2,14}}?{_SIGN}|"
    rf"(?:签署人|签字人|签收人|签名人|签认人|签发人|验收人|签章人)\s*[:：为是]"
)
_NONFINAL = re.compile(
    r"未(?:完成|收到|回传|通过|予|有|签|盖|填写|签署)|尚(?:待|无)|待(?:签|发起|回传|确认|审核)|"
    r"无效|没有.{0,8}效力|已?撤销|吊销|退回|失败|作废|签署失败|空白|待定|拟由|将由|应由|"
    r"(?:须|需要|拟|计划|负责|应当|准备|要求).{0,12}(?:签署|签字|签名|签章)|"
    r"示例|样例|模板|待填|留空|匿名|未具名|不具名|未登记|未披露|未记录|未公开|未载明|未注明"
)
_SCOPED = re.compile(
    r"第?[一二三四五六七八九十\d]+(?:批次?|期|标段|号包)|(?:标包|批次|包号)\s*[A-Z\d]+",
    re.I,
)
_ACTIVITIES = re.compile(r"公路|铁路|水运|海运|航空|仓储|仓库用电")
_DIGITS = str.maketrans("一二三四五六七八九", "123456789")
# Principal dimensions; unit alone cannot identify the measured quantity (e.g. weight vs distance).
_MEASURES = (
    (r"功率", r"功率", r"(?:[kmg]?w(?![a-z])|[千兆毫]?瓦(?:特)?(?!时))"),
    (r"热值|发热量", r"热值|发热量|折算口径", r"(?:[kmg]?j|[千兆吉]?焦(?:耳)?)"),
    (
        r"排放(?:因子|系数)|碳(?:足迹|强度)",
        r"排放(?:因子|系数)|碳(?:足迹|强度)",
        r"(?:kg|g|t|千克|吨|克)(?:\s*(?:co2e?|二氧化碳))?",
    ),
    (
        r"重量|质量.{0,3}(?:千克|公斤|吨)",
        r"重量|净重|毛重|质量|称重",
        r"(?:kg|t|g|千克|公斤|吨|克)",
    ),
    (r"倍率|放大倍数", r"倍率|放大倍数", None),
)
_MISSING_VALUE = re.compile(
    r"未(?:约定|规定|给出|提供|列明|披露|确定|填写|载明)|尚无|没有|待(?:核|测|定)|不详|举例|示例"
)


def _text(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _qualifiers(text):
    values = set()
    for m in _SCOPED.finditer(text):
        v = re.sub(r"\s+", "", m[0]).removeprefix("第").replace("批次", "批")
        values.add(v.translate(_DIGITS))
    return values


def _eligible_scope(question, passage):
    wanted = _qualifiers(question)
    if wanted and not wanted <= _qualifiers(passage):
        return False
    modes = set(_ACTIVITIES.findall(question))
    return not modes or modes <= set(_ACTIVITIES.findall(passage))


_ACTOR_CUE = re.compile(
    r"(?:签署人|签字人|签收人|签认人|签名人|签发人|验收人|接收人|申请人|经办人|代表|"
    r"负责人|工程师|经理|主管|姓名|签字|签署|经办|签收)\s*[：:为是]?\s*"
    r"(?!已经|完成|尚未|签署|签字|签名|需要|均已|全部|未填|空缺|未定)[一-龥·a-z]{2,20}|"
    r"(?:由|经)\s*[一-龥·a-z]{2,18}.{0,3}(?:完成|签署|签字|签名)|"
    r"[一-龥·]{2,4}(?:本人|亲自|已于|已在|已用|当场|已完成)(?:.{0,15})(?:签署|签名|签字)|"
    r"(?:^[一-龥·]{2,4}|[：:，, ]+[一-龥·]{2,4})的(?:数字|电子)签名"
)


def _scoped_passages(q, passage):
    # Keep each batch/phase attached to its own clauses when a sentence compares several.
    bounds = [m.start() for m in _SCOPED.finditer(passage)]
    if _qualifiers(q) and len(bounds) > 1:
        passages = [passage[a:b] for a, b in zip(bounds, [*bounds[1:], len(passage)])]
    else:
        passages = [passage]
    return [s for s in passages if _eligible_scope(q, s)]


def support_predicate(question):
    """Return a narrow verifier only when the question requests a typed fact."""
    q = _text(question)
    process_question = re.search(r"(?:应当|应由|须由|需由|安排谁|计划由|由谁负责).{0,20}(?:签|盖章)", q)
    if _PERSON.search(q) and re.search(_SIGN, q) and not process_question:

        def supports_person(row):
            passage = _text(row["text"][:350])
            return any(
                _SIGNED.search(s) and _ACTOR_CUE.search(s) and not _NONFINAL.search(s)
                for s in _scoped_passages(q, passage)
            )

        return supports_person

    for intent, label, unit in _MEASURES:
        if not re.search(intent, q):
            continue
        # Descriptive questions about how to calculate a metric need not contain a number.
        if not re.search(
            r"多少|几(?:倍|吨|千|公)|为[何几]|具体值|数值|单位|系数是|倍率是|热值是|功率是",
            q,
        ):
            continue
        # Compute the unit match against a single field rather than borrowing numbers
        # from an adjacent field with another dimension.
        value = r"[-+]?\d+(?:[,.]\d+)*"
        unit_value = (
            re.compile(
                value + r"\s*" + unit + "|" + unit + r"(?:[/·][a-z\d³⁻一-龥]+)?"
                r"[\s()（）:：=、]*(?:为|实测|数值)?\s*" + value,
                re.I,
            )
            if unit
            else re.compile(value)
        )
        qualifiers = set(re.findall(r"额定|满载|待机|空载|净重|毛重", q))

        def supports_quantity(row):
            passage = _text(row["text"][:350])
            return any(
                re.search(label, s)
                and not _MISSING_VALUE.search(s)
                and all(k in s for k in qualifiers)
                and unit_value.search(s)
                for s in _scoped_passages(q, passage)
            )

        return supports_quantity
    return None
