"""Pre-sales PoC with an immutable paired test plan. Internal evidence only."""

import re
from collections import Counter
from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_response import code, live, number, observer, strip, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"brief"}
CHARTER = "objective inside outside expires reviewer"
FIELDS = {
    "start": "title " + CHARTER,
    "import_mutual": "stamp " + CHARTER,
    "dataset": "kind dataset reference purpose until",
    "environment": "baseline candidate hardware load",
    "group": "label ids minimum critical",
    "remove_group": "label",
    "limits": "minimum gain p95 budget",
    "submit": "",
    "review": "stamp verdict note",
    "batch": "stamp evidence lines",
    "retest": "candidate cause fix",
    "conclude": "verdict limits followup",
    "brief": "",
    "withdraw": "reason",
}
OUTCOMES = ("通过", "失败", "超时", "无效")
MAX_CASES = 300
MAX_ROUNDS = 6


def _scope(ctx):
    return digest(["pilot.1", ctx["region"], ctx["space"], ctx["project"]])


def _clean(value, limit=240):
    result = text(value, limit).strip()
    ensure(result.isprintable() and 0 < len(result) <= limit)
    return result


def _fold(value):
    return " ".join(normalize("NFKC", value).casefold().split())


def _future(ctx, raw):
    due = instant(raw)
    now = instant(ctx["now"])
    ensure(now < due <= now + timedelta(days=730))
    return due.isoformat()


def _current(ctx, s):
    if not s.get("phase") or s["scope"] != _scope(ctx):
        return False
    now = instant(ctx["now"])
    return (
        ctx["actor"] in ctx["editors"]
        and ctx["_tickets"].get(ctx["actor"])
        and s["basis"] == ctx["basis"]
        and (
            s["phase"] not in ("approved", "stopped")
            or s.get("_seal") == digest({k: v for k, v in s.items() if k != "_seal"})
        )
        and live(ctx, s["owner"])
        and live(ctx, s["reviewer"])
        and s["reviewer"]["by"] != s["owner"]["by"]
        and all(instant(entry["at"]) <= now for entry in s["reviews"] + s["rounds"])
        and instant(s["owner"]["at"]) <= now < instant(s["expires"])
        and (not s["source"] or (ctx.get("_mutual") or {}).get("stamp") == s["source"])
        and (not s.get("dataset") or now < instant(s["dataset"]["until"]))
    )


def _valid_until(upstream, expires):
    return min(
        instant(value)
        for value in (expires, upstream.get("due"), upstream.get("expires"))
        if value
    )


def _new(ctx, state, cmd):
    ensure(not state.get("phase"))
    upstream = ctx.get("_mutual")
    linked = cmd["action"] == "import_mutual"
    if linked:
        ensure(upstream and cmd["stamp"] and cmd["stamp"] == upstream["stamp"])
    ensure(isinstance(cmd["reviewer"], str) and cmd["reviewer"] != ctx["actor"])
    if linked:
        ensure(instant(cmd["expires"]) <= _valid_until(upstream, cmd["expires"]))
    included, excluded = _clean(cmd["inside"]), _clean(cmd["outside"])
    ensure(_fold(included) != _fold(excluded))
    state.update(
        scope=_scope(ctx),
        basis=ctx["basis"],
        phase="plan",
        edition=state.get("edition", 0) + 1,
        owner=observer(ctx),
        reviewer=observer(ctx, cmd["reviewer"]),
        source=upstream["stamp"] if linked else None,
        title=_clean(upstream["title"] if linked else cmd["title"], 300),
        objective=_clean(cmd["objective"]),
        inside=included,
        outside=excluded,
        expires=_future(ctx, cmd["expires"]),
        groups=[],
        rounds=[],
        reviews=[],
    )


def _ids(s):
    return [case for group in s["groups"] for case in group["ids"]]


