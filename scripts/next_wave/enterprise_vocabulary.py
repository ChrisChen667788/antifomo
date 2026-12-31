"""Local, reviewed project expressions. Never store a lookup or send a question."""

import re
from collections import Counter
from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_library import clean
from enterprise_response import live, observer, strip
from forecast_io import ensure, instant
from guarded import digest

CAUSES = {
    "scope": "超范围或免费追加",
    "rework": "缺陷返工与复测",
    "dependency": "外部依赖与等待",
    "estimate": "人天或工作量估算",
    "reuse": "资产复用与省工",
    "stable": "预算持平",
}
PURPOSES = ("检索与释义", "仅释义")
ORIGINS = ("团队口语", "漏查", "错查")
REPORTS = ("误收", "含义已改变", "表述有歧义")
READS = {"inspect", "evaluate", "conflicts"}
FIELDS = "cause gloss purpose origin observed reviewer begins expires"
SCHEMA = {
    "propose": "term " + FIELDS,
    "revise": "id " + FIELDS,
    "sample": "id pattern expected",
    "discard": "id sample",
    "check": "id",
    "submit": "id stamp",
    "decide": "id stamp approve note",
    "cancel": "id reason",
    "withdraw": "id reason",
    "disable": "id reason",
    "lift": "id reason",
    "report": "id issue",
    "inspect": "text",
    "evaluate": "",
    "conflicts": "term",
    "reset": "reason",
    "archive": "id stamp reason",
}
# Keep the positive question 有没有 separate from the explicit exclusion 没有.
CUT = re.compile(
    r"[，,。；;！？!?\n]|(?:不过|但是?|只看|而是|改查|改看|只查)|\b(?:but|instead)\b"
)
NEG = re.compile(
    r"不(?:是|要|用|看|查|找|算|含|包括|属于|涉及|考虑|需要|想|再|收|显示|推荐|存在|必|应|计|选择|做|谈|带|检索|搜索|纳入)"
    r"|别(?:看|查|找|算|提|给|把|推荐|加|再|搜)|排除|剔除|去掉|忽略|无需|无须|未(?:有|发生|出现|涉及|做|曾|用)"
    r"|没(?:有|做|出现|遇到|发生)|除了|\b(?:not|no|without|exclude|excluding|omit|skip|never|don['’]t)\b"
)
SUFFIX = re.compile(
    r"\s*(?:也|则)?(?:不(?:用|要|查|看|考虑|算|在内)|请?排除|先?忽略|先?跳过|除外|excluded\b)"
)
QUESTION = re.compile(
    r"什么|如何|有没有|想查|帮我|请问|为什么|怎么|哪些|哪种|^哪|吗$|^(?:what|how|where|any|show|find)\b"
)
BANNED = (
    set(CAUSES)
    | set(CAUSES.values())
    | {
        "项目",
        "案例",
        "复盘",
        "经验",
        "客户",
        "以前",
        "预算",
        "查找",
        "记录",
        "返工",
        "复测",
        "工时",
        "模板",
        "scope creep",
        "预算持平",
        "第三方依赖",
    }
)
DEFAULTS = (("有没有{词}的记录", True), ("别看{词}的情况", False))
LIMIT = 40
ARCHIVABLE = {"stale", "expired", "withdrawn"}


def _norm(value):
    return " ".join(normalize("NFKC", value).casefold().split())


def _positions(term, text):
    left = r"(?<![a-z0-9])" if term[0].isascii() and term[0].isalnum() else ""
    right = r"(?![a-z0-9])" if term[-1].isascii() and term[-1].isalnum() else ""
    return re.finditer(left + re.escape(term) + right, text)


def _negative(prefix):
    # The last unambiguous turn or punctuation already bounds this prefix.
    return NEG.search(prefix.replace("有没有", "").replace("是否有", ""))


def matches(term, text):
    """A later affirmative use can stand even if an earlier clause rejected the term."""
    if (
        not isinstance(term, str)
        or not isinstance(text, str)
        or not (key := _norm(term))
    ):
        return False
    for raw in CUT.split(normalize("NFKC", text).casefold()):
        part = _norm(raw)
        for found in _positions(key, part):
            if not _negative(part[: found.start()]) and not SUFFIX.match(
                part[found.end() :]
            ):
                return True
    return False


