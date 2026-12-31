"""Project-local routing corrections. Only manually rewritten examples enter state."""

import re
from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_library import clean
from enterprise_response import live, observer
from enterprise_variance import CAUSES, ROLES
from enterprise_vocabulary import CUT, NEG, QUESTION, matches
from forecast_io import ensure, instant
from guarded import digest

READS = {"inspect", "replay"}
FIELDS = "role phrase observed expected sanitized reviewer expires"
TARGET = "id stamp"
SCHEMA = {
    "feedback": FIELDS,
    "revise": TARGET + " " + FIELDS,
    "sample": TARGET + " phrase positive sanitized",
    "discard": TARGET + " sample",
    "check": TARGET,
    "submit": TARGET,
    "cancel": TARGET,
    "decide": TARGET + " approve reason",
    "report": TARGET + " verdict",
    "promote": TARGET,
    "share": TARGET,
    "unshare": TARGET,
    "withdraw": TARGET + " reason",
    "disable": TARGET + " reason",
    "lift": TARGET,
    "retire": TARGET,
    "reset": "stamp",
    "inspect": "text role",
    "replay": "",
}
VERDICTS = ("已核对", "仍漏查", "仍误收", "类别不对")
REASONS = ("口径变化", "例子不充分", "涉及敏感内容", "重复提交", "范围不符")
APPROVAL = "已核对岗位与正反例"
EXCLUDE = re.compile(
    r"并非|不想|不讨论|不要|别管|无关|暂不|不问|不提|勿查|不关心|不属于|不算|不用管|"
    r"\b(?:except|irrelevant|isn['’]t|wasn['’]t|didn['’]t)\b",
    re.IGNORECASE,
)
LIMIT = 40
MAX_CASES = 8
RETIRED = {"withdrawn", "expired", "stale"}
# Avoid freeform notes and pasted questions, IDs, contacts or links.
PRIVATE = re.compile(
    r"公司|集团|银行|学校|医院|先生|女士|总监|联系人|客户名|电话|手机|邮箱|住址|账号|密码|"
    r"身份证|合同号|项目号|网址|机密|请查|找出|帮忙|能否|能不能|看看|有无|"
    r"https?|www|token|secret|password|(?:api|private) ?key|\b(?:who|when|why|which|can|could|please)\b"
)


def _phrase(cmd):
    ensure(cmd["sanitized"] is True)
    text = " ".join(normalize("NFKC", clean(cmd["phrase"], 12)).casefold().split())
    ensure(
        3 <= len(text) <= 12
        and re.fullmatch(r"[a-z\u3400-\u9fff]+(?: [a-z\u3400-\u9fff]+)*", text)
        and not (
            PRIVATE.search(text)
            or QUESTION.search(text)
            or NEG.search(text)
            or EXCLUDE.search(text)
        )
        and text not in CAUSES
    )
    return text


def _entry(row):
    anchor = row["phrase"]
    return {
        "role": row["role"],
        "phrase": anchor,
        "add": row["expected"],
        "remove": row["observed"],
        # Only a near miss containing this anchor needs to enter the matcher.
        "exceptions": sorted(
            sample["phrase"]
            for sample in row["samples"].values()
            if not sample["positive"] and matches(anchor, sample["phrase"])
        ),
    }


def apply(entries, text, role):
    """Return a delta only. Contradictory evidence leaves a category unchanged."""
    add, remove = set(), set()
    if role in ROLES and isinstance(text, str):
        parts = [x.strip() for x in CUT.split(normalize("NFKC", text)) if x.strip()]
        for entry in entries:
            if entry["role"] != role:
                continue
            if not any(
                not EXCLUDE.search(part)
                and matches(entry["phrase"], part)
                and not any(matches(veto, part) for veto in entry["exceptions"])
                for part in parts
            ):
                continue
            if entry["add"] in CAUSES:
                add.add(entry["add"])
            # A second clause can ask for the original category in its own right.
            if len(parts) == 1 and entry["remove"] in CAUSES:
                remove.add(entry["remove"])
    return {"add": sorted(add - remove), "remove": sorted(remove - add)}


def _partition(c):
    return digest(["calibration.1", c["space"], c["project"], c["region"]])


