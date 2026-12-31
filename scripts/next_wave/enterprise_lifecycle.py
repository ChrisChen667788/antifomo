"""Resolve a handover in request order. Never persist subjects or input text."""

import re
from dataclasses import dataclass

from enterprise_frames import ASSET, PARTY, RESOURCE, WRONG, parse
from enterprise_intent_context import _PARTS
from enterprise_purpose import discourse_purpose

LABEL = {
    "scope": "新增范围",
    "dependency": "外部依赖",
    "estimate": "工作量估算",
    "reuse": "成果复用",
    "rework": "返工复验",
}
TOPIC = {
    "scope": re.compile(
        "合同外|范围外|加项|增项|扩项|新增|扩围|追加|增补|变更|免费加|白送|另加|超范围|加需求|要求加|怎么谈|还[得要]谈"
    ),
    "dependency": re.compile(
        "催|依赖|阻塞|卡点|等交|等批|卡在|没给|没交|没发|没开|没批|推动.{0,6}交接"
    ),
    "estimate": re.compile(
        "估算|估工|估计|补估|重估|漏估|人[手力天日月时]|工作量|工期|工时|排人|几个人|多少人"
    ),
    "reuse": re.compile(
        "复用|套用|沿用|接着用|继续用|借用|照搬|利旧|用旧|拿旧|改用以前|旧版|旧模板|旧设计"
    ),
    "rework": re.compile(
        "纠错|修错|返工|返修|修复|复验|复测|重测|打回|退回修改|缺陷|重验|验收失败|还要修"
    ),
}
OWNER = re.compile(PARTY + "|设备商|服务商|网络组|机房")
ACCESS = re.compile(
    r"接口权限|接口文档|测试密钥|测试证书|账号|审批|素材|样图|作业票|编码表|样品|资质|放行|"
    + RESOURCE
)
ASSETS = re.compile(
    ASSET + r"|视频|录像|手册|原型|表单|设计稿|检查表|设计|素材|母版|文案"
)
LABOR = re.compile(
    "排班|排人|人[手力天日月时]|工作量|工期|工时|人数|用工|估算|估工|工日|排期"
)
DEFECT = re.compile(
    WRONG + "|缺陷|返工|返修|重测|复验|复测|漏报|修复|纠错|错表|返场|退回修改"
)
WITHDRAW = re.compile(
    r"撤[回销掉消了]|取消|作废|收回(?:了)?(?:需求|要求|提议)|放弃|不再[提要做加]|不[加做要]了|不需要了|不用[再做加]?了|不必[再做加]?了|不[再用]做了|暂缓|搁置|不提了|叫停"
)
COVERED = re.compile(
    "本[来就].{0,5}(?:合同|约定|报价|范围)|已(?:经)?.{0,4}(?:纳入|包含在|列入|写进|签了补充)|"
    "(?:合同|原单|报价|协议).{0,4}(?:已含|包含了|已经包含|本就含|原本就有)|无需变更|不算增项"
)
DONE_EFFORT = re.compile(
    r"核[完清好定准]|估[完好准]|算[清好完定]|排(?:定|好|妥|完|齐)|定(?:了|好|下|妥)|敲定|确定了|已(?:经)?确定|已确认|已落实|不用再估|已出结果|已定|有数了|不再估"
)
ACCEPTED = re.compile(
    r"(?:复验|复测|验收|回归|重测|验证|复核|再验|测试)(?:也|都|已|已经|最终|顺利|再次|全部|又|均)*(?:通过|合格|过了|完成|完了|成功|没问题)|"
    r"通过了?(?:复测|复验|验收|回归)|验过了|复[验测]了|已(?:经)?[结销]案|已(?:经)?闭环|不必再验|(?:确认|原来是|其实是|属于|才发现是)(?:误报|误判)|无需返工"
)
REPLACE = re.compile(
    r"从[头零](?:开始)?[写画建搭做编设]|重新[做设计制写拍搭画编]|重[拍写制画建]|另起炉灶|弃用|停用|不用旧|不再用|用不了|不适用|不能[复套沿]?用|无法[复套沿]?用|不[复套沿]用"
)
SUPPLIED = re.compile(
    r"(?:已(?:经)?|刚(?:刚|才)?|现在|今天|后来|都|终于|全部).{0,5}"
    r"(?:给了|发了|交了|开了|批了|有了|到了|开好|拿到|收到|发来|补上|交齐|给齐|拿齐|发齐|交付|送达|补齐|提供|到手|获批|开通|恢复|下发|到位|放行|生效|解禁|打通|批准|办好|解锁)|"
    r"(?:到手|到齐|收齐|开好|开通|补齐|给齐|交齐|发来|提供|放行|批下来|恢复|批准|办妥)了|"
    r"无需再?等|不用再?等|不再[等卡]|取消.{0,5}(?:依赖|限制)|不再依赖|不再受阻"
)
BLOCKED = re.compile(
    r"在等|等着|要等|尚未|仍未|还没|还未|仍没|没[交给发开批到办]|未[交给发开批到办]|拿不到|还[得要]等|还[得要]催|还[得要]追|卡在|没法进|不放行|等不到|被卡"
)
REVOKED = re.compile(
    "撤[回销掉了]|收回|失效|过期|关停|冻结|取消授权|封了|作废|被停|关了"
)
FOCUS = re.compile(
    r"只(?:想|需要|用|要|打算)?(?:再|先)?(?:问|查|看|谈|听|关注|考虑|关心|处理|保留|参考|了解|讨论|复盘|请教|找|剩)|仅(?:问|看|查|保留|剩)|改(?:问|查|看)"
)
SKIP = re.compile(
    "不看|不谈|不查|不问|别查|不关心|先放下|不用管|别管|跳过|忽略|先不考虑"
)
HYPOTHETICAL = re.compile(
    r"如果|要是|假如|假设|倘若|只要|一旦|万一|等到|只有|才能|方可|才可|才会|"
    r"或许|可能|估计|预计|承诺|答应|计划|有望|将会|准备|打算|明天|下周|下月|待确认|是否|会不会|能否|会[不会]?吗|了吗|了没|还没|尚未|没有|并未|并非|还未|未曾|并不|没[有撤取放定通完]"
)
REOPEN = re.compile(
    "又|再度|重新|再次|仍|还是|依旧|改口|反悔|恢复|其实|实际|现在|改成|又提|又想|仍想|另[要想一]|还得|还要|还在"
)