def _valid_term(value):
    norm = _norm(clean(value, 52))
    ensure(2 <= len(norm) <= 40 and len([x for x in norm if x.isalpha()]) >= 2)
    ensure(not norm.isascii() or len(norm) >= 3)
    ensure(norm not in BANNED and not QUESTION.search(norm) and not NEG.search(norm))
    ensure(all(x.isalnum() or x in " -·" for x in norm))
    ensure(norm[0].isalnum() and norm[-1].isalnum() and matches(norm, norm))
    return norm


def _holds(c, observer_record):
    return c["actor"] == observer_record["by"] and live(c, observer_record)


def _conflicts(c, s, key):
    result = []
    for row in s.get("rows", {}).values():
        other = row["term"]
        if any(_positions(other, key)) or any(_positions(key, other)):
            if (
                c["actor"] not in c["admins"]
                and not _holds(c, row["author"])
                and not _holds(c, row["assigned"])
                and _phase(c, row) != "active"
            ):
                result.append({"type": "已保留", "term": "项目内已有近似用语"})
                continue
            result.append(
                {
                    "id": row["id"],
                    "term": other,
                    "type": "重复" if key == other else "相互包含",
                }
            )
    return result


def _partition(c):
    return digest(["vocabulary.1", c["region"], c["space"], c["project"]])


def _clock(c, s):
    return not s or instant(s["updated"]) <= instant(c["now"])


def _available(c, s):
    return bool(
        s
        and s["partition"] == _partition(c)
        and s["basis"] == c["basis"]
        and c["actor"] in c["editors"]
        and c["_tickets"].get(c["actor"])
        and _clock(c, s)
    )


def _valid_pair(c, r):
    return (
        live(c, r["author"])
        and live(c, r["assigned"])
        and r["author"]["by"] != r["assigned"]["by"]
        and any(x["by"] in c["admins"] for x in (r["author"], r["assigned"]))
    )


def _draft(r):
    return digest(
        {
            k: v
            for k, v in r.items()
            if k not in {"phase", "history", "check", "submission", "decision"}
        }
    )


def _review(r):
    return digest([_draft(r), r["check"], r["submission"]])


def _phase(c, r):
    phase = r["phase"]
    if phase in ("withdrawn", "disabled", "reported"):
        return phase
    if not _valid_pair(c, r):
        return "stale"
    now = instant(c["now"])
    if instant(r["expires"]) <= now:
        return "expired"
    if phase != "approved":
        return phase
    decision = r["decision"]
    if not (
        live(c, decision)
        and decision["by"] == r["assigned"]["by"]
        and decision["stamp"] == _review(r)
        and live(c, r["submission"])
        and r["submission"]["by"] == r["author"]["by"]
        and instant(r["author"]["at"])
        <= instant(r["submission"]["at"])
        <= instant(decision["at"])
        <= now
    ):
        return "stale"
    return "scheduled" if r["begins"] and now < instant(r["begins"]) else "active"


def _terms(c, s, candidate=None):
    if not _available(c, s):
        return []
    scope = digest([s["partition"], s["basis"], s["cycle"]])
    result = []
    for _, row in sorted(s["rows"].items()):
        if row["purpose"] != PURPOSES[0] or row["scope"] != scope:
            continue
        state = _phase(c, row)
        if candidate is None:
            if state == "active":
                result.append(row)
        elif candidate["purpose"] == PURPOSES[0] and state in ("active", "scheduled"):
            # A scheduled word can collide with a newer entry before either goes live.
            start = max(
                instant(row["begins"] or c["now"]),
                instant(candidate["begins"] or c["now"]),
            )
            if start < min(instant(row["expires"]), instant(candidate["expires"])):
                result.append(row)
    return result


def bridge(c, s):
    entries = _terms(c, s)
    if not entries:
        return None
    return {
        "stamp": digest(
            [s["partition"], s["basis"], s["cycle"], [r["decision"] for r in entries]]
        ),
        "entries": [{"term": r["term"], "cause": r["cause"]} for r in entries],
    }


def _cases(r):
    yield from DEFAULTS
    for x in r["samples"].values():
        yield x["pattern"], x["expected"]


def _evaluate(c, s, candidate=None):
    # Replay both directions. A new word must not pollute another term's examples.
    rows = _terms(c, s, candidate)
    if candidate:
        rows.append(candidate)
    total = 0
    errors = []
    for row in rows:
        for i, (pattern, expected) in enumerate(_cases(row), 1):
            text = pattern.replace("{词}", row["term"])
            predicted = [other["id"] for other in rows if matches(other["term"], text)]
            total += 1
            if predicted != ([row["id"]] if expected else []):
                errors.append(
                    {
                        "id": row["id"],
                        "example": i,
                        "expected": expected,
                        "found": predicted,
                    }
                )
    return {"total": total, "errors": errors, "passed": total - len(errors)}