def _scope(s):
    return digest([s["partition"], s["basis"], s["cycle"]])


def _status(c, s):
    now = instant(c["now"])
    if not s:
        return "open"
    if instant(s["updated"]) > now:
        return "rollback"
    return "open" if c["basis"] == s["basis"] else "stale"


def _holds(c, authority):
    return c["actor"] == authority["by"] and live(c, authority)


def _paired(c, row):
    author, reviewer = row["author"], row["reviewer"]
    return (
        author["by"] != reviewer["by"]
        and live(c, author)
        and live(c, reviewer)
        and any(person["by"] in c["admins"] for person in (author, reviewer))
    )


def _proposal(row):
    return digest(
        [
            row[k]
            for k in (
                "scope",
                "id",
                "revision",
                "phrase",
                "role",
                "expected",
                "observed",
                "author",
                "reviewer",
                "expires",
                "samples",
            )
        ]
    )


def _review(row):
    return digest([_proposal(row), row["check"], row["submission"]])


def _trial(row):
    return digest([row["decision"], row["trial"]])


def _confirmed(c, row):
    return all(
        (receipt := row["trial"].get(person["by"]))
        and live(c, receipt)
        and receipt["by"] == person["by"]
        and receipt["verdict"] == VERDICTS[0]
        and instant(row["decision"]["at"])
        <= instant(receipt["at"])
        <= instant(c["now"])
        for person in (row["author"], row["reviewer"])
    )


def _phase(c, s, row):
    if row["phase"] in ("disabled", "withdrawn"):
        return row["phase"]
    if row["scope"] != _scope(s) or not _paired(c, row):
        return "stale"
    if instant(row["expires"]) <= instant(c["now"]):
        return "expired"
    phase = row["phase"]
    if phase not in ("trial", "active"):
        return phase
    reviewer = row["reviewer"]["by"]
    approval = row.get("decision")
    submission = row.get("submission")
    if not (
        live(c, approval)
        and approval["by"] == reviewer
        and live(c, submission)
        and submission["by"] == row["author"]["by"]
        and instant(row["author"]["at"])
        <= instant(submission["at"])
        <= instant(approval["at"])
        <= instant(c["now"])
        and approval["stamp"] == _review(row)
    ):
        return "stale"
    if any(
        x["verdict"] != VERDICTS[0]
        for group in ("trial", "reports")
        for x in row[group].values()
    ):
        return "reported"
    if phase == "active":
        release = row.get("release")
        if not (
            _confirmed(c, row)
            and live(c, release)
            and release["by"] == reviewer
            and release["stamp"] == _trial(row)
            and max(instant(x["at"]) for x in row["trial"].values())
            <= instant(release["at"])
            <= instant(c["now"])
        ):
            return "stale"
    return phase


def _published(c, s, *, all_trials=False):
    for key, row in sorted(s.get("rows", {}).items()):
        if key != row["id"]:
            continue
        phase = _phase(c, s, row)
        if phase == "active" or (
            phase == "trial"
            and (all_trials or _holds(c, row["author"]) or _holds(c, row["reviewer"]))
        ):
            yield row


def bridge(c, s):
    if (
        not s
        or s["partition"] != _partition(c)
        or _status(c, s) != "open"
        or c["actor"] not in c["editors"]
        or not c["_tickets"].get(c["actor"])
    ):
        return None
    rows = list(_published(c, s))
    if not rows:
        return None
    return {
        "stamp": digest([_scope(s), [(r["decision"], r.get("release")) for r in rows]]),
        "entries": [_entry(row) for row in rows],
    }


def _shareable(c, s, row):
    return (
        c.get("_generation", 18) >= 19
        and _phase(c, s, row) == "active"
        and bool(row["expected"])
        and "stable" not in (row["expected"], row["observed"])
    )


def _consents(c, row):
    return {
        who
        for who, receipt in row.get("consents", {}).items()
        if who in (row["author"]["by"], row["reviewer"]["by"])
        and receipt["by"] == who
        and live(c, receipt)
        and receipt["seal"] == digest(row["release"])
        and instant(row["release"]["at"]) <= instant(receipt["at"]) <= instant(c["now"])
    }


