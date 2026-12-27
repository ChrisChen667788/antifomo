"""Keep requests for a concrete case value out of the experience channel entirely."""
from __future__ import annotations

import re
import unicodedata

from app.services.commercial_experience_rank import needs_source
from app.services.commercial_experience_guidance import asks_current_status

# A past procedure can explain how to verify an item, never a value for this order.
# Apply before candidate enumeration, permission to query a provider, or any disclosure.
_VALUE = re.compile(
    r"多少钱|百分之几|几成|多少(?:家|人|个|份|台|点|万元|元|万|小时|分钟|天)|"
    r"(?:几月几日|哪天|几点|哪一天|何时).{0,8}(?:到账|恢复的|签的|签署的|到期|截止|生效)|"
    r"(?:有效期|到期日|截止时间|截止日|签发日期|签约日期).{0,12}(?:到哪|几号|哪一|是多少|几月)|"
    r"(?:编号|号码|序列号|标包号|合同号|证书号|通过率|达标率|准确率|报价|单价|税率|账期).{0,14}(?:多少|几|是什么|哪个|哪一)|"
    r"(?:哪个|哪一个|哪一版|什么).{0,5}(?:构建版本|版本号|编号|序列号)|"
    r"(?:已查明|最终查明|本次事故|这次故障|最终认定).{0,14}(?:原因|根因|结论|责任人)"
)


def requires_current_evidence(query: str) -> bool:
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", query))
    return needs_source(text) or bool(_VALUE.search(text)) or asks_current_status(text)