def _plan(ctx, s, c):
    action = c["action"]
    if action == "dataset":
        ensure(c["kind"] in ("合成", "脱敏"))
        until = _future(ctx, c["until"])
        ensure(instant(until) >= instant(s["expires"]))
        s["dataset"] = {
            "kind": c["kind"],
            "name": _clean(c["dataset"], 100),
            "reference": _clean(c["reference"]),
            "purpose": _clean(c["purpose"]),
            "until": until,
        }
    elif action == "environment":
        base = _clean(c["baseline"], 100)
        candidate = _clean(c["candidate"], 100)
        ensure(_fold(base) != _fold(candidate))
        s["environment"] = {
            "baseline": base,
            "candidate": candidate,
            "hardware": _clean(c["hardware"]),
            "load": _clean(c["load"]),
        }
    elif action == "group":
        label = _clean(c["label"], 60)
        ensure(_fold(label) not in {_fold(g["label"]) for g in s["groups"]})
        new_ids = [
            code(x) for x in re.split(r"[\s,，]+", text(c["ids"], 18000).strip())
        ]
        all_ids = _ids(s) + new_ids
        ensure(len(s["groups"]) < 20 and len(all_ids) <= MAX_CASES)
        ensure(len({i.casefold() for i in all_ids}) == len(all_ids))
        ensure(c["critical"] in ("关键", "常规"))
        s["groups"].append(
            {
                "label": label,
                "ids": new_ids,
                "minimum": number(c["minimum"], 1, 100),
                "critical": c["critical"],
            }
        )
    elif action == "remove_group":
        group = next((g for g in s["groups"] if g["label"] == c["label"]), None)
        ensure(group)
        s["groups"].remove(group)
    elif action == "limits":
        s["limits"] = {
            "minimum": number(c["minimum"], 1, 100),
            "gain": number(c["gain"], 0, 100),
            "p95": number(c["p95"], 1, 3600000),
            "budget": number(c["budget"], 0, 10**10),
        }
    else:
        ensure(action == "submit" and not _missing(s))
        _submit(s, "protocol", {})


def _missing(s):
    gaps = [
        name
        for key, name in (
            ("dataset", "数据使用依据"),
            ("environment", "对照环境"),
            ("limits", "整批门槛"),
        )
        if not s.get(key)
    ]
    if len(_ids(s)) < 3:
        gaps.append("至少 3 个样本")
    return gaps


def _parse(lines, expected):
    """Seven cells per pair. A missing observation is never counted as a success."""
    rows = {}
    for line in text(lines, 48000).strip().splitlines():
        cells = [value.strip() for value in re.split("[,，\t]", line)]
        ensure(len(cells) == 7)
        key, *payload = cells
        ensure(key in expected and key not in rows)
        values = []
        for status, millis, amount in (payload[:3], payload[3:]):
            ensure(status in OUTCOMES)
            ensure(
                re.fullmatch("[0-9]{1,7}", millis)
                and re.fullmatch("[0-9]{1,9}", amount)
            )
            values.append([status, number(int(millis), 1, 3600000), int(amount)])
        rows[key] = values
    ensure(set(rows) == expected)
    return rows


