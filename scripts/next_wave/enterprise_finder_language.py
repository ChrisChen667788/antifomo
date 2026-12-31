"""Local, explainable question routing. No business text or amounts in the index."""

import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from enterprise_library import clean
from enterprise_variance import CAUSES, TERMS
from forecast_io import ensure

SEEDS = json.loads(Path(__file__).with_name("enterprise_finder_seeds.json").read_text())
assert set(SEEDS) == {*CAUSES, "other"}


def fold(text):
    return " ".join(
        unicodedata.normalize("NFKC", text)
        .casefold()
        .replace("’", "'")
        .replace("-", " ")
        .split()
    )


def grams(text):
    for part in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", fold(text)):
        if part.isascii():
            yield part
        else:
            for size in (2, 3):
                for i in range(len(part) - size + 1):
                    yield part[i : i + size]


def sparse_index():
    docs = [(k, set(grams(s))) for k, examples in SEEDS.items() for s in examples]
    counts = Counter(g for _, tokens in docs for g in tokens)
    idf = {g: math.log((len(docs) + 1) / (n + 1)) + 1 for g, n in counts.items()}

    def embed(q):
        f = {g: idf[g] for g in q if g in idf}
        length = math.sqrt(sum(w * w for w in f.values()))
        return {g: v / length for g, v in f.items()}

    vectors = [(label, embed(features)) for label, features in docs]

    def retrieve(q):
        v = embed(set(grams(q)))
        scores = dict.fromkeys(SEEDS, 0.0)
        for key, row in vectors:
            common = row.keys() & v.keys()
            if len(common) >= 2:
                scores[key] = max(
                    scores[key], sum(v[g] * row[g] for g in sorted(common))
                )
        return scores

    return retrieve


sparse = sparse_index()
RULES = {
    "scope": r"(?:加|增|多要|送|顺便|顺手|扩)[了个两俩一几些张家份套台新项增]{0,5}(?:客户要求|功能|报表|门店|模块|店|站点|接口|项目|需求|看板|导出|服务|活|点位|一项)|多要|白送|搭送|赠品|不收钱|不加钱|没补钱|没收钱|算送|另签|超合同|合同.{0,5}(?:以外|没写|之外|没约定)|当初.{0,4}包[不在含]|原来.{0,4}只签|本来.{0,6}(?:只|约定|答应).{0,12}(?:又|也|还|多|连)|原本.{0,10}(?:又加|却要|后来)|没在.{0,5}(?:报价|原范围)|增补|临时加|免费做|不在.{0,6}范围|beyond (?:our |the )?(?:contract|scope)|unbilled|scope expansion|additional (?:sites?|work|features?)|complimentary|thrown in|for free",
    "rework": r"修[正改好完了复掉补]|回归测试|改.{0,4}(?:几次|几轮|几版|一遍|重来|又改)|回炉|重来|复验|重新做|再跑|重新跑|重跑|回退.{0,3}重|做错|老毛病|又出错|质量问题|返场|重新交付|(?:打|退)回.{0,5}(?:改|重|做)|退给.{0,7}(?:次|遍)|测试.{0,4}(?:不合格|不过)|\b(?:reopened|retesting|regression test|patches|fixing|retest|rebuild)\b",
    "dependency": r"(?:外部|厂商|甲方|对方|硬件厂|客户|伙伴|银行|机房|别人|渠道).{0,12}(?:不给|没给|耽误|没[有把交批提到开放准]|晚到|迟|卡|放行|未开|没准备|还没|不配合|没好|阻塞)|(?:卡在|等|受制于|依赖).{0,5}(?:那边|外部|回信|许可|放行|到货|环境|厂|权限|数据|对方|资料|开通|接口|配合|硬件|审批|进场)|(?:白名单|账号|进场|权限|数据|样本|设备|接口|环境|资料|到货).{0,8}(?:未开|没到|未交|不给|迟|没给|没批|没开|没下|晚了|卡住)|\b(?:client delay|depends on|bottleneck|pending access|dependency|dependencies|held up|not ready)\b",
    "estimate": r"(?:安排|需要|派|投入|算|排|估|得|用).{0,3}(?:多少|几|几个)(?:人|天|小时|位工程师|个工程师|班)|人手|人月|(?:原来|当初|最早|最初|一开始).{0,8}(?:只算|少算|只报|报了|估了|排了)|(?:估|算|预算)(?:偏|漏|得太|高了|低了)|估计|少估|多估|没算|算进去|工期偏差|工期预|预计投入|(?:几|多少)人干|\b(?:estimates|staffing|sizing|underestimate|underquote|engineer days|man hours|resourcing|budgeted hours|person hours)\b",
    "reuse": r"现成|老方案|直接用|照搬|复制|不用重写|不必重写|少写|省了|省掉|免得重做|重复利用|不用从头|标准包|直接套|拿.{0,8}(?:上个|旧的|过去|之前|原来|上回|上次|以前).{0,8}(?:改|用|搬|抄|套)|(?:已有|原有|旧|原先|之前|已有的|共享).{0,3}(?:模块|工具|方案|代码|配置|资产|组件|包)|(?:上个项目|老项目).{0,8}(?:用|搬|改|套)|\b(?:repurpose|off the shelf|prebuilt|reusable|boilerplate|reusing|reuse|saved us)\b",
    "stable": r"打平|分毫不差|一分不差|零偏差|不多不少|无偏差|不差一分|没[有多].{0,3}也没少|按.{0,6}(?:刚好|正好).{0,3}花完|(?:刚好|正好).{0,5}(?:花完|等于|用完|相符)|(?:实际|成本|支出|结算).{0,10}(?:一致|相等|吻合|对得上|刚刚好|分不差|完全相符)|(?:exactly|right) (?:on|at) (?:the )?budget|no (?:budget |cost )?variance|matched (?:the )?budget",
}
COMPILED = {k: re.compile(v) for k, v in RULES.items()}
BREAK = re.compile(
    r"[,，。；;？?!！]|而是|实际是|只想|只查|只看|但我|我要看|\b(?:instead|but|rather)\b"
)
NEG = re.compile(
    r"先别|别管|别看|不看|别提|不查|不提|不算入|不包括|不要看|不考虑|不谈|不问|没出现|没碰到|没发生|不涉及|不想|不讨论|不需要|不是|并非|不要|不用|无需|排除|没有|无关|不包含|去掉|忽略|\b(?:not|never|without|exclude|except|no|didn't|don't|isn't|wasn't)\b"
)
OTHER = re.compile(
    r"(?:邮件|落款|签名|简历|会议纪要|周报|发票|报销|日历|合同扫描|通讯录|联系人|联系方式|联系电话|回款|人事|开会|会议室|文件夹|文档目录|密码|天气|登录|ppt|invoice|signature|meeting minutes|password|contacts?\b)"
)
ELABORATE = re.compile(
    r"估[错少多算计时]|低估|漏算|多算|少算|估[得了]|预估|原先.{0,3}工时|预[计算]投入|偏差|安排|报[了的]|工作量|estimate|underquote|planned|budgeted"
)