@dataclass(frozen=True)
class Update:
    """Empty positions withdraw a route. Otherwise replace its evidence."""

    parts: tuple[int, ...]
    reason: str


def eligible(result, frames):
    return (
        bool(frames)
        and len(frames) == len(result.get("events", ()))
        and (
            result["guidance"]["kind"] in {"business", "uncertain"}
            or (
                result["guidance"]["kind"] == "unrelated"
                and sum(bool(f.evidence) for f in frames) >= 2
                and all(f.intent in {"business", "uncertain"} for f in frames)
            )
        )
        and (
            result["comparison"]["status"] == "absent"
            or bool(result["routes"].keys() & LABEL.keys())
        )
        and (
            bool(result["routes"])
            or discourse_purpose("，".join(f.text for f in frames)) != "skip"
        )
    )


def project(result, frames, protect, changes):
    """Project only effective updates into all public views, preserving ledger decisions."""
    routes = result["routes"]
    locked = set(protect) | {
        k for k, v in routes.items() if v in {"project", "reviewed", "selected"}
    }
    updates = {
        k: d
        for k, d in changes.items()
        if k in LABEL and k not in locked and (d.parts or k in routes)
    }
    if not updates:
        return result
    excluded = set(result["excluded"])
    notes = [
        t
        for t in result.get("transitions", ())
        if not any(t.startswith(LABEL[k]) for k in updates)
    ]
    for k, d in updates.items():
        if d.parts:
            routes.setdefault(k, "event")
        else:
            routes.pop(k, None)
            excluded.add(k)
        notes.append(LABEL[k] + d.reason)
    result["excluded"] = sorted(excluded - routes.keys())
    result["transitions"] = notes
    segments = []
    for f, row in zip(frames, result["events"]):
        causes = (set(row["causes"]) & routes.keys()) - updates.keys()
        causes.update(k for k, d in updates.items() if f.part in d.parts)
        row["causes"] = sorted(causes)
        if causes:
            row["kind"] = "business"
        if "dependency" in updates and "dependency" in causes:
            if row["link"] != "consequence":
                row.update(actor="external", link="condition", object="access")
        elif len(causes) == 1 and causes & updates.keys():
            row["object"] = {
                "scope": "terms",
                "reuse": "asset",
                "rework": "acceptance",
                "estimate": "labor",
            }[next(iter(causes))]
        segments.append(
            {
                "part": f.part,
                "accepted": row["causes"],
                "excluded": sorted(set(f.denied) - causes),
            }
        )
    result["segments"] = segments
    if result["guidance"]["origin"] != "ledger":
        result["guidance"].update(
            kind="business",
            origin="",
            options=[],
            question="",
            reason="按最新确认的事项查找复盘。"
            if routes
            else "此前事项已排除，当前没有其他复盘请求。",
        )
    return result