def _metrics(observations):
    histogram = Counter(v[0] for v in observations)
    duration = sorted(v[1] for v in observations)
    cost = sum(v[2] for v in observations)
    passed = histogram["通过"]
    count = len(observations)
    return {
        "count": count,
        "outcomes": {key: histogram[key] for key in OUTCOMES},
        "passed": passed,
        "percent": round(passed * 100 / count, 2),
        "p95": duration[(count * 95 + 99) // 100 - 1],
        "cost": cost,
        "per_pass": round(cost / passed, 2) if passed else None,
    }


def _score(s, rows):
    base = _metrics([pair[0] for pair in rows.values()])
    trial = _metrics([pair[1] for pair in rows.values()])
    limits = s["limits"]
    count = trial["count"]
    net = trial["passed"] - base["passed"]
    blockers = []
    if trial["passed"] * 100 < count * limits["minimum"]:
        blockers.append("整体成功率不足")
    if net * 100 < count * limits["gain"]:
        blockers.append("对比基线提升不足")
    if trial["p95"] > limits["p95"]:
        blockers.append("尾部时延超标")
    if trial["cost"] > limits["budget"]:
        blockers.append("整批费用超限")
    groups, issues = [], []
    gains = regressions = 0
    for g in s["groups"]:
        passed = losses = 0
        for case in g["ids"]:
            before, after = rows[case]
            passed += int(after[0] == "通过")
            regression = before[0] == "通过" and after[0] != "通过"
            losses += int(regression)
            gains += int(before[0] != "通过" and after[0] == "通过")
            # A passing slow case may explain a failed tail latency gate.
            if after[0] != "通过" or after[1] > limits["p95"]:
                issues.append(
                    {
                        "case": case,
                        "group": g["label"],
                        "before": before[0],
                        "after": after[0],
                        "ms": after[1],
                        "regression": regression,
                    }
                )
        regressions += losses
        n = len(g["ids"])
        if passed * 100 < n * g["minimum"]:
            blockers.append(g["label"] + "未达分组门槛")
        if losses and g["critical"] == "关键":
            blockers.append(g["label"] + "出现关键退步")
        groups.append(
            {"label": g["label"], "passed": passed, "count": n, "losses": losses}
        )
    return {
        "baseline": base,
        "trial": trial,
        "groups": groups,
        "gains": gains,
        "regressions": regressions,
        "gain_pp": round(net * 100 / count, 2),
        "remaining": limits["budget"] - trial["cost"],
        "issues": sorted(issues, key=lambda x: not x["regression"]),
        "blockers": blockers,
    }


def _submit(s, kind, content):
    # Bind each decision to a new revision even if the owner resubmits identical text.
    s["proposal"] = {
        "kind": kind,
        "content": content,
        "stamp": digest([s, kind, content]),
    }
    s["phase"] = "review"


def _review(ctx, s, c):
    ensure(s["phase"] == "review" and ctx["actor"] == s["reviewer"]["by"])
    proposal = s.pop("proposal")
    ensure(c["stamp"] == proposal["stamp"] and c["verdict"] in ("退回", "通过"))
    original = {**s, "phase": "plan" if proposal["kind"] == "protocol" else "results"}
    ensure(c["stamp"] == digest([original, proposal["kind"], proposal["content"]]))
    note = _clean(c["note"])
    decision = {**observer(ctx), **proposal, "verdict": c["verdict"], "note": note}
    s["reviews"].append(decision)
    kind = proposal["kind"]
    if c["verdict"] == "退回":
        s["phase"] = "plan" if kind == "protocol" else "results"
    elif kind == "conclusion":
        s["phase"] = (
            "approved" if proposal["content"]["verdict"] == "移交" else "stopped"
        )
        s["_seal"] = digest(s)
    else:
        s["phase"] = "measure"
        s["batch_stamp"] = digest(decision)


def _batch(ctx, s, c):
    ensure(s["phase"] == "measure" and s["batch_stamp"] == c["stamp"])
    rows = _parse(c["lines"], set(_ids(s)))
    evidence = _clean(c["evidence"])
    ensure(all(_fold(evidence) != _fold(r["evidence"]) for r in s["rounds"]))
    candidate = s["environment"]["candidate"]
    if s["rounds"]:
        base = s["rounds"][0]["rows"]
        ensure(all(pair[0] == base[k][0] for k, pair in rows.items()))
        candidate = s["reviews"][-1]["content"]["candidate"]
    s["rounds"].append(
        {
            **observer(ctx),
            "evidence": evidence,
            "candidate": candidate,
            "rows": rows,
            "stamp": digest([s.pop("batch_stamp"), rows, evidence]),
        }
    )
    s["phase"] = "results"


def _retest(s, c):
    ensure(s["phase"] == "results" and len(s["rounds"]) < MAX_ROUNDS)
    candidate = _clean(c["candidate"], 100)
    versions = [s["environment"]["baseline"]] + [r["candidate"] for r in s["rounds"]]
    ensure(_fold(candidate) not in {_fold(v) for v in versions})
    _submit(
        s,
        "retest",
        {"candidate": candidate, "cause": _clean(c["cause"]), "fix": _clean(c["fix"])},
    )


def _conclude(s, c):
    ensure(s["phase"] == "results" and c["verdict"] in ("移交", "停止"))
    blockers = _score(s, s["rounds"][-1]["rows"])["blockers"]
    ensure(c["verdict"] == "停止" or not blockers)
    _submit(
        s,
        "conclusion",
        {
            "verdict": c["verdict"],
            "limits": _clean(c["limits"]),
            "followup": _clean(c["followup"]),
        },
    )


def _apply(ctx, s, c):
    action = c["action"]
    if action in ("start", "import_mutual"):
        _new(ctx, s, c)
        return
    owner = ctx["actor"] == s["owner"]["by"]
    if action == "withdraw":
        ensure(owner or ctx["actor"] in ctx["admins"])
        archive = s.get("archive", []) + [
            {
                "edition": s["edition"],
                "by": ctx["actor"],
                "at": ctx["now"],
                "reason": _clean(c["reason"]),
                "stamp": digest(s),
                "rounds": len(s["rounds"]),
            }
        ]
        # Historical bodies stay in the server's revision journal.
        edition = s["edition"]
        s.clear()
        s.update(scope=_scope(ctx), edition=edition, archive=archive)
        return
    ensure(_current(ctx, s))
    if action == "review":
        return _review(ctx, s, c)
    ensure(owner)
    if s["phase"] == "plan":
        return _plan(ctx, s, c)
    if action == "batch":
        return _batch(ctx, s, c)
    if action == "retest":
        return _retest(s, c)
    ensure(action == "conclude")
    return _conclude(s, c)


def bridge(ctx, state):
    if not state or state.get("phase") != "approved" or not _current(ctx, state):
        return None
    final = state["reviews"][-1]
    if not (
        live(ctx, final)
        and final["by"] == state["reviewer"]["by"]
        and final["kind"] == "conclusion"
        and final["verdict"] == "通过"
        and final["content"]["verdict"] == "移交"
        and not _score(state, state["rounds"][-1]["rows"])["blockers"]
    ):
        return None
    return {
        "title": state["title"],
        "stamp": state["_seal"],
        "owner": state["owner"]["by"],
        "limits": final["content"]["limits"],
        "expires": state["expires"],
    }


def _summary(s):
    output = []
    for row in s["rounds"]:
        stats = _score(s, row["rows"])
        output.append({**strip({k: v for k, v in row.items() if k != "rows"}), **stats})
    return output


def _brief(ctx, s):
    handoff = bridge(ctx, s)
    ensure(handoff)
    summary = _summary(s)[-1]
    return {
        "handoff": handoff,
        "data_class": s["dataset"]["kind"],
        "scope": s["inside"],
        "excludes": s["outside"],
        "objective": s["objective"],
        "followup": s["reviews"][-1]["content"]["followup"],
        "thresholds": s["limits"],
        "comparison": {
            k: summary[k]
            for k in (
                "candidate",
                "baseline",
                "trial",
                "gain_pp",
                "regressions",
                "gains",
                "stamp",
            )
        },
        "baseline_version": s["environment"]["baseline"],
        "round_count": len(s["rounds"]),
        "purpose": "仅内部评估，未验收生产和客户收益",
    }


def run(ctx, state, cmd):
    try:
        observer(ctx)
        if state:
            ensure(state["scope"] == _scope(ctx))
        action = cmd["action"]
        ensure(set(cmd) == {"action", *FIELDS[action].split()})
        if action in READS:
            return {"action": action, "brief": _brief(ctx, state), "submitted": False}
        ensure(not ctx.get("readonly"))
        work = deepcopy(state)
        _apply(ctx, work, cmd)
        state.clear()
        state.update(work)
        return {"action": action, "submitted": False}
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, OverflowError):
        raise ValueError("invalid_pilot_operation") from None