def _context(c, s, r):
    return digest([_draft(r), [x["decision"] for x in _terms(c, s, r)]])


def _check_valid(c, s, r):
    result = r.get("check")
    return bool(
        result and not result["errors"] and result["context"] == _context(c, s, r)
    )


def _new(c, s, cmd, author, old=None):
    assigned = cmd["reviewer"]
    ensure(assigned in c["editors"] and assigned != c["actor"])
    ensure(c["actor"] in c["admins"] or assigned in c["admins"])
    ensure(
        cmd["purpose"] in PURPOSES
        and cmd["origin"] in ORIGINS
        and cmd["cause"] in CAUSES
    )
    other = cmd["observed"]
    ensure(
        (other in CAUSES and other != cmd["cause"])
        if cmd["origin"] == "错查"
        else other == ""
    )
    now = instant(c["now"])
    expiry = instant(cmd["expires"])
    ensure(now < expiry <= now + timedelta(days=365))
    if cmd["begins"] != "":
        ensure(now <= instant(cmd["begins"]) < expiry)
    if old:
        key, term = old["id"], old["term"]
    else:
        term = _valid_term(cmd["term"])
        ensure(not _conflicts(c, s, term) and len(s["rows"]) < LIMIT)
        key = "term-" + str(s["next"])
        s["next"] += 1
    # A replacement reviewer must not inherit old notes, examples or approvals.
    carry = (
        old
        and _valid_pair(c, old)
        and _holds(c, old["author"])
        and assigned == old["assigned"]["by"]
    )
    r = {
        "id": key,
        "term": term,
        "cause": cmd["cause"],
        "purpose": cmd["purpose"],
        "origin": cmd["origin"],
        "observed": other,
        "gloss": clean(cmd["gloss"], 160),
        "begins": cmd["begins"],
        "expires": cmd["expires"],
        "phase": "draft",
        "author": author,
        "assigned": observer(c, assigned),
        "revision": old["revision"] + 1 if old else 1,
        "samples": old["samples"] if carry else {},
        "next": old["next"] if old else 1,
        "history": old["history"] if carry else [],
        "scope": digest([s["partition"], s["basis"], s["cycle"]]),
    }
    if old:
        _log(r, author, "revise", "修订前口径", old)
    s["rows"][key] = r
    return {"id": key}


def _log(r, actor, action, reason, old=None):
    before = old or r
    r["history"].append(
        {
            "by": actor["by"],
            "at": actor["at"],
            "action": action,
            "reason": clean(reason, 200),
            "revision": before["revision"],
            "cause": before["cause"],
            "purpose": before["purpose"],
        }
    )


def _sample(r, cmd):
    if cmd["action"] == "discard":
        ensure(cmd["sample"] in r["samples"])
        del r["samples"][cmd["sample"]]
    else:
        pattern = clean(cmd["pattern"], 100)
        ensure(type(cmd["expected"]) is bool and len(r["samples"]) < 6)
        ensure(
            pattern.count("{词}") == 1
            and len(pattern) > 3
            and r["term"] not in _norm(pattern)
        )
        ensure(all(_norm(pattern) != _norm(p) for p, _ in _cases(r)))
        key = "case-" + str(r["next"])
        r["next"] += 1
        r["samples"][key] = {"pattern": pattern, "expected": cmd["expected"]}
    r.pop("check", None)
    r["revision"] += 1