def _shared_entry(c, row):
    entry = _entry(row)
    # A negative without the anchor is invisible to the literal matcher.
    # Do not transfer its broader action or copy extra samples into peers.
    if c["_generation"] >= 20 and len(entry["exceptions"]) < sum(
        not sample["positive"] for sample in row["samples"].values()
    ):
        entry["literal_only"] = True
    return entry


def shared(c, s):
    """Server-only matcher input. No trial rules, samples or receipts leave via the API."""
    if c.get("_generation", 18) < 19 or not bridge(c, s):
        return None
    items = [
        r for r in _published(c, s) if _shareable(c, s, r) and len(_consents(c, r)) == 2
    ]
    if not items:
        return None
    return {
        "source": digest([_partition(c), c["_tickets"][c["actor"]]]),
        "seal": digest([[r["release"], r["consents"]] for r in items]),
        "entries": [_shared_entry(c, r) for r in items],
    }


def _stamp(c, record):
    # Bind actions to the viewing grant as well as the entire reviewed revision.
    return digest([record, c["basis"], c["actor"], c["_tickets"][c["actor"]]])


def _context(c, s, row):
    peers = [
        r["decision"]
        for r in _published(c, s, all_trials=True)
        if r["role"] == row["role"] and r["id"] != row["id"]
    ]
    return digest([_proposal(row), peers])


def _fresh(c, s, row):
    check = row.get("check")
    return bool(
        check and not check["errors"] and check["context"] == _context(c, s, row)
    )


def _evaluate(c, s, candidate=None):
    rows = [
        r
        for r in _published(c, s, all_trials=bool(candidate))
        if not candidate or r["role"] == candidate["role"]
    ]
    if candidate:
        rows.append(candidate)
    entries = [_entry(row) for row in rows]
    errors = []
    total = 0
    for row in rows:
        cases = [
            ("标记", row["phrase"], True),
            ("否定", "不查" + row["phrase"], False),
            *((key, x["phrase"], x["positive"]) for key, x in row["samples"].items()),
        ]
        for key, text, positive in cases:
            total += 1
            expected = {
                "add": [row["expected"]] if positive and row["expected"] else [],
                "remove": [row["observed"]] if positive and row["observed"] else [],
            }
            if apply(entries, text, row["role"]) != expected:
                # Never echo a different author's examples, identifiers or predictions.
                if row is candidate:
                    errors.append(key)
                else:
                    errors.append("关联规则")
    return {"total": total, "passed": total - len(errors), "errors": errors}


def _event(c, row, action, reason=""):
    row["history"] = [
        *row["history"],
        {
            "action": action,
            "reason": reason,
            "at": c["now"],
            "by": c["actor"],
            "revision": row["revision"],
            "reference": _proposal(row),
        },
    ][-60:]


def _new(c, s, cmd, old=None):
    phrase = _phrase(cmd)
    observed, expected, role = cmd["observed"], cmd["expected"], cmd["role"]
    ensure(role in ROLES and observed != expected)
    ensure(all(x == "" or x in CAUSES for x in (observed, expected)))
    ensure(
        instant(c["now"])
        < instant(cmd["expires"])
        <= instant(c["now"]) + timedelta(days=180)
    )
    ensure(cmd["reviewer"] in c["editors"])
    author, reviewer = observer(c), observer(c, cmd["reviewer"])
    ensure(_paired(c, {"author": author, "reviewer": reviewer}))
    ensure(
        all(
            r is old or r["role"] != role or r["phrase"] != phrase
            for r in s["rows"].values()
        )
    )
    if old:
        ensure(old["role"] == role and old["phrase"] == phrase)
        key = old["id"]
        carry = (
            _paired(c, old)
            and _holds(c, old["author"])
            and old["reviewer"]["by"] == reviewer["by"]
        )
    else:
        ensure(len(s["rows"]) < LIMIT)
        key, carry = "fix-" + str(s["next"]), False
        s["next"] += 1
    row = {
        "id": key,
        "revision": old["revision"] + 1 if old else 1,
        "phase": "draft",
        "role": role,
        "phrase": phrase,
        "observed": observed,
        "expected": expected,
        "author": author,
        "reviewer": reviewer,
        "expires": cmd["expires"],
        "scope": _scope(s),
        "history": old["history"] if carry else [],
        "samples": old["samples"] if carry else {},
        "next": old["next"] if carry else 1,
        "trial": {},
        "reports": {},
    }
    s["rows"][key] = row
    _event(c, row, cmd["action"])
    return {"id": key}