def visible(ctx, state):
    observer(ctx)
    if not state:
        return {}
    s = state
    ensure(s["scope"] == _scope(ctx))
    archive = strip(s.get("archive", []))
    if not s.get("phase"):
        return {"archive": archive}
    owner = ctx["actor"] == s["owner"]["by"]
    if not _current(ctx, s):
        return {"phase": "stale", "is_owner": owner}
    if not owner and ctx["actor"] != s["reviewer"]["by"]:
        # Project editors can receive the decision, not raw evaluation records.
        return {
            "phase": s["phase"],
            "is_owner": False,
            "restricted": True,
            "title": s["title"],
            "limits": s["reviews"][-1]["content"]["limits"]
            if s["phase"] == "approved"
            else None,
        }
    return {
        **strip(
            {
                k: v
                for k, v in s.items()
                if k not in ("scope", "basis", "owner", "reviewer", "source", "rounds")
            }
        ),
        "owner": s["owner"]["by"],
        "reviewer": s["reviewer"]["by"],
        "is_owner": owner,
        "linked": bool(s["source"]),
        "missing": _missing(s),
        "rounds": _summary(s),
        "last_pairs": strip(s["rounds"][-1]["rows"]) if s["rounds"] else {},
        "goal": {
            key: ctx["_mutual"][key]
            for key in ("metric", "baseline", "target", "unit")
            if key in ctx["_mutual"]
        }
        if s["source"]
        else {},
    }


