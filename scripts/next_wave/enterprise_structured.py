"""Resolve request purpose, event bindings and comparison state independently."""

import json
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from enterprise_budget_bridge import resolve as bridge
from enterprise_budget_review import _answer
from enterprise_calibration import apply
from enterprise_chain_state import advance
from enterprise_context_transfer import suggest
from enterprise_discourse import dependency_open, reconcile
from enterprise_event_boundary import protect_boundary
from enterprise_event_chain import close_effort, paired_fact, relations, stated_parity
from enterprise_frames import _DELIVERABLE, _MEASURE, _OFF, parse
from enterprise_intent_context import _REASONS
from enterprise_ledger_graph import assess
from enterprise_library import clean
from enterprise_obligations23 import refine
from enterprise_purpose import meta_request
from enterprise_quantity_flow import resolve
from enterprise_reconciliation import integrate
from enterprise_reliable import route as previous
from enterprise_request_model import WORK, score
from enterprise_responsibility import apply_responsibility
from enterprise_review24 import apply_purpose, review
from enterprise_vocabulary import matches


@lru_cache(maxsize=1)
def _weights():
    try:
        data = Path(__file__).with_name("enterprise_frame_model.json").read_bytes()
        if (
            sha256(data).hexdigest()
            == "40d0d9fbbe5dc99b65448f153e268e267f93b597f0322d8d88cbc8dec9216c10"
        ):
            return json.loads(data)
    except OSError:
        pass
    return None


_ABSENT = {"basis": "", "scope": "unknown", "clarify": "", "status": "absent"}
_COST = re.compile(
    r"预算|计费|付款|工时|费用|实耗|结算|入账|花费|实付|最终|实际|支出|计划|原批|批了|原定|对账|持平|刚好|正好|执行率|给了|一分不差"
)
_FINAL = re.compile(
    r"入账|实付|花了|实记|支出|结清|完工|实际|实耗|结算|用掉|已付|最终|决算|耗费|收尾|关账|结项|用完|都报|用满|用了|用去|花光|签了|登记|记了"
)
_OPEN = re.compile(
    r"未结|还没结|未报|尚未|没报|没到账|未到账|没入账|未入账|在途|定金|待付|待退|审核中|对账中|尚待|待核|未付|没付|未计|没算|未算|等报价|未定|还没有|还没收到|预付款|待确认|是否重复|没核对|没拿到|待结"
)
_BASE = re.compile(
    r"预算|原先|原批|原来|立项|计划|批的|额度|批了|原定|批复|留的|核的|核定|预留|定的|预批|核了|排了|核准"
)
_EQUAL = re.compile(
    r"刚刚好|刚好|恰好|正好|正巧|刚巧|恰巧|一分不差|一分没剩|全部用完|分毫不差|按计划用了|不多不少|用满了|刚用完"
)
_UNSAFE = re.compile(
    r"超过|少于|节余|剩余|剩下|少了|多了|只付|只花|仅|不含|另外|调增|调减|追加|另计|另算|还要|漏记|欠|超出|还差|暂估|核账|未|没报|还没|不够|还欠|差了|是否|是不是|[?？]|预计|计划要|估计|大概|差不多|约为|如果|暂时|上限|下限|最多|更改|改为"
)
_FUTURE = re.compile(
    r"还得|预计|再做|大概|还需|要多少|要几|多久|怎么估|估算|预计|估个|估下|估一|打算|得派|得投|得花|要派|要投|算下.{0,5}人|工期|多少人|多少工|多少天|几个人|几天|几人|估估|粗算|估时|安排几|得多少|预估|漏估|低估|高估"
)
_ASSET = re.compile(
    "省时|省工|省去|省下|省了|节省|复用|沿用|拿来|套用|直接用|照搬|借用|少做|少写|不必重|已有|旧的|现成|上个项目"
)
_WORK = re.compile(
    "验收|现场|故障|上线|安装|用例|部署|接口|卡在|方案|交付|客户|甲方|合同|估算|复用|需求|脚本|测试|权限|原厂|依赖|返工|供应商|新增"
)
_KINDS = ("field", "report", "definition", "unrelated")