def _sample(row, cmd):
    if cmd["action"] == "discard":
        del row["samples"][cmd["sample"]]
    else:
        text = _phrase(cmd)
        ensure(len(row["samples"]) < MAX_CASES and type(cmd["positive"]) is bool)
        ensure(
            text != row["phrase"]
            and all(x["phrase"] != text for x in row["samples"].values())
        )
        row["samples"]["case-" + str(row["next"])] = {
            "phrase": text,
            "positive": cmd["positive"],
        }
        row["next"] += 1
    row["revision"] += 1
    row.pop("check", None)


def _retire(c, s, row):
    # Keep a bounded, text-free receipt. Neither names nor examples survive here.
    s["retired"] = [
        *s["retired"],
        {
            "id": row["id"],
            "revision": row["revision"],
            "reference": digest(row),
            "by": c["actor"],
            "at": c["now"],
            "phase": _phase(c, s, row),
        },
    ][-100:]
    del s["rows"][row["id"]]


def _change(c, s, cmd, row):
    op = cmd["action"]
    admin = c["actor"] in c["admins"]
    owner = _holds(c, row["author"])
    reviewer = _holds(c, row["reviewer"])
    phase = _phase(c, s, row)
    ensure(cmd["stamp"] == _stamp(c, row))
    reason = cmd.get("reason", "")
    if op == "retire":
        ensure(admin and phase in RETIRED)
        _retire(c, s, row)
        return
    if op == "share":
        ensure(
            _shareable(c, s, row)
            and (owner or reviewer)
            and c["actor"] not in _consents(c, row)
        )
        row.setdefault("consents", {})[c["actor"]] = dict(
            observer(c), seal=digest(row["release"])
        )
    elif op == "unshare":
        ensure(
            c.get("_generation", 18) >= 19
            and (owner or reviewer or admin)
            and row.get("consents")
        )
        row.pop("consents")
    elif op == "disable":
        ensure(admin and phase != "disabled" and reason in REASONS)
        row["phase"] = "disabled"
    elif op == "lift":
        ensure(admin and phase == "disabled")
        row["phase"] = "withdrawn"
    elif op == "withdraw":
        ensure(
            (admin or owner)
            and phase not in ("withdrawn", "disabled")
            and reason in REASONS
        )
        row["phase"] = "withdrawn"
    elif op == "revise":
        ensure(owner and phase not in ("review", "disabled"))
        return _new(c, s, cmd, row)
    elif op == "cancel":
        ensure(owner and phase == "review")
        row["phase"] = "draft"
        row["revision"] += 1
        del row["submission"], row["check"]
    elif op == "decide":
        ensure(reviewer and phase == "review" and type(cmd["approve"]) is bool)
        if cmd["approve"]:
            ensure(_fresh(c, s, row) and reason == APPROVAL)
            row["decision"] = dict(observer(c), stamp=_review(row))
            row["phase"] = "trial"
        else:
            ensure(reason in REASONS)
            row["phase"] = "returned"
            op = "reject"
    elif op == "report":
        ensure(phase == "active" or (phase == "trial" and (owner or reviewer)))
        reason = cmd["verdict"]
        ensure(reason in VERDICTS)
        reports = row["trial" if phase == "trial" else "reports"]
        ensure(reason != VERDICTS[0] or not live(c, reports.get(c["actor"])))
        reports[c["actor"]] = dict(observer(c), verdict=reason)
        if reason != VERDICTS[0]:
            row["phase"] = "reported"
    elif op == "promote":
        ensure(
            reviewer and phase == "trial" and _confirmed(c, row) and _fresh(c, s, row)
        )
        row["phase"] = "active"
        row["release"] = dict(observer(c), stamp=_trial(row))
    else:
        ensure(owner and phase == "draft")
        if op in ("sample", "discard"):
            _sample(row, cmd)
        elif op == "check":
            ensure({x["positive"] for x in row["samples"].values()} == {True, False})
            evaluation = _evaluate(c, s, row)
            row["check"] = {
                **evaluation,
                "at": c["now"],
                "context": _context(c, s, row),
            }
        else:
            ensure(op == "submit" and _fresh(c, s, row))
            row.update(phase="review", submission=observer(c))
    _event(c, row, op, reason)
    return {"evaluation": evaluation} if op == "check" else {}