def _add_start(ctx, add):
    others = [i for i in ctx["editors"] if i != ctx["actor"]]
    if not others:
        return
    charter = {
        "objective": "",
        "inside": "",
        "outside": "",
        "reviewer": others[0],
        "expires": (instant(ctx["now"]) + timedelta(days=14))
        .replace(microsecond=0)
        .isoformat(),
    }
    independent = dict(charter)
    upstream = ctx.get("_mutual")
    if upstream:
        charter["expires"] = _valid_until(upstream, charter["expires"]).isoformat()
        goal = str(upstream.get("objective") or "")[:240]
        add(
            "承接共同行动计划",
            "import_mutual",
            stamp=upstream["stamp"],
            **{**charter, "objective": goal},
        )
    add("新建独立验证", "start", title=ctx["_source"]["title"], **independent)


def examples(ctx, s):
    menu = []

    def add(caption, action, **args):
        if not ctx.get("readonly") or action in READS:
            menu.append({"label": caption, "cmd": {"action": action, **args}})

    if not s.get("phase"):
        _add_start(ctx, add)
        return menu
    own = s["is_owner"]
    phase = s["phase"]
    if phase == "plan" and own:
        add(
            "登记数据用途",
            "dataset",
            kind="合成",
            dataset="",
            reference="",
            purpose="",
            until=s["expires"],
        )
        add(
            "登记对照环境",
            "environment",
            baseline="",
            candidate="",
            hardware="",
            load="",
        )
        add("添加样本组", "group", label="", ids="", minimum=90, critical="常规")
        if s["groups"]:
            add("移除样本组", "remove_group", label=s["groups"][0]["label"])
        add("设定整批门槛", "limits", minimum=90, gain=0, p95=2000, budget=100)
        if not s["missing"]:
            add("提交验证方案", "submit")
    if phase == "review" and not s.get("restricted") and ctx["actor"] == s["reviewer"]:
        for choice in ("通过", "退回"):
            add(
                choice
                + {
                    "protocol": "验证方案",
                    "retest": "重测申请",
                    "conclusion": "验证结论",
                }[s["proposal"]["kind"]],
                "review",
                stamp=s["proposal"]["stamp"],
                verdict=choice,
                note="",
            )
    if phase == "measure" and own:
        add("录入配对数据", "batch", stamp=s["batch_stamp"], evidence="", lines="")
    if phase == "results" and own:
        if len(s["rounds"]) < MAX_ROUNDS:
            add("申请整批重测", "retest", candidate="", cause="", fix="")
        add(
            "提交验证结论",
            "conclude",
            verdict="停止" if s["rounds"][-1]["blockers"] else "移交",
            limits="",
            followup="",
        )
    if phase == "approved":
        add("准备交接摘要", "brief")
    if own or ctx["actor"] in ctx["admins"]:
        add("撤销验证", "withdraw", reason="")
    return menu