def _focus_part(raw):
    # The shared splitter discards a few exclusivity markers. Recover their
    # position without joining quoted examples back into the evidence.
    start = part = focus = 0
    for match in _PARTS.finditer(raw):
        if not match["cut"]:
            continue
        if raw[start : match.start()].strip():
            part += 1
        if FOCUS.fullmatch(match["cut"]):
            focus = part + 1
        start = match.end()
    return focus


def topics(q):
    return {k for k, pattern in TOPIC.items() if pattern.search(q)}


def _closed(q, seen, previous):
    closed = {}
    asset = ASSETS.search(q) or re.search("旧|老版|原有|现成|复用|沿用|借用", q)
    access = ACCESS.search(q)
    if (
        "estimate" in seen
        and LABOR.search(q)
        and DONE_EFFORT.search(q)
        and not re.search(
            "多少|几[天人个]|实耗|实付|之前|拟定|待定|未定|尚未|还没|没有确定|未确定", q
        )
    ):
        closed["estimate"] = "已确定，移除原估算请求。"
    if (
        "rework" in seen
        and ACCEPTED.search(q)
        and not re.search("怎么|如何|要不要|能不能|待复|要复", q)
    ):
        closed["rework"] = "已通过复核或无需处理。"
    if (
        "reuse" in seen
        and (REPLACE.search(q) or WITHDRAW.search(q))
        and (asset or ("reuse" in previous and not access and not topics(q)))
        and not re.search(
            "省|免|避免|不用重|能不能|无需重|不必重|不从|没从|不用从|没必要|不必再?从|不需要再?从|无需再?从",
            q,
        )
    ):
        closed["reuse"] = "已放弃原成果，移除复用请求。"
    if (
        "scope" in seen
        and (COVERED.search(q) or WITHDRAW.search(q))
        and (
            re.search(
                "加项|增项|扩项|需求|要求|功能|变更|追加|提议|不[加做]了|不用加",
                q,
            )
            or not (access or LABOR.search(q) or DEFECT.search(q) or "reuse" in closed)
        )
        and not re.search(
            "收回.{0,6}(?:账号|权限|证书)|撤销授权|取消审批|取消复验|取消验收", q
        )
    ):
        closed["scope"] = "已撤回或确认在约定内。"
    if (
        "dependency" in seen
        and SUPPLIED.search(q)
        and not (BLOCKED.search(q) or REVOKED.search(q))
        and (
            access
            or "dependency" in previous
            or re.search("不用再?等|不再受阻|无需再?等", q)
        )
    ):
        closed["dependency"] = "前置条件已满足或解除。"
    return closed


def _open(q, seen, current):
    explicit = topics(q)
    if "scope" in seen and re.search(
        "要[再加]|还是[得要]加|恢复.{0,6}(?:需求|要求)|再提|又提|坚持要", q
    ):
        explicit.add("scope")
    if (
        "dependency" in seen
        and REVOKED.search(q)
        and (
            ACCESS.search(q)
            or (not explicit and not re.search("需求|要求|功能|加项|客户撤|甲方撤", q))
        )
    ):
        explicit.add("dependency")
    if "rework" in seen and re.search(
        "仍有错|又错|仍要修|复发|又被退|没通过|没过|还得修", q
    ):
        explicit.add("rework")
    if "estimate" in seen and re.search("还要估|还得估|再估|估计作废|原估失效", q):
        explicit.add("estimate")
    if "reuse" in seen and re.search("改用|还是用|继续套|恢复使用", q):
        explicit.add("reuse")
    if REOPEN.search(q) or re.search(
        "补估|复盘|求助|怎么|请教|如何|还想|想借用|要求|想加", q
    ):
        return explicit - set(current.denied)
    return set(current.evidence) & explicit