def _dispatch(c, s, cmd):
    op, status = cmd["action"], _status(c, s)
    if op == "reset":
        ensure(
            status == "stale"
            and c["actor"] in c["admins"]
            and cmd["stamp"] == _stamp(c, s)
        )
        s["archives"] = [
            *s["archives"],
            {
                "cycle": s["cycle"],
                "count": len(s["rows"]),
                "at": c["now"],
                "by": c["actor"],
                "reference": _scope(s),
            },
        ][-25:]
        s.update(basis=c["basis"], cycle=s["cycle"] + 1, rows={}, retired=[])
        return {}
    ensure(status == "open")
    if op == "inspect":
        ensure(cmd["role"] in ROLES)
        entries = (bridge(c, s) or {}).get("entries", [])
        return apply(entries, clean(cmd["text"], 160), cmd["role"])
    if op == "replay":
        return {"evaluation": _evaluate(c, s)}
    if op == "feedback":
        if not s:
            s.update(
                partition=_partition(c),
                basis=c["basis"],
                cycle=1,
                next=1,
                rows={},
                archives=[],
                retired=[],
            )
        return _new(c, s, cmd)
    row = s["rows"][cmd["id"]]
    ensure(row["id"] == cmd["id"])
    result = _change(c, s, cmd, row)
    return {"id": cmd["id"], **(result or {})}


def run(c, s, cmd):
    try:
        observer(c)
        op = cmd["action"]
        ensure(op in SCHEMA and set(cmd) == {"action", *SCHEMA[op].split()})
        ensure(op in READS or not c.get("readonly"))
        ensure(not s or s["partition"] == _partition(c))
        work = deepcopy(s)
        result = _dispatch(c, work, cmd)
        if op not in READS:
            work["updated"] = c["now"]
            s.clear()
            s.update(work)
        return {"action": op, **result}
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError("invalid_calibration_operation") from None


def _item(c, s, row):
    phase = _phase(c, s, row)
    owner = _holds(c, row["author"])
    reviewer = _holds(c, row["reviewer"])
    if not (owner or reviewer or phase == "active" or c["actor"] in c["admins"]):
        return None
    item = {
        "id": row["id"],
        "phase": phase,
        "owner": owner,
        "reviewer": reviewer,
        "revision": row["revision"],
        "stamp": _stamp(c, row),
    }
    if _shareable(c, s, row) and (owner or reviewer or c["actor"] in c["admins"]):
        grants = _consents(c, row)
        item.update(shared_by_me=c["actor"] in grants, share_votes=len(grants))
    if not (owner or reviewer or phase == "active"):
        return item
    for field in ("role", "phrase", "observed", "expected", "expires"):
        item[field] = row[field]
    if phase in ("trial", "active"):
        reports = row["trial"] if phase == "trial" else row["reports"]
        item["confirmed"] = sum(
            live(c, x) and x["verdict"] == VERDICTS[0] for x in reports.values()
        )
        item["recorded"] = live(c, reports.get(c["actor"]))
    if owner or reviewer:
        item.update(
            author=row["author"]["by"],
            assigned=row["reviewer"]["by"],
            samples=deepcopy(row["samples"]),
            history=deepcopy(row["history"]),
        )
        if row.get("check"):
            item["check"] = {
                k: deepcopy(v) for k, v in row["check"].items() if k != "context"
            }
            item["fresh"] = (
                _fresh(c, s, row) if phase in ("draft", "review", "trial") else False
            )
        if phase == "trial":
            item["ready"] = _confirmed(c, row)
    return item