def _dispatch(c, s, cmd, actor):
    op = cmd["action"]
    admin = c["actor"] in c["admins"]
    if op == "reset":
        ensure(admin and s and s["basis"] != c["basis"])
        s["archives"].append(
            {
                "cycle": s["cycle"],
                "count": len(s["rows"]),
                "at": c["now"],
                "reason": clean(cmd["reason"], 200),
            }
        )
        s.update(basis=c["basis"], cycle=s["cycle"] + 1, rows={}, retired=[])
        return
    ensure(not s or _available(c, s))
    if op == "conflicts":
        return {"conflicts": _conflicts(c, s, _valid_term(cmd["term"]))}
    if op == "inspect":
        text = clean(cmd["text"], 400)
        hits, excluded = [], []
        for row in _terms(c, s):
            term = row["term"]
            if matches(term, text):
                hits.append({"term": term, "cause": row["cause"]})
            elif any(_positions(term, _norm(text))):
                excluded.append(term)
        return {"hits": hits, "excluded": excluded}
    if op == "evaluate":
        return {"evaluation": _evaluate(c, s)}
    if op == "propose":
        if not s:
            s.update(
                partition=_partition(c),
                basis=c["basis"],
                cycle=1,
                next=1,
                rows={},
                archives=[],
            )
        return _new(c, s, cmd, actor)
    r = s["rows"][cmd["id"]]
    state = _phase(c, r)
    owner = _holds(c, r["author"])
    if op == "archive":
        ensure(admin and state in ARCHIVABLE and cmd["stamp"] == digest(r))
        summary = {
            "id": r["id"],
            "revision": r["revision"],
            "at": c["now"],
            "by": actor["by"],
            "phase": state,
            "reference": digest(r),
            "reason": clean(cmd["reason"], 200),
        }
        s["retired"] = [*s.get("retired", []), summary][-100:]
        del s["rows"][r["id"]]
        return {"archived": summary["id"]}
    if op == "disable":
        ensure(admin and state != "disabled")
        _log(r, actor, op, cmd["reason"])
        r["phase"] = "disabled"
        return
    if op == "lift":
        ensure(admin and state == "disabled")
        _log(r, actor, op, cmd["reason"])
        r["phase"] = "withdrawn"
        return
    ensure(state != "disabled")
    if op == "withdraw":
        ensure((admin or owner) and state not in {"withdrawn", "reported"})
        _log(r, actor, op, cmd["reason"])
        r["phase"] = "withdrawn"
        return
    if op == "report":
        ensure(state == "active" and cmd["issue"] in REPORTS)
        _log(r, actor, op, cmd["issue"])
        r["phase"] = "reported"
        return
    if op == "revise":
        ensure((owner or (admin and not _valid_pair(c, r))) and state != "review")
        return _new(c, s, cmd, actor, r)
    if op == "cancel":
        ensure(owner and state == "review")
        _log(r, actor, op, cmd["reason"])
        r["phase"] = "draft"
        r.pop("submission")
        r.pop("check")
        r["revision"] += 1
        return
    if op == "decide":
        ensure(state == "review" and c["actor"] == r["assigned"]["by"])
        ensure(cmd["stamp"] == _review(r) and type(cmd["approve"]) is bool)
        ensure(not cmd["approve"] or _check_valid(c, s, r))
        _log(r, actor, "approve" if cmd["approve"] else "reject", cmd["note"])
        r["phase"] = "approved" if cmd["approve"] else "returned"
        if cmd["approve"]:
            r["decision"] = dict(actor, stamp=cmd["stamp"])
        return
    ensure(owner and state == "draft")
    if op in ("sample", "discard"):
        _sample(r, cmd)
    elif op == "check":
        evaluation = _evaluate(c, s, r)
        r["check"] = {**evaluation, "context": _context(c, s, r), "at": c["now"]}
        return {"evaluation": evaluation}
    else:
        ensure(
            op == "submit"
            and r["samples"]
            and _check_valid(c, s, r)
            and cmd["stamp"] == digest(r["check"])
        )
        r.update(phase="review", submission=actor)


def run(c, s, cmd):
    try:
        actor = observer(c)
        action = cmd["action"]
        ensure(action in SCHEMA and set(cmd) == {"action", *SCHEMA[action].split()})
        ensure(action in READS or not c.get("readonly"))
        ensure(not s or s["partition"] == _partition(c))
        ensure(_clock(c, s))
        work = deepcopy(s)
        result = _dispatch(c, work, cmd, actor)
        if action not in READS:
            work["updated"] = c["now"]
            s.clear()
            s.update(work)
        return {"action": action, **(result or {})}
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        IndexError,
        RecursionError,
    ):
        raise ValueError("invalid_vocabulary_operation") from None