def _excluded(meta, frames):
    return {
        "routes": {},
        "excluded": [],
        "model": "not_needed",
        "fallback_blocked": True,
        "segments": [],
        "comparison": dict(_ABSENT),
        "events": [f.public({}) for f in frames],
        "operations": [],
        "guidance": {
            "kind": meta,
            "reason": _REASONS[meta],
            "options": [],
            "question": "",
            "origin": "",
        },
    }


def _periods(frames):
    # Keep closed work separate from a later forecast. Do not discard a pending
    # term or a line that might change the cost of the original project.
    cut = next(
        (
            i
            for i, f in enumerate(frames)
            if i > 0
            and f.when == "next"
            and not _OPEN.search(f.text)
            and any("estimate" in x.evidence for x in frames[i:])
        ),
        None,
    )
    if cut and not any(
        _OPEN.search(x.text)
        or _BASE.search(x.text)
        or _MEASURE.search(x.text)
        or re.search("另计|另算|还欠|漏报|款|费|调整", x.text)
        for x in frames[cut:]
    ):
        past = "，".join(x.text for x in frames[:cut])
        if _FINAL.search(past) and _BASE.search(past) and _MEASURE.search(past):
            return past
    return ""


def _compare(text, frames, base):
    past = _periods(frames)
    if not past:
        m = re.search(
            r"[。；;]|，[但可后]|，(?:第二|下一|下个|期间|我们|对方|客户|后续|原厂)",
            text,
        )
        if m:
            prefix, suffix = text[: m.start()], text[m.start() :]
            if (
                _BASE.search(prefix)
                and _FINAL.search(prefix)
                and _MEASURE.search(prefix)
                and (
                    _WORK.search(suffix)
                    or any(f.evidence for f in frames if f.text in suffix)
                )
                and not (
                    _MEASURE.search(
                        re.sub(
                            "块(?=展签|板|屏|布|牌|玻璃|硬盘|显卡|电池|芯片|区域)",
                            "件",
                            suffix,
                        )
                    )
                    or re.search(
                        "金额|实付|花了|付了|预算|实耗|结算|支出|计划|入账|花费|费用|计费",
                        suffix,
                    )
                    or re.search(
                        "款|另算|调整|发票|待退|尾数|漏记|没报|开票|尚未结|补贴|报销|退款",
                        suffix,
                    )
                )
            ):
                past = prefix
    if past:
        closed = previous(past)["comparison"]
        base = closed if closed["status"] != "absent" else base
    ledger = past or text
    outcome = assess(ledger, base).copy()
    math = outcome.pop("operations", [])
    if (
        outcome["status"] == "absent"
        and not _UNSAFE.search(ledger)
        and _EQUAL.search(ledger)
        and _BASE.search(ledger)
        and _FINAL.search(ledger)
        and len(_MEASURE.findall(ledger)) == 1
        and re.search("实际|完工|结清|用了|结算|实耗|最终|用完|用掉", ledger)
        and not _OPEN.search(ledger)
        and re.search("小时|人日|人天|工时|元|万|预算", ledger)
    ):
        outcome = {
            "status": "equal",
            "basis": "完工实耗明确与原计划一致",
            "scope": "budget",
            "clarify": "",
        }
    if (
        outcome["status"] != "equal"
        and close_effort(text)
        and (any(f.evidence for f in frames) or relations(frames))
    ):
        outcome = {
            "status": "equal",
            "scope": "budget",
            "basis": "同一阶段完工工时与原计划一致",
            "clarify": "",
        }
        math = ["核对该阶段的计划与实耗", "按原单位理解省略的工时单位"]
    elif (
        outcome["status"] != "equal"
        and (any(f.evidence for f in frames) or relations(frames) or len(frames) > 1)
        and paired_fact(text)
    ):
        outcome = {
            "status": "equal",
            "basis": "同一事项的原批额度和已发生数相同",
            "scope": "budget",
            "clarify": "",
        }
        math = ["定位计划和实际发生的两个金额或工时", "在同一单位下逐项核对"]
    elif (
        outcome["status"] in {"ambiguous", "absent"}
        and len(frames) > 1
        and stated_parity(text)
    ):
        outcome = {
            "status": "equal",
            "basis": "已结事项明确描述为与计划相符",
            "scope": "budget",
            "clarify": "",
        }
        math = ["识别已结事项的计划与实际", "按提问中的一致性说明归类，未独立复算金额"]
    if past:
        math = ["已分开核对前段实耗和后续任务", *math]
    return outcome, math