def visible(c, s):
    observer(c)
    ensure(not s or s["partition"] == _partition(c))
    admin = c["actor"] in c["admins"]
    status = _status(c, s)
    rows = []
    if status == "open":
        for row in s.get("rows", {}).values():
            if item := _item(c, s, row):
                rows.append(item)
    return {
        "status": status,
        "rows": rows,
        "cycle": s.get("cycle", 1),
        "full": len(s.get("rows", {})) >= LIMIT,
        "enabled": sum(row["phase"] == "active" for row in rows),
        "trial": sum(
            row["phase"] == "trial" and (row["owner"] or row["reviewer"])
            for row in rows
        ),
        "limit": LIMIT,
        "capacity": MAX_CASES,
        "causes": {k: v[0] for k, v in CAUSES.items()},
        "roles": list(ROLES),
        "verdicts": list(VERDICTS),
        "reasons": list(REASONS),
        "retired": deepcopy(s.get("retired", [])) if admin and status == "open" else [],
        "archives": deepcopy(s.get("archives", []))
        if admin and status == "open"
        else [],
        "reset": _stamp(c, s) if admin and status == "stale" else None,
    }


def examples(c, view):
    commands = []
    admin = c["actor"] in c["admins"]
    peers = [x for x in c["editors"] if x != c["actor"] and (admin or x in c["admins"])]

    def add(label, action, **fields):
        if action in READS or not c.get("readonly"):
            commands.append({"label": label, "cmd": {"action": action, **fields}})

    if view["status"] != "open":
        if view["reset"] and admin:
            add("按新依据重建", "reset", stamp=view["reset"])
        return commands
    expires = (instant(c["now"]) + timedelta(days=90)).isoformat()
    if peers and not view["full"]:
        add(
            "标记分类错误",
            "feedback",
            role="交付",
            phrase="",
            observed="",
            expected="rework",
            reviewer=peers[0],
            expires=expires,
            sanitized=False,
        )
    if view["enabled"] or view["trial"]:
        add("试查修订", "inspect", role="交付", text="")
        add("回放当前规则", "replay")
    for row in view["rows"]:
        target = {"id": row["id"], "stamp": row["stamp"]}
        phase = row["phase"]
        if phase == "disabled":
            if admin:
                add("解除禁用", "lift", **target)
            continue
        if phase == "draft" and row["owner"]:
            samples = row["samples"]
            if len(samples) < MAX_CASES:
                add(
                    "补充样本",
                    "sample",
                    **target,
                    phrase="",
                    positive=True,
                    sanitized=False,
                )
            for key in samples:
                add("移除样本", "discard", **target, sample=key)
            if {x["positive"] for x in samples.values()} == {True, False}:
                add("验证修订", "check", **target)
                if row.get("fresh"):
                    add("提交复核", "submit", **target)
        if phase == "review":
            if row["owner"]:
                add("撤销送审", "cancel", **target)
            if row["reviewer"]:
                if row["fresh"]:
                    add("核准试用", "decide", **target, approve=True, reason=APPROVAL)
                add("退回补正", "decide", **target, approve=False, reason=REASONS[1])
        if phase in ("trial", "active") and "recorded" in row:
            label = (
                "报告误判"
                if row["recorded"]
                else "记录试用结果"
                if phase == "trial"
                else "反馈使用效果"
            )
            add(label, "report", **target, verdict=VERDICTS[int(row["recorded"])])
            if phase == "trial" and row["reviewer"] and row["ready"] and row["fresh"]:
                add("正式启用", "promote", **target)
        if "share_votes" in row:
            if (row["owner"] or row["reviewer"]) and not row["shared_by_me"]:
                add("同意用于跨项目提示", "share", **target)
            if row["share_votes"]:
                add("停止跨项目提示", "unshare", **target)
        if peers and row["owner"] and phase != "review":
            add(
                "修订并重新验证",
                "revise",
                **target,
                role=row["role"],
                phrase=row["phrase"],
                observed=row["observed"],
                expected=row["expected"],
                reviewer=row["assigned"] if row["assigned"] in peers else peers[0],
                expires=expires,
                sanitized=False,
            )
        if (admin or row["owner"]) and phase != "withdrawn":
            add("撤回修订", "withdraw", **target, reason=REASONS[0])
        if admin:
            if phase in RETIRED:
                add("归档并释放名额", "retire", **target)
            add("禁用此规则", "disable", **target, reason=REASONS[-1])
    return commands
