"""Small local discriminative model. Inference needs no ML runtime or stored questions."""

import json
import math
import re
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

PATH = Path(__file__).with_suffix(".json")
META = ("field", "report", "definition")
WORK = ("scope", "rework", "dependency", "estimate", "reuse")


def terms(text):
    body = re.sub(r"[0-9]+(?:[.][0-9]+)?", "#", normalize("NFKC", text).lower())
    for part in re.findall(r"[a-z#\u3400-\u9fff]+", body):
        for size in (1, 2, 3):
            for start in range(len(part) - size + 1):
                yield part[start : start + size]


@lru_cache(maxsize=1)
def _weights():
    try:
        encoded = PATH.read_bytes()
        if (
            sha256(encoded).hexdigest()
            != "9b16419355cd7cb55983d222c7b2f3ec3882160d7b1a8d38cc1ff28230db87b6"
        ):
            return None
        obj = json.loads(encoded)
        return obj
    except (OSError, ValueError, TypeError, KeyError, AssertionError):
        return None


def predict(text):
    return score(text, _weights())


def score(text, model):
    if not model:
        return {}
    rows = model["weights"]
    values = [
        ((1 + math.log(n)) * rows[word][0], rows[word][1:])
        for word, n in Counter(terms(text)).items()
        if word in rows
    ]
    scale = math.sqrt(sum(v * v for v, _ in values))
    if not scale:
        return {}
    return {
        k: (model["bias"][i] + sum(v * w[i] for v, w in values) / scale) / 10000
        for i, k in enumerate(model["classes"])
    }


def purpose(text, scores):
    if not scores:
        return None
    best = max(META, key=scores.get)
    # Prefer the explicit work branch when a UI term is the deliverable.
    marker = {
        "report": r"导出|拉取|汇总|按[月周季天]|分别有|报表|列表|查看|各[区部组]|几[笔单个]|占比|明细|累计|统计|分布|排名|总数|下载|条数",
        "field": r"界面|页面|操作|点哪|菜单|系统里|控件|输入|填写|标签|筛选|改名|默认|开关|按钮|字段|显示|下拉|勾选|颜色|选项|文案|右侧|列表页",
        "definition": r"解释|含义|为啥叫|叫什么|叫做|理解|怎么讲|什么意思|区别|定义|说法|意思|通俗|概念|怎么说|啥叫|算什么|指啥|术语",
    }
    if (
        scores[best] < (-0.44 if re.search(marker[best], text) else 0.12)
        or scores[best] < max(scores[k] for k in META if k != best) + 0.14
    ):
        return None
    if re.search(
        r"(?:合同外|客户|甲方).{0,9}(?:要求|临时|要我们|想再|想加|要加|要免费)|验收.{0,5}(?:失败|打回|不通过)|(?:还在|得|一直)等.{0,8}(?:客户|审批|外部)|(?:预计|需要|还要|得).{0,5}(?:几|多少)(?:个)?(?:人|工时|小时)|重新(?:修|做|验收)|(?:没|未)开通|算错|有故障|漏数据|老系统迁移",
        text,
    ):
        return None
    return best