def rewrite(q):
    return re.sub(
        r"\bno (?:extra )?(?:cost|charge)\b",
        "free work",
        q.replace("有没有", "有无")
        .replace("能不能", "能否")
        .replace("没有超支", "未超支")
        .replace("是否有", "有无")
        .replace("没有多收", "没收钱")
        .replace("没有收费", "没收费")
        .replace("有没有", "有无")
        .replace("没有预算差异", "符合预算")
        .replace("没有差额", "符合预算")
        .replace("没有偏差", "符合预算")
        .replace("没多花也没节省", "持平")
        .replace("no budget variance", "on budget")
        .replace("no variance", "on budget")
        .replace("是不是", "是否")
        .replace("不多不少", "持平"),
    )


def classify(text, entries=(), model=None):
    q = rewrite(fold(clean(text, 160)))
    include, exclude = {}, set()
    erased = False
    for clause in BREAK.split(q):
        if not clause:
            continue
        neg = NEG.search(clause)
        for key in CAUSES:
            hits = [
                (r.search(clause), src)
                for r, src in ((TERMS[key], "phrase"), (COMPILED[key], "pattern"))
            ]
            for m, src in hits:
                if not m:
                    continue
                if (neg and m.start() >= neg.end()) or re.search(
                    r"无关|排除掉|先不看", clause[m.end() :]
                ):
                    exclude.add(key)
                elif (
                    key == "reuse"
                    and OTHER.search(clause)
                    and m[0] in ("模板", "template", "脚本")
                ):
                    erased = True
                else:
                    include.setdefault(key, src)
    if entries:
        from enterprise_vocabulary import matches

        for e in entries:
            if matches(e["term"], text) and e["cause"] in CAUSES:
                include[e["cause"]] = "project"
    for k in exclude:
        include.pop(k, None)
    if (
        "estimate" in include
        and include["estimate"] != "project"
        and include.keys() & {"rework", "reuse", "stable"}
        and not ELABORATE.search(q)
    ):
        include.pop("estimate")
    if (
        "stable" in include
        and include.get("estimate") != "project"
        and not re.search("漏算|少算|低估|工时偏差", q)
    ):
        include.pop("estimate", None)
    blocked = bool(OTHER.search(q) or NEG.search(q) or erased or exclude)
    status = "off" if model is None else "not_needed"
    if not include and not blocked and len(q) >= 4:
        scores = sparse(q)
        best, second = sorted(scores, key=scores.get, reverse=True)[:2]
        if (
            best != "other"
            and scores[best] >= 0.36
            and scores[best] - scores[second] >= 0.08
        ):
            include[best] = "similar"
        if model is not None:
            try:
                values = model(q)
                ensure(
                    isinstance(values, dict)
                    and set(values) == set(SEEDS)
                    and all(
                        type(v) in (float, int)
                        and math.isfinite(v)
                        and -1.0001 <= v <= 1.0001
                        for v in values.values()
                    )
                )
                first, next_key = sorted(values, key=values.get, reverse=True)[:2]
                v = values[first]
                if first != "other" and v >= 0.16 and v - values[next_key] >= 0.035:
                    if not include or first in include:
                        status = "used"
                        include[first] = "semantic"
                    else:
                        status = "disagreement"
                        include.clear()
                else:
                    status = "abstained"
            except (
                RuntimeError,
                ValueError,
                TypeError,
                AttributeError,
                TimeoutError,
                OSError,
                OverflowError,
            ):
                status = "unavailable"
    return {
        "routes": include,
        "excluded": sorted(exclude),
        "model": status,
        "fallback_blocked": blocked,
    }