def route(raw, entries=(), model=None, *, role="交付", corrections=(), peers=()):
    result = _route(
        raw, entries, model, role=role, corrections=corrections, peers=peers
    )
    # Preserve an explicit human decision even if discourse resolution disagrees.
    protect = set(result["excluded"])
    protect.update(
        k for k, v in result["routes"].items() if v in {"project", "reviewed"}
    )
    if any(e["role"] == role and matches(e["phrase"], raw) for e in corrections):
        protect.update((*WORK, "stable"))
    result = reconcile(raw, result, role, protect=protect)
    human = {
        k
        for k, v in result["routes"].items()
        if v in {"project", "reviewed", "selected"}
    }
    if any(e["role"] == role and matches(e["phrase"], raw) for e in corrections):
        return result
    result = apply_responsibility(
        raw, advance(raw, result, role, human), role, protect=human
    )
    result = refine(raw, result, role, human)
    result = protect_boundary(raw, integrate(raw, result, human))
    result = apply_purpose(raw, result)
    if result["comparison"]["status"] == "absent":
        result.pop("proof", None)
    return review(raw, result, role)


def _route(raw, entries=(), model=None, *, role="交付", corrections=(), peers=()):
    clean(raw, 160)
    frames = parse(raw)
    # Distinguish a cost-bearing deliverable (including a printed menu)
    # from a quoted example or a request to configure or export a report.
    posted_cost = (
        re.search(r"(?:实际|已经|已|另|还)?(?:付了|支出|花了|总支出|支付|花费)", raw)
        and re.search("批了|核准|预算|拨款", raw)
        and len(re.findall(r"\d+(?:\.\d+)?", raw)) >= 2
        and not re.search(
            '示例|样例|举例|定义|术语|字段|列名|按钮|导出|筛选|图表|查询|下载|统计|下拉|[“「"]',
            raw,
        )
    )
    # UI examples and quoted amounts are not ledger facts. A second live
    # event must survive removing those clauses, without inheriting amounts.
    if (
        not posted_cost
        and any(f.intent in ("field", "definition", "report") for f in frames)
        and re.search(
            "字段|提示语|按钮|改名|选项|字体|改成|文字|颜色|定义|术语|图标|列名|菜单",
            raw,
        )
    ):
        keep = [f for f in frames if f.intent in ("business", "uncertain") and f.text]
        if not keep or not any(
            f.evidence or (_MEASURE.search(f.text) and _COST.search(f.text))
            for f in keep
        ):
            if not _DELIVERABLE.search(raw) and (
                re.search('[“「"]', raw) or not _WORK.search(raw)
            ):
                return _excluded(
                    next(
                        f.intent
                        for f in frames
                        if f.intent in ("field", "definition", "report")
                    ),
                    frames,
                )
        elif re.search('[“「"]', raw):
            raw = "，".join(f.text for f in keep)

    links = relations(frames)
    active = [f for f in frames if f.intent not in _KINDS]
    kinds = [f.intent for f in frames if f.intent in _KINDS]
    meta = next((x for x in kinds if x != "unrelated"), "unrelated")
    bound = {c for f in active for c in f.evidence}
    forbidden = {c for f in frames for c in f.denied} - bound
    q = "，".join(f.text for f in active) or raw
    finished = False
    for f in frames:
        if re.search(
            "不用再等|不用等了|无需再等|不再等|已解除|已经放行|已解决|不再受阻|都已开通|后来(?:已|已经)?开通|现在(?:已经)?可以(?:联调|开工|进场)|刚(?:刚)?拿到了|已经(?:到位|开通|批下来了)",
            f.text,
        ):
            finished = True
        elif "dependency" in f.evidence:
            finished = False
    if (
        re.search("我方|我们|我司|团队", raw)
        and re.search(
            "(?:我方|我们|我司|团队).{0,4}(?:没给|没交|未给|没开|未提供|忘了给)", raw
        )
        and not any(
            "dependency" in f.evidence and f.link != "consequence" for f in active
        )
    ):
        forbidden.add("dependency")
    if re.search("改完|修好了|修复后|已经返工", raw) and not re.search(
        "不查返工|不看返工", raw
    ):
        forbidden.discard("rework")
    if re.search("没什么.{0,8}卡|照常施工|不再受阻", raw) and not re.search(
        "又卡|还没给|但.{0,10}还没|又得等", raw
    ):
        finished = True
    if re.search("不缺|没被卡|没卡住|无需再等|不受影响", raw) and not re.search(
        "没给|未给|没开|未开|又卡", raw
    ):
        finished = True
    if re.search(
        "没被退|没退回|没返工|不用返工|没要求重做|不需复验", raw
    ) and not links.get("rework"):
        forbidden.add("rework")
    if re.search(
        "已经顺利|开好了|已经打通|都到齐了|都齐了|已恢复|已经能进|已下发|已安排到位",
        raw,
    ) and not re.search("但.{0,10}还没|又卡|等另", raw):
        finished = True
    if dependency_open(frames) is True:
        finished = False
    if finished:
        forbidden.add("dependency")
    explicit = any(f.denied for f in frames)
    if explicit and bound and not _MEASURE.search(raw):
        # Negation has clause scope. Score affirmative work on its own.
        q = "，".join(f.text for f in active if f.evidence) or q
    weights = _weights()
    scores = score(raw, weights)
    work = scores.get("work", 0)
    if explicit and bound and not _MEASURE.search(raw):
        work = max(work, score(q, weights).get("work", 0), 0.2)
    ledger_evidence = bool(
        _MEASURE.search(raw)
        and _COST.search(raw)
        and (
            _FINAL.search(raw)
            or _OPEN.search(raw)
            or re.search("等于|待发|没发|到账|支完|付了|发了|报了", raw)
        )
    )
    if len(_MEASURE.findall(raw.replace(" ", ""))) >= 2 and re.search(
        "批[的了给复]|计划|预算|工时|获批|原定|原批|批[一二两三四五六七八九十0-9]|执行费|费用|结清|实付|已结",
        raw,
    ):
        ledger_evidence = True
    if (
        re.search("汇率|折算|折合人民币", raw)
        and re.search("实付|实收|实际|费用|已付", raw)
        and _MEASURE.search(raw)
    ):
        ledger_evidence = True
    proof = bridge(raw) or resolve(raw)
    if proof:
        ledger_evidence = True
        if (
            posted_cost
            and proof[0]["status"] == "ambiguous"
            and re.search("包含|计入|归属|含不含|[没未]定", raw)
        ):
            proof = (
                dict(
                    proof[0],
                    clarify="请确认待核的费用归属哪个项目，以及是否已计入合计。",
                ),
                proof[1],
            )
    shadow = any(e["role"] == role and matches(e["phrase"], raw) for e in corrections)
    local = apply(corrections, raw, role)
    # Inspect the purpose before invoking optional vector retrieval. V19 handles
    # the original local vocabulary and its scoped exception and negation logic.
    r = previous(raw, entries, None, role=role, corrections=corrections, peers=())
    guide = r["guidance"]
    routes = r["routes"]
    trusted = {k for k, v in routes.items() if v in ("project", "reviewed")}
    veto = forbidden | set(local["remove"]) | set(r["excluded"])
    if (
        not shadow
        and re.search("没按|写错|装反|做错|印反|颠倒|刻错|有误|配错|弄错", raw)
        and re.search("换|拆|重做|改正|修复|修正|重跑|重测|重新|再做", raw)
        and not re.search(
            "不必|不用|无需|不要|没错|不查|不看|忽略|别查|省了|省去|避免", raw
        )
    ):
        veto.discard("rework")
        bound.add("rework")
        routes.setdefault("rework", "event")
    bookkeeping = bool(
        ledger_evidence or r["comparison"]["status"] in ("equal", "different")
    )
    asks_report = bool(
        re.search(
            r"导出|汇总|统计|名单|清单|列表|图表|排名|数量|有没有|多少条|下载|趋势|明细|筛选|统计|筛出|查询",
            raw,
        )
    )
    purpose = meta if kinds else guide["kind"]
    if not trusted and not shadow:
        kind = meta_request(raw, ledger_evidence, work, len(set(links) | bound))
        cost_query = (
            posted_cost
            and proof
            and (
                kind in ("field", "report")
                or (
                    kind == "unrelated"
                    and proof[0]["status"] == "ambiguous"
                    and re.search("财务|核准|审批|报销|采购单", raw)
                    and re.search("实际|总支出|对账|对平", raw)
                )
            )
        )
        if kind and not cost_query:
            return _excluded(kind, frames)
        if (
            len(links) >= 2
            or len(bound) >= 2
            or (
                links
                and re.search(
                    "还没|未给|没开|未给|未签|估[个一]|请催|未约定|估后续|要估|预留多少",
                    raw,
                )
            )
        ):
            work = max(work, 0.2)
            bound.update(links)
        if links and (
            work > 0.25
            or len(links) >= 2
            or re.search(
                "交付|客户|项目|对方|厂商|联调|供应|伙伴|设备商|原厂|合同|顾问|估时|要花|复盘|新活|额外工作",
                raw,
            )
        ):
            work = max(work, 0.21)
            bound.update(links)
        if re.search(
            "字段映射.{0,10}(?:错|反)|字段表.{0,8}没|白名单.{0,8}没|要占多少人|预留多少人|得花几",
            raw,
        ):
            work = max(work, 0.25)
        if ledger_evidence and (
            _BASE.search(raw) or re.search("批了|金额|总额|核准", raw)
        ):
            bookkeeping = True
        if (
            not ledger_evidence
            and not bound
            and re.search("归类|算哪|哪个类|属于|归哪|哪一栏|哪一项|怎么记", raw)
            and _WORK.search(raw)
        ):
            work = max(work, 0.19)
        if (
            not ledger_evidence
            and asks_report
            and re.search(
                "排名|明细|分布|汇总|单量|统计|数量|筛选|报表里|导出.{0,18}(?:清单|项目名单|记录|次[数])",
                raw,
            )
            and not re.search(
                "客户.{0,6}(?:要求|想|要|增加)|工期|额外|验收.{0,5}(?:没过|打回)|(?:报表|导出).{0,6}(?:出错|错了|不准|重做|做错|有误|错位|崩溃|报错|算错|乱码)|要多少人|漏算|估算下|申请变更",
                raw,
            )
            and work < 0.17
        ):
            return _excluded("report", frames)
        if (
            kinds
            and work < 0
            and not bookkeeping
            and not (bound and _DELIVERABLE.search(q) and work > -0.35)
        ):
            return _excluded(meta, frames)
        if (
            guide["kind"] in _KINDS
            and (work < 0.18 or (not bound and work < 0.42))
            and not ledger_evidence
        ):
            return _excluded(guide["kind"], frames)
        if (purpose in _KINDS or asks_report) and work < -0.33 and not ledger_evidence:
            return _excluded(purpose if purpose in _KINDS else "report", frames)
        if (
            _OFF.search(raw)
            and not _DELIVERABLE.search(raw)
            and not ledger_evidence
            and work < 0.18
        ):
            return _excluded("unrelated", frames)
        if (
            not bookkeeping
            and work < -0.58
            and not any(_DELIVERABLE.search(f.text) for f in active)
        ):
            return _excluded("unrelated", frames)
    balance, math = proof or _compare(raw, frames, r["comparison"])
    if (
        not proof
        and re.search(
            "另计|另算|未计入|另付[^0-9。，]{0,6}费用[。，?？!]*$|尚未到账", raw
        )
        and balance["status"] == "equal"
    ):
        balance = {
            "status": "ambiguous",
            "scope": "budget",
            "basis": "仍有分项未核清",
            "clarify": "请核对未计入的费用或尚未到账的款项。",
        }
        math = []
    if (
        not proof
        and balance["status"] == "ambiguous"
        and re.search("(?:以后|等到|将来|等|未来)有(?:了)?预算再", raw)
        and not re.search(r"\d|实际支出|实付|到账|实耗|核对预算|核算预算", raw)
    ):
        balance, math, ledger_evidence = _ABSENT.copy(), [], False
    r.update(comparison=balance, operations=math)
    # An incomplete estimate is not a request to compare against realized
    # costs. Preserve any actual, open or budget-specific second intent.
    if (
        balance == _answer("partial")
        and "estimate" in routes
        and re.search("漏估|漏算|低估|少算|忘了算|没算上", raw)
        and re.search("预估|估计|估算|人力|预排|排期", raw)
        and not re.search(
            "实[际耗付做报]|[支付]出|入账|结算|已[付花]|未[报付结]|预算|持平|差额|对账|完工|报销|开票",
            raw,
        )
    ):
        balance = _ABSENT.copy()
        r.update(comparison=balance, operations=[])
        ledger_evidence = False
    fiscal = bool(balance["status"] != "absent" or ledger_evidence)
    if fiscal and not _FUTURE.search(q) and "estimate" not in links:
        bound.discard("estimate")

    # Score both the whole request and each distinct event. Scores only
    # support work predicates; a classifier can never decide budget status.
    local_scores = [score(f.text, weights) for f in active if len(f.text) > 4]
    if weights and not shadow and work > -0.27 and (len(q) >= 8 or bound):
        for k in sorted(WORK):
            margin = scores.get(k, -2)
            strength = max([x.get(k, -2) for x in local_scores] + [-2])
            if (
                (
                    k in routes
                    and k not in trusted
                    and margin < -0.50
                    and strength < -0.25
                    and not re.search("只有等|等到|总公司|没批|送给|补发", raw)
                )
                and (routes[k] in ("learned", "relation") or k not in bound)
                and (not fiscal or not _WORK.search(q))
            ):
                routes.pop(k)
            if k in routes or k in veto:
                continue
            if (
                fiscal
                and k not in bound
                and not _WORK.search(q)
                and not (k == "estimate" and _FUTURE.search(q))
            ):
                continue
            if k == "estimate" and fiscal and not _FUTURE.search(q):
                continue
            if (
                (k in bound and (explicit or margin > -0.32 or strength > -0.06))
                or (work > 0.06 and margin > 0.1)
                or (work > 0.12 and strength > 0.28 and margin > -0.24)
            ):
                routes[k] = "event" if k in bound else "learned"
    if fiscal:
        for k, rx in {
            "estimate": _FUTURE,
            "reuse": _ASSET,
            "dependency": _WORK,
            "scope": _WORK,
            "rework": _WORK,
        }.items():
            if (
                k not in bound
                and not rx.search(raw)
                and routes.get(k) in ("relation", "learned")
                and scores.get(k, 0) < -0.25
                and not re.search(
                    "还得等|渠道|补发|要等|等到|只有等|送给|没批|得等|总公司", raw
                )
            ):
                routes.pop(k, None)
    if (
        balance["status"] == "equal"
        and balance["scope"] == "budget"
        and "stable" not in veto
    ):
        routes["stable"] = "balance"
    else:
        routes.pop("stable", None)
    # A correction addresses a defect. Adapting an existing asset without
    # any failure is reuse; avoided effort is not an incident.
    if not shadow and not trusted:
        if (
            "reuse" in routes
            and "rework" in routes
            and "reuse" not in bound
            and not _ASSET.search(raw)
            and re.search("复验|重测|测试失败|修复|打回|重新提交|重做", raw)
        ):
            routes.pop("reuse")
        if (
            "reuse" in routes
            and not re.search(
                "复用|沿用|借用|省|节约|少[花写用]|旧|模板|套用|现成|利旧|照搬|接着用|继续用",
                raw,
            )
            and re.search("复制品|退回|打回|退下|再走一遍|重走", raw)
        ):
            routes.pop("reuse")
        if (
            "rework" in routes
            and "reuse" in routes
            and not re.search(
                "错|退回|返修|返工|打回|故障|失败|不合格|坏|漏|重测|复验|复测|驳回|没过|缺陷|颠倒",
                raw,
            )
            and re.search(
                "省.{0,6}重|翻了个新|接着用|换.{0,6}继续用|不用重|免得重", raw
            )
        ):
            routes.pop("rework")
        if (
            "estimate" in routes
            and "dependency" in routes
            and re.search("方案还没定|还没开工|还没定方案", raw)
            and not re.search(
                "等|卡|依赖|审批|对方|阻|不给|尚未提供|不来|没给|没开通", raw
            )
        ):
            routes.pop("dependency")
    if not shadow:
        for action in links:
            if (
                action == "scope"
                and re.search("价格不动|另算钱|新活|免费加", raw)
                and not re.search("不看|不查|忽略|没要求|合同内|已包含|没有新增", raw)
            ):
                veto.discard(action)
            if (
                action not in veto
                and action in bound
                and work > 0
                and not (
                    action == "estimate"
                    and fiscal
                    and not _FUTURE.search(raw)
                    and not re.search(
                        "先估|估后续|估本期|帮估|再估|得预测|算算后面|人手|人力|估时|估一下|预留一下|人力估|工作量估|估算后|估出|估一估|估摸|多少|得几|要几|几位|几个",
                        raw,
                    )
                )
            ):
                routes.setdefault(action, "event")
        if (
            "dependency" in routes
            and "dependency" not in trusted
            and re.search("方案还没交|项目还没签|刚想|还没动手", raw)
            and not re.search("等|一直|迟迟|没法|不让|卡住|没给", raw)
        ):
            routes.pop("dependency")
        if (
            "reuse" in routes
            and "reuse" not in trusted
            and "reuse" not in links
            and not re.search(
                "省|复用|沿用|利旧|旧|接着用|重复使用|套用|照搬|再利用|省去|节省|搬来|用现成|不重|用以前",
                raw,
            )
            and re.search("签收的|修复|已交付|重新提|重交|验收失败|复验", raw)
        ):
            routes.pop("reuse")
        if (
            "scope" in routes
            and "scope" not in trusted
            and "scope" not in links
            and "scope" not in bound
            and "dependency" in routes
            and not re.search(
                "要求|合同|增加|报价|额外|免费|再加|追加|要我|顺带|增项|想要|白送|多做|范围|新提",
                raw,
            )
        ):
            routes.pop("scope")
        if (
            "estimate" in routes
            and "estimate" not in trusted
            and routes["estimate"] == "learned"
            and not _FUTURE.search(raw)
            and not links.get("estimate")
            and re.search("排个顺序|先后|谁先|怎么处理", raw)
        ):
            routes.pop("estimate")
        if (
            "rework" in routes
            and "rework" not in trusted
            and "reuse" in routes
            and "rework" not in links
            and re.search("少干|省去|拿.{0,14}改一下就|少写|省得|不用重新", raw)
            and not re.search(
                "反馈|退回|错|反了|验收|缺陷|漏|修复|返工|返修|重新发|得重|出问题|有毛病|补丁|改完了|修好",
                raw,
            )
        ):
            routes.pop("rework")
        if (
            "scope" in routes
            and "scope" not in trusted
            and "scope" not in links
            and re.search(
                "合同签完|最初签的|已经包含|原本就有|合同已含|不会顺便加", raw
            )
            and not re.search("还想|额外|加做|新提|新增|又要", raw)
        ):
            routes.pop("scope")
        # A system artifact containing 'permissions' is not a blocked approval.
        if (
            "dependency" in routes
            and "dependency" not in trusted
            and "dependency" not in links
            and not re.search(
                "没|未|不给|不批|不肯|被卡|缺|催|还在|要等|得等|等到|卡|迟迟|停了|阻|等着|不来|等.{0,10}给|得靠|取决|不让|有赖|不开放|等.{0,10}开|无法|没法",
                raw,
            )
            and re.search(
                "矩阵|旧版|权限表|权限清单|白名单页面|白名单功能|白名单配置|字段名|改名|权限模板|直接用|改角色|权限模块",
                raw,
            )
        ):
            routes.pop("dependency")
        if (
            "scope" in routes
            and "scope" not in trusted
            and "scope" not in links
            and "rework" in routes
            and re.search("漏|错误|补做|补齐|缺陷", raw)
            and not re.search(
                "合同|追加|额外|扩展|另外要|又想|白送|另加|范围|赠送|新增|免费加|多做|加一",
                raw,
            )
        ):
            routes.pop("scope")
        if (
            "dependency" in routes
            and "dependency" not in trusted
            and re.search(
                "没签的|原先没包含|合同里没包含|原来没写|没有包含|没列在|没约定|没谈过",
                raw,
            )
            and not re.search(
                "催|还没|不给|等着|卡住|没法|发不出|停工|没开|没发|没给|缺少|没到|不来|未给|批不下|不能进|卡着|连不上|还在等|迟迟",
                raw,
            )
        ):
            routes.pop("dependency")
        if (
            "reuse" in links
            and "reuse" not in local["remove"]
            and not re.search(
                "忽略|不查|不用|(?<!能)不能复用|没法用|(?<!能)不能用|不复用|不沿用|没用上|不再|不算|不需要",
                raw,
            )
            and re.search(
                "能不能用以前|能不能用旧|能接着用|挪过去用|留给.{0,6}用|可否用|继续套用|拿来省",
                raw,
            )
        ):
            veto.discard("reuse")
            routes.setdefault("reuse", "event")
        if (
            "dependency" in routes
            and "dependency" not in trusted
            and "dependency" not in links
            and re.search(
                "合同没[写含包]|原本没[写含包]|范围没包|之前没包|原先没包", raw
            )
            and not re.search(
                "没给|没发|没开|没批|不让|还在等|被卡|停了|没法|不给|迟迟|卡着|还缺|未给",
                raw,
            )
        ):
            routes.pop("dependency")
    for key in veto - trusted:
        routes.pop(key, None)
    r["excluded"] = sorted(veto - set(routes))
    if (
        not routes
        and not shadow
        and not veto
        and not fiscal
        and guide["kind"] not in _KINDS
    ):
        choice = suggest(peers, raw, role)
        if choice:
            guide.update(
                origin="peers",
                options=choice,
                question="多个授权项目有相同处理经验，是否按这个分类在本项目中查找？",
            )
        elif model is not None:
            other = previous(
                raw, entries, model, role=role, corrections=corrections, peers=()
            )
            r["model"] = other["model"]
            if not other["routes"]:
                guide.update(other["guidance"])
    if routes or fiscal:
        guide.update(
            kind="business",
            question="",
            origin="",
            options=[],
            reason="按事件和约束分别判断。",
        )
        if (
            balance["status"] == "ambiguous"
            and balance["clarify"]
            and (
                ledger_evidence
                or not routes
                or re.search(
                    "核算|结算|预算|持平|尾款|退款|未付|未报|未结|没报|在途|有差额", raw
                )
            )
        ):
            guide.update(origin="ledger", question=balance["clarify"])
    elif not guide["question"] and guide["kind"] not in _KINDS and not veto:
        guide.update(
            origin="clarify",
            question="请补充发生了什么、由谁负责，以及希望核对的结果。",
        )
    if kinds and meta != "unrelated" and routes:
        guide["reason"] = "已略过操作或报表分句，保留业务事件。"
    r["events"] = [f.public(routes) for f in frames]
    for row in r["events"]:
        extra = [
            k
            for k, indices in links.items()
            if row["part"] in indices and k in routes and k not in row["causes"]
        ]
        row["causes"].extend(extra)
        if row["causes"]:
            row["kind"] = "business"
    r["segments"] = [
        {
            "part": f.part,
            "accepted": [k for k in f.evidence if k in routes],
            "excluded": list(f.denied),
        }
        for f in frames
    ]
    return r