def visible(c, s):
    observer(c)
    ensure(not s or s["partition"] == _partition(c))
    admin = c["actor"] in c["admins"]
    status = (
        "rollback"
        if not _clock(c, s)
        else "stale"
        if s and s["basis"] != c["basis"]
        else "open"
    )
    rows = []
    if status == "open":
        for r in s.get("rows", {}).values():
            phase = _phase(c, r)
            owner = _holds(c, r["author"])
            reviewer = _holds(c, r["assigned"])
            if admin or owner or reviewer:
                item = strip(r)
                item.pop("scope")
                if admin and phase in ARCHIVABLE:
                    item["retirement"] = digest(r)
                if not owner and not reviewer:
                    # A manager can retire an orphan without opening its private notes.
                    item.update(samples={}, history=[])
                    item.pop("check", None)
                for key in ("submission", "decision"):
                    item.pop(key, None)
                item.update(
                    owner=owner,
                    reviewer=reviewer,
                    takeover=admin and not _valid_pair(c, r),
                )
                if phase in ("draft", "review"):
                    item["fresh"] = _check_valid(c, s, r)
                    if phase == "review":
                        item["stamp"] = _review(r)
                    elif item.get("check"):
                        item["stamp"] = digest(r["check"])
            elif phase == "active":
                item = {
                    k: r[k]
                    for k in ("id", "term", "cause", "purpose", "gloss", "expires")
                }
            else:
                continue
            rows.append({**item, "phase": phase})
    ref = bridge(c, s)
    return {
        "status": status,
        "rows": rows,
        "cycle": s.get("cycle", 1),
        "retired": deepcopy(s.get("retired", [])) if admin else [],
        "archives": deepcopy(s.get("archives", [])) if admin else [],
        "counts": dict(Counter(x["phase"] for x in rows)),
        "enabled": len(ref["entries"]) if ref else 0,
        "full": len(s.get("rows", {})) >= LIMIT,
        "causes": CAUSES.copy(),
        "purposes": list(PURPOSES),
        "origins": list(ORIGINS),
        "reports": list(REPORTS),
    }


def examples(c, s):
    admin = c["actor"] in c["admins"]
    choices = []

    def add(label, action, **kw):
        if action in READS or not c.get("readonly"):
            choices.append({"label": label, "cmd": {"action": action, **kw}})

    if s["status"] != "open":
        if s["status"] == "stale" and admin:
            add("重建项目词表", "reset", reason="")
        return choices
    peers = [x for x in c["editors"] if x != c["actor"] and (admin or x in c["admins"])]
    future = (instant(c["now"]) + timedelta(days=90)).isoformat()
    if peers and not s["full"]:
        add(
            "提议项目术语",
            "propose",
            term="",
            gloss="",
            origin=ORIGINS[0],
            cause="rework",
            observed="",
            purpose=PURPOSES[0],
            reviewer=peers[0],
            begins="",
            expires=future,
        )
    add("检查重名", "conflicts", term="")
    if s["enabled"]:
        add("试查术语", "inspect", text="")
        add("回放生效词表", "evaluate")
    for row in s["rows"]:
        key, phase = row["id"], row["phase"]
        if admin and row.get("retirement"):
            add("归档并释放名额", "archive", id=key, stamp=row["retirement"], reason="")
        if phase == "disabled":
            if admin:
                add("解除禁用", "lift", id=key, reason="")
            continue
        if phase == "active":
            add("反馈有误", "report", id=key, issue=REPORTS[0])
        if phase == "draft" and row.get("owner"):
            if len(row["samples"]) < 6:
                add(
                    "添加回放样句",
                    "sample",
                    id=key,
                    pattern="请找{词}相关经验",
                    expected=True,
                )
            for k in row["samples"]:
                add("移除样句", "discard", id=key, sample=k)
            add("检查组合影响", "check", id=key)
            if row["fresh"] and row["samples"]:
                add("提交复核", "submit", id=key, stamp=row["stamp"])
        if phase == "review":
            if row.get("owner"):
                add("撤销送审", "cancel", id=key, reason="")
            if row.get("reviewer"):
                if row["fresh"]:
                    add(
                        "核准用语",
                        "decide",
                        id=key,
                        stamp=row["stamp"],
                        approve=True,
                        note="",
                    )
                add(
                    "退回补正",
                    "decide",
                    id=key,
                    stamp=row["stamp"],
                    approve=False,
                    note="",
                )
        elif peers and (row.get("owner") or row.get("takeover")):
            fields = {
                k: row[k] for k in ("origin", "cause", "purpose", "gloss", "observed")
            }
            add(
                "修订口径",
                "revise",
                id=key,
                **fields,
                reviewer=peers[0],
                begins="",
                expires=future,
            )
        if (admin or row.get("owner")) and phase not in ("withdrawn", "reported"):
            add("撤回用语", "withdraw", id=key, reason="")
        if admin:
            add("禁用此词", "disable", id=key, reason="")
    return choices
