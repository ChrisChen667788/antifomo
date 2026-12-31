"""Internal, evidence-bound onboarding. No outbound messages, approvals or model calls."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
from math import ceil
from unicodedata import normalize

from enterprise_response import live, observer, strip, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"progress", "receipt"}
# The source projection is server-owned. Raw comparison paragraphs are never
# carried into a record or handoff, even when a paragraph is rejected.
FIELDS = {
    "start": "recipient role expires",
    "cite": "item locator passage quote",
    "interpret": "item impact limit next_step",
    "gap": "item kind question due",
    "reply": "item answer locator",
    "check": "item enough note",
    "ask_again": "item question due",
    "submit": "item",
    "verify": "item verdict note",
    "conflict": "first second question",
    "reconcile": "answer locator",
    "progress": "",
    "rehearse": "anchor excerpt reply boundary",
    "coach": "verdict note",
    "retry": "item note",
    "receive": "commit due",
    "followup": "outcome note locator",
    "correction": "item note locator",
    "receipt": "",
    "withdraw": "reason",
}
MODULES = {
    "scope": "变更范围",
    "estimate": "签认报价",
    "signoff": "交付验收",
    "variance": "成本复盘",
}
QUESTIONS = {
    "销售": {
        "estimate": "哪些价款已经签认？还要找谁确认才能对外报价？",
        "scope": "客户新增的诉求中，哪一部分没有获准免费提供？",
        "signoff": "哪些事项有客户确认，哪些仍不能作为回款依据？",
        "variance": "这次成本变化对下一次谈判有什么影响？哪些数字只能内部看？",
    },
    "售前": {
        "scope": "哪些需求已有可验证的边界？哪条假设还要请客户澄清？",
        "signoff": "哪些验证条件和样本能复现？什么场景未经验证？",
        "estimate": "哪些投入依赖范围假设？哪个环节需要重新估工？",
        "variance": "原估算漏了什么工作？下次验证应该怎么设计？",
    },
    "交付": {
        "signoff": "交付版本、抽样和客户确认如何对应？还应复查哪一项？",
        "scope": "本次实施范围到哪里为止？追加工作应如何登记？",
        "estimate": "哪项投入已经有预算？超过预算应先交给谁判断？",
        "variance": "这次实际成本为什么有差异？下次在哪一步检查？",
    },
    "服务": {
        "signoff": "客户确认的是哪个版本和现象？哪些问题还不能关单？",
        "variance": "有哪些可避免的返修？同类工单的第一步检查是什么？",
        "scope": "哪些诉求属于原服务范围？哪些需要重新确认？",
        "estimate": "哪些处理可沿用当前报价？哪类请求必须转商务？",
    },
}
DRILLS = {
    "销售": ("客户临时要求免费加一项，你会如何回复？", "区分已签条件和待审批让步。"),
    "售前": (
        "客户希望把局部测试结果写成生产保证，你会怎样说明？",
        "说明测试前提，指出仍待核实的环境。",
    ),
    "交付": (
        "项目组想用单条合格结果宣布全部完成，你如何处理？",
        "说明哪批证据有效，哪些仍须核实。",
    ),
    "服务": (
        "客户仍能复现问题，同事建议先关单，你如何回复？",
        "核对版本与复验结果，不能代客户确认。",
    ),
}
KINDS = ("缺材料", "口径不清", "权限不足")
VERDICTS = ("通过", "重查原文", "重写判断")
INVALID = (
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
    IndexError,
    OverflowError,
    RecursionError,
)


def _scope(c):
    return digest(["briefing.1", c["region"], c["space"], c["project"]])


def _seal(s):
    return digest({k: v for k, v in s.items() if k != "_seal"})


def _short(value, limit=220):
    v = text(value, limit)
    ensure(v.isprintable() and v == v.strip())
    return v


def _key(*values):
    keys = ["".join(normalize("NFKC", v).casefold().split()) for v in values]
    ensure(all(any(ch.isalnum() for ch in k) for k in keys))
    ensure(len(set(keys)) == len(keys))
    return digest(keys)


def _trace(c):
    source = c.get("_trace")
    try:
        if not source:
            return None
        items = source["items"]
        ensure(isinstance(items, list) and 1 <= len(items) <= 20)
        rows = []
        for x in items:
            ensure(x["module"] in MODULES)
            rows.append(
                {
                    "id": _short(x["id"], 160),
                    "title": _short(x["title"], 512),
                    "module": x["module"],
                }
            )
        ensure(len({r["id"].casefold() for r in rows}) == len(rows))
        result = {"stamp": _short(source["stamp"], 256), "items": rows}
        if "expires" in source:
            ensure(instant(source["expires"]) > instant(c["now"]))
            result["expires"] = source["expires"]
        return result
    except INVALID:
        return None


def _deadline(c, raw, end, inclusive=False):
    value = instant(raw)
    ensure(instant(c["now"]) < value)
    if end is not None:
        ensure(value <= instant(end) if inclusive else value < instant(end))
    return value.isoformat()


def _eligible(c, source, mentor):
    if not source or mentor not in c["admins"]:
        return []
    editors = [u for u in c["editors"] if u not in c["admins"] and c["_tickets"].get(u)]
    if any(x["module"] == "variance" for x in source["items"]) and "_controllers" in c:
        # No scope expansion via the reply and review forms.
        return [
            u for u in editors if mentor in c["_controllers"] and u in c["_controllers"]
        ]
    return editors


def _active(c, s):
    return bool(
        s.get("phase")
        and s["_scope"] == _scope(c)
        and s.get("_seal") == _seal(s)
        and s["_basis"] == c["basis"]
        and c["actor"] in c["editors"]
        and c["_tickets"].get(c["actor"])
        and s["_mentor"]["by"] in c["admins"]
        and s["_recipient"]["by"] in _eligible(c, s["_source"], s["_mentor"]["by"])
        and live(c, s["_mentor"])
        and live(c, s["_recipient"])
        and instant(s["_at"]) <= instant(c["now"]) < instant(s["expires"])
        and _trace(c) == s["_source"]
    )


def _new(c, s, cmd):
    src = _trace(c)
    who = cmd["recipient"]
    role = cmd["role"]
    ensure(src and not s.get("phase") and cmd["stamp"] == src["stamp"])
    ensure(type(who) is str and who in _eligible(c, src, c["actor"]))
    ensure(role in QUESTIONS)
    expiry = _deadline(c, cmd["expires"], src.get("expires"), True)
    order = list(QUESTIONS[role])
    rows = sorted(src["items"], key=lambda x: order.index(x["module"]))
    s.update(
        _scope=_scope(c),
        _basis=c["basis"],
        _source=src,
        _mentor=observer(c),
        _recipient=observer(c, who),
        cycle=len(s.get("archive", [])) + 1,
        phase="work",
        role=role,
        expires=expiry,
        events=[],
        rows=[{**r, "status": "new", "gaps": [], "reviews": []} for r in rows],
    )


def _row(s, key):
    return next((x for x in s["rows"] if x["id"] == key), None)


def _reject(r, stage):
    prior = r.pop("analysis", None)
    if prior:
        r.setdefault("_rejected", []).append(prior["_key"])
    if stage == "new" and (cite := r.pop("citation", None)):
        r.setdefault("_unsupported", []).append(cite["_key"])
    r["status"] = stage


def _gap(c, s, r, cmd, reader):
    a = cmd["action"]
    entry = {**observer(c)}
    if a in ("gap", "ask_again"):
        ensure(reader)
        if a == "gap":
            ensure(
                r["status"] in ("new", "read", "prepared", "submitted", "verified")
                and cmd["kind"] in KINDS
            )
            kind = cmd["kind"]
            # Existing material may be accurate but incomplete. Preserve it in
            # the previous revision; allow a new verification after the reply.
            r.pop("analysis", None)
            r.pop("citation", None)
            r.pop("submission", None)
        else:
            ensure(r["status"] == "answered")
            before = r["gaps"][-1]
            kind = before["kind"]
            ensure(_key(cmd["question"]) != _key(before["question"]))
            before["decision"] = {**entry, "enough": False}
        due = _deadline(c, cmd["due"], s["expires"])
        r["gaps"].append(
            {**entry, "question": text(cmd["question"]), "kind": kind, "due": due}
        )
        r["status"] = "gap"
    elif a == "reply":
        ensure(not reader and r["status"] == "gap")
        r["gaps"][-1]["reply"] = {
            **entry,
            "answer": text(cmd["answer"]),
            "locator": _short(cmd["locator"]),
        }
        r["status"] = "answered"
    else:
        ensure(reader and r["status"] == "answered" and cmd["enough"] is True)
        r["gaps"][-1]["decision"] = {**entry, "enough": True, "note": text(cmd["note"])}
        r["status"] = "new"


def _item(c, s, r, cmd, reader):
    ensure(s["phase"] == "work" and r and r["status"] != "conflict")
    a = cmd["action"]
    if a in ("gap", "reply", "check", "ask_again"):
        return _gap(c, s, r, cmd, reader)
    if a == "verify":
        verdict = cmd["verdict"]
        ensure(not reader and r["status"] == "submitted" and verdict in VERDICTS)
        r["reviews"].append(
            {
                **observer(c),
                "verdict": verdict,
                "note": text(cmd["note"]),
                "submitted": r.pop("submission"),
            }
        )
        if verdict == "通过":
            r["status"] = "verified"
        else:
            _reject(r, "new" if verdict == "重查原文" else "read")
        return
    ensure(reader)
    if a == "cite":
        ensure(r["status"] == "new")
        locator = _short(cmd["locator"])
        passage = text(cmd["passage"], 4000)
        quote = _short(cmd["quote"], 240)
        ensure(quote in passage and len(quote) >= 2 and _key(quote))
        fp = _key(locator, quote)
        ensure(fp not in r.get("_unsupported", []))
        r["citation"] = {
            **observer(c),
            "locator": locator,
            "quote": quote,
            "_key": fp,
            "_passage": digest(passage),
        }
        r["status"] = "read"
    elif a == "interpret":
        ensure(r["status"] in ("read", "prepared"))
        values = {k: text(cmd[k]) for k in ("impact", "limit", "next_step")}
        fp = _key(*values.values())
        ensure(fp not in r.get("_rejected", []))
        _key(r["citation"]["quote"], *values.values())
        r["analysis"] = {**observer(c), **values, "_key": fp}
        r["status"] = "prepared"
    else:
        ensure(a == "submit" and r["status"] == "prepared")
        r["status"] = "submitted"
        r["submission"] = {
            **observer(c),
            "reference": digest([r["citation"], r["analysis"], s["_seal"]]),
        }


def _conflict(c, s, cmd, reader):
    ensure(s["phase"] == "work")
    if cmd["action"] == "conflict":
        ensure(reader and not s.get("conflict") and cmd["first"] != cmd["second"])
        pair = [cmd["first"], cmd["second"]]
        for ident in pair:
            r = _row(s, ident)
            ensure(r and r["status"] == "verified")
            r["status"] = "conflict"
        s["conflict"] = {**observer(c), "pair": pair, "question": text(cmd["question"])}
    else:
        ensure(not reader and s.get("conflict"))
        record = s.pop("conflict")
        note = {"answer": text(cmd["answer"]), "locator": _short(cmd["locator"])}
        for ident in record["pair"]:
            r = _row(s, ident)
            _reject(r, "read")
            r["resolution"] = note
        s.setdefault("conflicts", []).append(
            {**record, "resolution": {**observer(c), **note}}
        )


def _all(s):
    return all(r["status"] == "verified" for r in s["rows"])


def _practice(c, s, cmd, reader):
    a = cmd["action"]
    ensure(_all(s))
    if a == "rehearse":
        ensure(reader and s["phase"] == "work")
        r = s["rows"][0]
        ensure(r["id"] == cmd["anchor"] and r["citation"]["quote"] == cmd["excerpt"])
        reply, boundary = text(cmd["reply"], 600), text(cmd["boundary"])
        signature = _key(reply, boundary)
        _key(reply, boundary, cmd["excerpt"])
        ensure(signature not in s.get("_rejected", []))
        s["practice"] = {
            **observer(c),
            "anchor": r["id"],
            "excerpt": cmd["excerpt"],
            "reply": reply,
            "boundary": boundary,
            "_key": signature,
        }
        s["phase"] = "review"
    elif a in ("coach", "retry"):
        ensure(not reader and s["phase"] == "review")
        approval = a == "coach" and cmd["verdict"] == "通过"
        if a == "coach":
            ensure(cmd["verdict"] in ("通过", "重写复盘"))
        if a == "retry":
            selected = _row(s, cmd["item"])
            ensure(selected)
            _reject(selected, "new")
        if approval:
            s["phase"] = "ready"
        else:
            s.setdefault("_rejected", []).append(s.pop("practice")["_key"])
            s["phase"] = "work"
        text(cmd["note"])
    elif a == "receive":
        ensure(reader and s["phase"] == "ready")
        due = _deadline(c, cmd["due"], s["expires"])
        s["acceptance"] = {**observer(c), "commit": text(cmd["commit"]), "due": due}
        s["phase"] = "accepted"
    else:
        ensure(reader and s["phase"] == "accepted")
        note, locator = text(cmd["note"]), _short(cmd["locator"])
        if a == "followup":
            ensure(not s.get("followup") and cmd["outcome"] in ("已完成", "已转交"))
            s["followup"] = {
                **observer(c),
                "outcome": cmd["outcome"],
                "note": note,
                "locator": locator,
            }
        else:
            ensure(a == "correction")
            r = _row(s, cmd["item"])
            ensure(r)
            _reject(r, "new")
            s.setdefault("corrections", []).append(
                {
                    **observer(c),
                    "item": r["id"],
                    "locator": locator,
                    "note": note,
                    "previous": s.pop("followup", None),
                }
            )
            del s["acceptance"]
            del s["practice"]
            s["phase"] = "work"


def bridge(c, s):
    """Downstream checks get no excerpts, comments, account IDs or access grants."""
    try:
        if not s or s.get("phase") != "accepted" or not _active(c, s) or not _all(s):
            return None
        if s["acceptance"]["by"] != s["_recipient"]["by"] or not live(
            c, s["acceptance"]
        ):
            return None
        return {
            "stamp": s["_seal"],
            "title": s["role"] + "岗位交接",
            "role": s["role"],
            "count": len(s["rows"]),
        }
    except INVALID:
        return None


def _dispatch(c, s, cmd):
    a = cmd["action"]
    if a == "start":
        return _new(c, s, cmd)
    reader = c["actor"] == s["_recipient"]["by"] and live(c, s["_recipient"])
    if a == "withdraw":
        ensure(reader or c["actor"] in c["admins"])
        archive = s.get("archive", []) + [
            {
                "cycle": s["cycle"],
                "at": c["now"],
                "stamp": s["_seal"],
                "by": c["actor"],
                "reason": text(cmd["reason"]),
            }
        ]
        s.clear()
        s.update(_scope=_scope(c), archive=archive)
        return
    ensure(reader or c["actor"] == s["_mentor"]["by"])
    ensure(_active(c, s) and cmd["stamp"] == s["_seal"])
    if a == "receipt":
        ref = bridge(c, s)
        ensure(ref)
        return {
            "receipt": {
                **ref,
                "expires": s["expires"],
                "at": s["acceptance"]["at"],
                "due": s["acceptance"]["due"],
                "followed": bool(s.get("followup")),
            }
        }
    if a == "progress":
        return {"progress": _progress(c, s)}
    if a in ("conflict", "reconcile"):
        _conflict(c, s, cmd, reader)
    elif a in ("rehearse", "coach", "retry", "receive", "followup", "correction"):
        _practice(c, s, cmd, reader)
    else:
        _item(c, s, _row(s, cmd["item"]), cmd, reader)
    # Raw excerpts and comparison paragraphs must not be copied into the event list.
    s["events"].append(
        {
            **observer(c),
            "action": a,
            "reference": s["_seal"],
            **{
                k: cmd[k]
                for k in ("item", "verdict", "note", "first", "second")
                if k in cmd
            },
        }
    )


def run(ctx, state, cmd):
    try:
        observer(ctx)
        ensure(
            not state
            or (
                state["_scope"] == _scope(ctx)
                and state.get("_seal") == _seal(state)
                and instant(state["_at"]) <= instant(ctx["now"])
            )
        )
        a = cmd["action"]
        fields = {"action", *FIELDS[a].split()}
        if a != "withdraw":
            fields.add("stamp")
        ensure(set(cmd) == fields and (a in READS or not ctx.get("readonly")))
        work = deepcopy(state)
        result = _dispatch(ctx, work, cmd) or {}
        if a not in READS:
            work["_at"] = ctx["now"]
            work["_seal"] = _seal(work)
            state.clear()
            state.update(work)
        return {"action": a, **result}
    except INVALID:
        raise ValueError("invalid_briefing_operation") from None


def _urgency(c, due):
    minutes = ceil((instant(due) - instant(c["now"])).total_seconds() / 60)
    return {
        "due": due,
        "minutes": minutes,
        "urgency": "已到期"
        if minutes <= 0
        else "24 小时内"
        if minutes <= 1440
        else "计划中",
    }


def _progress(c, s):
    counts = Counter(r["status"] for r in s["rows"])
    tasks = []
    reader = s["_recipient"]["by"] == c["actor"]

    def todo(kind, to_reader, due, identifier=None):
        tasks.append(
            {
                "item": identifier,
                "kind": kind,
                "mine": reader == to_reader,
                "responsibility": "接收人" if to_reader else "复核人",
                **_urgency(c, due),
            }
        )

    for r in s["rows"]:
        status = r["status"]
        if status in ("gap", "answered"):
            todo(
                "补充依据" if status == "gap" else "核实答复",
                status == "answered",
                r["gaps"][-1]["due"],
                r["id"],
            )
        elif status in ("new", "read", "prepared", "submitted"):
            todo(
                {
                    "new": "核对原文",
                    "read": "形成判断",
                    "prepared": "送审",
                    "submitted": "复核判断",
                }[status],
                status != "submitted",
                s["expires"],
                r["id"],
            )
    if s.get("conflict"):
        todo("厘清冲突", False, s["expires"])
    if _all(s):
        if s["phase"] != "accepted":
            todo(
                {"work": "完成复盘", "review": "复核复盘", "ready": "确认接收"}[
                    s["phase"]
                ],
                s["phase"] != "review",
                s["expires"],
            )
        elif not s.get("followup"):
            todo("记录执行结果", True, s["acceptance"]["due"])
    tasks.sort(key=lambda t: (instant(t["due"]), not t["mine"]))
    return {
        "at": c["now"],
        "role": s["role"],
        "expires": s["expires"],
        "total": len(s["rows"]),
        "verified": counts["verified"],
        "pending": len(s["rows"]) - counts["verified"],
        "gaps": counts["gap"] + counts["answered"],
        "conflict": counts["conflict"],
        "submitted": counts["submitted"],
        "tasks": tasks,
        "mine": sum(t["mine"] for t in tasks),
        "late": sum(t["minutes"] <= 0 for t in tasks),
    }


def visible(ctx, state):
    observer(ctx)
    s = state
    ensure(not s or (s["_scope"] == _scope(ctx) and s["_seal"] == _seal(s)))
    admin = ctx["actor"] in ctx["admins"]
    if s and instant(s["_at"]) > instant(ctx["now"]):
        return {"phase": "future"}
    if not s.get("phase"):
        source = _trace(ctx) if admin else None
        return {
            "trace": source,
            "eligible": _eligible(ctx, source, ctx["actor"]),
            "archived": len(s.get("archive", [])),
        }
    reader = ctx["actor"] == s["_recipient"]["by"] and live(ctx, s["_recipient"])
    if not _active(ctx, s):
        return {"phase": "stale", "can_withdraw": reader or admin}
    if not reader and ctx["actor"] != s["_mentor"]["by"]:
        return {"phase": "restricted"}
    v = strip({k: val for k, val in s.items() if k != "archive"})
    for r in v["rows"]:
        r["question"] = QUESTIONS[s["role"]][r["module"]]
        r["module_label"] = MODULES[r["module"]]
    drill, boundary = DRILLS[s["role"]]
    return {
        **v,
        "reader": reader,
        "can_withdraw": reader or admin,
        "recipient": s["_recipient"]["by"],
        "mentor": s["_mentor"]["by"],
        "stamp": s["_seal"],
        "progress": _progress(ctx, s),
        "drill": drill,
        "boundary": boundary,
    }


def _suggest(now, end=None, days=2):
    value = now + timedelta(days=days)
    if end and value >= instant(end):
        value = now + (instant(end) - now) / 2
    return value.isoformat()


def _item_forms(add, r, reader, due):
    key, status = r["id"], r["status"]
    if reader:
        if status == "new":
            add("核对原文", "cite", item=key, locator="", passage="", quote="")
        if status in ("read", "prepared"):
            x = r.get("analysis", {})
            add(
                "填写岗位判断" if not x else "调整岗位判断",
                "interpret",
                item=key,
                impact=x.get("impact", ""),
                limit=x.get("limit", ""),
                next_step=x.get("next_step", ""),
            )
        if status == "prepared":
            add("提交本条复核", "submit", item=key)
        if status in ("new", "read", "prepared", "submitted", "verified"):
            add("登记缺口", "gap", item=key, kind=KINDS[0], question="", due=due)
        if status == "answered":
            add("确认已取得依据", "check", item=key, enough=True, note="")
            add("继续追问", "ask_again", item=key, question="", due=due)
    elif status == "gap":
        add("答复缺口", "reply", item=key, answer="", locator="")
    elif status == "submitted":
        add("复核本条", "verify", item=key, verdict=VERDICTS[0], note="")


def examples(ctx, s):
    out = []

    def add(label, action, **params):
        if ctx.get("readonly") and action not in READS:
            return
        if action not in ("start", "withdraw"):
            params["stamp"] = s["stamp"]
        out.append({"label": label, "cmd": {"action": action, **params}})

    now = instant(ctx["now"])
    phase = s.get("phase")
    if not phase:
        src = s["trace"]
        users = s["eligible"]
        if src and users:
            end = now + timedelta(days=7)
            if src.get("expires"):
                end = min(end, instant(src["expires"]))
            add(
                "创建岗位交接",
                "start",
                recipient=users[0],
                role="销售",
                expires=end.isoformat(),
                stamp=src["stamp"],
            )
        return out
    if s.get("can_withdraw"):
        add("撤销交接", "withdraw", reason="")
    if phase in ("future", "stale", "restricted"):
        return out
    reader = s["reader"]
    due = _suggest(now, s["expires"])
    first = s["rows"][0]
    add("生成核实清单", "progress")
    if phase == "work":
        for r in s["rows"]:
            _item_forms(add, r, reader, due)
        verified = [r["id"] for r in s["rows"] if r["status"] == "verified"]
        if not reader and s.get("conflict"):
            add("厘清冲突", "reconcile", answer="", locator="")
        if reader and not s.get("conflict") and len(verified) >= 2:
            add(
                "提出跨条目冲突",
                "conflict",
                first=verified[0],
                second=verified[1],
                question="",
            )
        if reader and _all(s):
            add(
                "提交情境复盘",
                "rehearse",
                anchor=first["id"],
                excerpt="",
                reply="",
                boundary="",
            )
    elif phase == "review" and not reader:
        add("复核情境复盘", "coach", verdict="通过", note="")
        add("指定条目重查", "retry", item=first["id"], note="")
    elif phase == "ready" and reader:
        add("确认接收", "receive", commit="", due=due)
    elif phase == "accepted":
        add("生成交接摘要", "receipt")
        if reader and not s.get("followup"):
            add("登记执行结果", "followup", outcome="已完成", note="", locator="")
        if reader:
            add("发现问题并重查", "correction", item=first["id"], note="", locator="")
    return out