def advance(raw, result, role, protect=()):
    """Chronological updates to previously identified business intents."""
    frames = parse(raw)
    if not eligible(result, frames):
        return result
    body = "，".join(f.text for f in frames)
    routes = set(result["routes"])
    seen, previous, changes = set(), set(), {}
    focus = _focus_part(raw)
    gates = set()
    for f, row in zip(frames, result["events"]):
        q = f.text
        if not q or f.intent == "definition":
            continue
        if FOCUS.search(q):
            focus = max(focus, f.part)
        hints = topics(q) | set(f.evidence) | set(row["causes"])
        item, owner = ACCESS.search(q), OWNER.search(q)
        if item and (BLOCKED.search(q) or "才能" in q or "方可" in q):
            gates.add((owner[0] if owner else "", item[0]))
        if SKIP.search(q):
            for k in topics(q) & routes:
                changes[k] = Update((), "已从本次查询中排除。")
        elif not HYPOTHETICAL.search(q):
            closed = _closed(q, seen | hints, previous)
            if "dependency" in closed:
                matches = {
                    g
                    for g in gates
                    if (not owner or not g[0] or g[0] == owner[0])
                    and (not item or g[1] == item[0])
                }
                if len(matches) == 1 or re.search("都|全", q):
                    gates -= matches
                if gates and not re.search("无需再?等|不用再?等", q):
                    closed.pop("dependency")
            for k, reason in closed.items():
                if k in routes or k in seen:
                    changes[k] = Update((), reason)
            for k in _open(q, seen, f) - closed.keys():
                if k in changes or (
                    k in result["excluded"]
                    and (
                        (
                            k in seen
                            and REOPEN.search(q)
                            and k in f.evidence
                            and not re.search("实际|支出|实付|用了|结算|报销", q)
                        )
                        or (
                            k == "reuse"
                            and "reuse" in f.evidence
                            and re.search("想借用|想复用|想沿用|想套用", q)
                        )
                    )
                ):
                    changes[k] = Update((f.part,), "有新的明确请求，按后续表述处理。")
        elif (
            "scope" in seen
            and WITHDRAW.search(q)
            and "scope" not in routes
            and "scope" not in changes
            and not re.search("已撤|已取消", q)
        ):
            parts = tuple(p.part for p in frames[: f.part - 1] if "scope" in p.evidence)
            if parts:
                changes["scope"] = Update(parts, "尚未确认撤回，保留原请求。")
        # A new unmet prerequisite can be negative in form ("尚未提供")
        # while still being a positive statement of an outstanding dependency.
        if (
            "dependency" in changes
            and "dependency" in hints
            and item
            and BLOCKED.search(q)
            and not SKIP.search(q)
            and "dependency" not in f.denied
            and (owner or "dependency" in row["causes"])
        ):
            changes["dependency"] = Update((f.part,), "仍有前置条件未满足。")
        previous = hints
        seen.update(hints)

    # Re-estimating missed labor and replacing a prior artifact are not,
    # by themselves, proof of a defect in delivered work.
    if (
        "rework" in routes
        and not DEFECT.search(body)
        and (
            ("estimate" in routes and re.search("漏算|漏估|漏排|重新估|补估", body))
            or ("reuse" in changes and REPLACE.search(body))
        )
        and not re.search("重做|重跑|有误|修好|改正|退回|回炉|整改|修正", body)
    ):
        changes["rework"] = Update((), "缺少已交付成果出错的依据。")

    if (
        "dependency" in routes
        and "scope" in seen
        and re.search("(?:还没|尚未|并未|没有|还未)(?:撤|取|放弃)", body)
        and not re.search(
            "卡住|等批|等交|联调|阻塞|还得等|未提供|没给|未给|没交|没发|没开|没批|未批|权限|账号|授权|证书|进不了|催",
            body,
        )
    ):
        changes["dependency"] = Update((), "未撤回的请求本身不构成阻塞。")

    if focus and focus <= len(frames):
        target = set()
        for f in frames[focus - 1 :]:
            if not SKIP.search(f.text) and f.intent != "definition":
                target.update(topics(f.text) - set(f.denied))
        if target & (routes | changes.keys()):
            for k in (routes | changes.keys()) - target:
                if k in LABEL and (k not in changes or changes[k].parts):
                    changes[k] = Update((), "不在这次指定的查询范围内。")
    return project(result, frames, protect, changes)
