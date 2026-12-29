"""Project-local practice, voluntary mentoring and masked two-period observations.

The caller authenticates each request and commits by revision. Store error counts,
never selections, names or free text. An observation is NOT verified field evidence.
"""

from collections import defaultdict
from datetime import timedelta
from secrets import token_hex
from statistics import median

import learning_session as trial
import onboard
from forecast_io import ensure, instant
from mentor_case import fingerprint

# A response to one specific error can be requested from a named colleague.
# Advice is bounded and does not embed a correct option or any project content.
ADVICE = {
    "missed_lead": "逐项排除不合条件的公告，再反向检查是否漏掉合格行。",
    "false_positive": "属地、时点、采购形式和认领状态都要有依据。",
    "missing_mandatory": "将强制条件单独列清单，逐行标出证明来源和追补人。",
    "incorrect_commitment": "未经核验的资质、时延和排期都保留为待确认。",
    "missed_clarification": "会前列出决策、交付、验收三个方面仍不清楚的事实。",
    "unsupported_commitment": "先记录客户预期，再请相应责任人核实承诺条件。",
    "missing_return": "以交接清单为准，每一件缺件都要有负责补件的人。",
    "wrong_route": "逐项对照原归档人，材料不全时暂缓接收。",
    "handoff_gap": "交班前复述影响范围、已承诺事项和下次更新时间。",
    "handoff_error": "逐项核对值班记录，避免扩大影响或追加修复时限。",
}
ORIGINS = ("simulated", "observed_unverified")
TTL = timedelta(days=30)
MAX_ATTEMPTS = 80


def identity(ctx, actor):
    ensure(actor in ctx["editors"] and actor in ctx["_tickets"])
    return fingerprint([ctx["space"], ctx["project"], ctx["region"], actor])


def _profile(ctx, state, actor):
    person = state.get("people", {}).get(identity(ctx, actor), {})
    return person if person.get("ticket") == ctx["_tickets"][actor] else {}


def _issue(profile, task, arm, now):
    page = trial.exercise(profile["role"], task)
    # A viewed, abandoned or pilot question is not a new project next time.
    seen = profile.setdefault("seen", [])
    fresh = task not in seen
    if fresh:
        seen.append(task)
    return {
        "fresh": fresh,
        "task": task,
        "arm": arm,
        "paper": page["paper"],
        "nonce": token_hex(16),
        "started": now,
        "hint": None,
    }


def _review(entry):
    task = entry["task"]
    return {
        "task": task,
        "errors": entry["errors"],
        "elapsed_ms": entry["ms"],
        "standard": onboard.STANDARDS[onboard.BANK[task][1]],
        "assisted": entry["assisted"],
        "passed": not any(entry["errors"].values()),
        "arm": entry["arm"],
    }


def _score(role, question, cmd, now):
    ensure(cmd["nonce"] == question["nonce"] and cmd["paper"] == question["paper"])
    ensure(type(cmd["assisted"]) is bool)
    delta = instant(now) - instant(question["started"])
    ensure(timedelta() <= delta <= timedelta(days=1))
    ms = max(round(delta.total_seconds() * 1000), 1)
    result = onboard.grade(
        trial.submission(role, question["task"], cmd["paper"], cmd["answers"], ms)
    )
    hint = question["hint"]
    ensure(not hint or instant(question["started"]) <= instant(hint) <= instant(now))
    return {
        "fresh": question["fresh"],
        "started": question["started"],
        "task": question["task"],
        "arm": question["arm"],
        "errors": result["errors"],
        "at": now,
        "ms": ms,
        "assisted": cmd["assisted"] or bool(hint),
        "hint_ms": round((instant(now) - instant(hint)).total_seconds() * 1000)
        if hint
        else None,
    }


def _outcome(records, row, issue, correction):
    """Only a never-before-seen project after the feedback can count."""
    for record in records:
        task = record["task"]
        if (
            record["fresh"]
            and not record["assisted"]
            and issue in record["errors"]
            and task != row["task"]
            and instant(record["started"]) > instant(correction)
        ):
            return "repeated" if record["errors"][issue] else "corrected"
    return "pending"


def _curves(records):
    series = defaultdict(list)
    for r in records:
        skill = onboard.BANK[r["task"]][1]
        series[skill, "first" if r["fresh"] else "repeat"].append(r)

    def passed(x):
        return not x["assisted"] and not any(x["errors"].values())

    return [
        {
            "skill": skill,
            "group": group,
            "attempts": len(rs),
            "assisted": sum(x["assisted"] for x in rs),
            "independent": sum(passed(x) for x in rs),
            "first_ms": rs[0]["ms"],
            "latest_ms": rs[-1]["ms"],
            "first_errors": sum(rs[0]["errors"].values()),
            "latest_errors": sum(rs[-1]["errors"].values()),
        }
        for (skill, group), rs in series.items()
    ]


def _requests(ctx, state):
    recipient = ctx["actor"]
    for actor in ctx["editors"]:
        if actor == recipient:
            continue
        data = _profile(ctx, state, actor)
        for record in data.get("practice", []):
            for issue, note in record.get("notes", {}).items():
                if (
                    note["reviewer"] == identity(ctx, recipient)
                    and note["ticket"] == ctx["_tickets"][recipient]
                    and "given" not in note
                    and instant(ctx["now"]) < instant(note["until"])
                ):
                    yield record, issue, note


def _active_trial(person):
    return person.get("trial", {}).get("status") == "active"


def visible(ctx, state):
    actor = ctx["actor"]
    p = _profile(ctx, state, actor)
    role = p.get("role")
    live = p.get("open")
    item = p.get("trial")
    view = {
        "roles": list(trial.ROLES),
        "role": role,
        "observing": state.get("observing", False),
        "owner": actor in ctx["admins"],
    }
    if live:
        # Do not include sample solutions, old attempts, ratings or feedback in a test.
        page = trial.exercise(role, live["task"])
        if page["paper"] != live["paper"] or instant(ctx["now"]) - instant(
            live["started"]
        ) > timedelta(days=1):
            return {**view, "expired": True}
        view["question"] = {**page, "nonce": live["nonce"], "arm": live["arm"]}
        if live["arm"] == "B" and live["hint"]:
            view["question"]["guidance"] = trial.exercise(role, live["task"], "demo")[
                "stop"
            ]
        if _active_trial(p):
            view["round"] = {
                "position": len(item["entries"]) + 1,
                "total": len(trial.schedule(item["key"], role)),
                "origin": item["origin"],
            }
        return view
    # Only unresolved issues the caller was explicitly invited to review.
    view["requests"] = [
        {"ref": note["ref"], "issue": issue, "advice": ADVICE[issue]}
        for _, issue, note in _requests(ctx, state)
    ]
    if role:
        view["plan"] = onboard.plan(onboard.Route(role=role))["days"]
        view["tasks"] = [task for task, row in onboard.BANK.items() if row[0] == role]
        if p.get("demo"):
            view["demo"] = trial.exercise(role, p["demo"], "demo")
        records = [
            x for x in p.get("practice", []) if onboard.BANK[x["task"]][0] == role
        ]
        view["curves"] = _curves(records)
        if records:
            last = records[-1]
            view["last"] = _review(last)
            view["seek"] = [
                k
                for k, num in last["errors"].items()
                if num and not last.get("notes", {}).get(k)
            ]
            view["peers"] = [a for a in ctx["editors"] if a != actor]
        view["feedback"] = []
        for row in records:
            for issue, note in row.get("notes", {}).items():
                f = {
                    "task": row["task"],
                    "issue": issue,
                    "status": "waiting",
                    "ref": note["ref"],
                }
                if "given" in note:
                    f.update(
                        advice=ADVICE[issue],
                        mode=note["mode"],
                        status=_outcome(records, row, issue, note["given"]),
                    )
                elif instant(ctx["now"]) >= instant(note["until"]):
                    f["status"] = "expired"
                view["feedback"].append(f)
        view["available"] = [
            source
            for source in ORIGINS
            if not item
            and not p.get("already")
            and source + "." + role not in state.get("sealed", {})
            and (
                source == "simulated"
                or (state.get("observing") and role not in p.get("exposed", []))
            )
        ]
    if item:
        view["pilot"] = {
            "status": item["status"],
            "origin": item["origin"],
            "role": item["role"],
        }
        if item["status"] == "finished":
            view["pilot"]["rounds"] = [_review(r) for r in item["entries"]]
            view["pilot"]["until"] = item.get("until")
            view["pilot"]["may_allow"] = (
                "until" not in item
                and instant(item["finished"])
                <= instant(ctx["now"])
                < instant(item["finished"]) + TTL
                and item["origin"] + "." + item["role"] not in state.get("sealed", {})
            )
            view["pilot"]["consenting"] = bool(
                item.get("until") and instant(ctx["now"]) < instant(item["until"])
            )
    return view


def _paired(group):
    arms = {}
    times = {}
    for arm in "AB":
        runs = [
            [e for e in member["entries"] if e["arm"] == arm] for _, member in group
        ]
        times[arm] = [sum(e["ms"] for e in seq) for seq in runs]
        tasks = [e for seq in runs for e in seq]

        def ok(row):
            return not row["assisted"] and not any(row["errors"].values())

        def count(e, idx):
            return e["errors"][onboard.RUBRICS[onboard.BANK[e["task"]][1]][idx]]

        arms[arm] = {
            "independent_rate": round(
                sum(all(ok(e) for e in seq) for seq in runs) / len(runs), 4
            ),
            "errors_per_task": round(
                sum(any(e["errors"].values()) for e in tasks) / len(tasks), 4
            ),
            "omissions": sum(count(e, 0) for e in tasks),
            "wrong": sum(count(e, 1) for e in tasks),
            "median_ms": median(times[arm]),
            "helped_tasks": sum(e["assisted"] for e in tasks),
            "after_hint_ms": sum(e["hint_ms"] or 0 for e in tasks),
        }
    return {
        "participants": len(group),
        "arms": arms,
        "median_paired_B_minus_A_ms": median(
            b - a for a, b in zip(times["A"], times["B"], strict=True)
        ),
    }


def _report(ctx, state, cmd):
    ensure(
        ctx["actor"] in ctx["admins"]
        and cmd["authorized"] is True
        and cmd["origin"] in ORIGINS
    )
    now = instant(ctx["now"])
    by_role = defaultdict(list)
    for actor in ctx["editors"]:
        u = _profile(ctx, state, actor).get("trial", {})
        if (
            u.get("origin") == cmd["origin"]
            and u.get("status") == "finished"
            and u.get("until")
            and instant(u["finished"]) <= now < instant(u["until"])
        ):
            by_role[u["role"]].append((identity(ctx, actor), u))
    groups = []
    for role, group in sorted(by_role.items()):
        if len(group) < 5 or {u["entries"][0]["arm"] for _, u in group} != {"A", "B"}:
            continue
        # Freeze roster once per origin and role. A changed group is suppressed,
        # including after withdrawal, to avoid comparing two almost identical sets.
        key = cmd["origin"] + "." + role
        seal = fingerprint(sorted((actor, u["key"]) for actor, u in group))
        if state.setdefault("sealed", {}).setdefault(key, seal) != seal:
            continue
        groups.append({"role": role, **_paired(group)})
    return {
        "origin": cmd["origin"],
        "minimum_group": 5,
        "synthetic_tasks": True,
        "production_verified": False,
        "groups": groups,
    }


FIELDS = {
    "choose": {"role"},
    "demo": {"task"},
    "start": {"task"},
    "cancel": set(),
    "hint": {"nonce"},
    "submit": {"nonce", "paper", "answers", "assisted"},
    "ask": {"issue", "reviewer"},
    "retract": {"ref"},
    "advise": {"ref", "mode"},
    "host": {"enabled", "authorized"},
    "enroll": {"origin", "voluntary"},
    "consent": {"allow"},
    "report": {"origin", "authorized"},
}


def _run(ctx, state, cmd):
    action = cmd["action"]
    ensure(action in FIELDS and set(cmd) == FIELDS[action] | {"action"})
    who = ctx["actor"]
    key = identity(ctx, who)
    p = _profile(ctx, state, who)
    now = ctx["now"]
    at = instant(now)
    if action == "cancel":
        ensure(p.pop("open", None))
        if _active_trial(p):
            p["trial"]["status"] = "withdrawn"
            p["trial"]["entries"] = []
        return {"cancelled": True}
    if action == "submit":
        live = p["open"]
        entry = _score(p["role"], live, cmd, now)
        del p["open"]
        if not _active_trial(p):
            p.setdefault("practice", []).append(entry)
            return {"scored": True}
        batch = p["trial"]
        batch["entries"].append(entry)
        order = trial.schedule(batch["key"], p["role"])
        if len(batch["entries"]) == len(order):
            batch.update(status="finished", finished=now)
            return {"finished": True}
        arm, task = order[len(batch["entries"])]
        p["open"] = _issue(p, task, arm, now)
        return {"next": True}
    if action == "hint":
        q = p["open"]
        ensure(
            q["nonce"] == cmd["nonce"]
            and q["arm"] == "B"
            and q["hint"] is None
            and timedelta() <= at - instant(q["started"]) <= timedelta(days=1)
        )
        q["hint"] = now
        return {"used": True}
    ensure("open" not in p)
    if action == "report":
        return _report(ctx, state, cmd)
    if action == "host":
        ensure(
            who in ctx["admins"]
            and cmd["authorized"] is True
            and type(cmd["enabled"]) is bool
        )
        state["observing"] = cmd["enabled"]
        return {"observing": cmd["enabled"]}
    if action == "advise":
        ensure(cmd["mode"] in ("check", "handoff"))
        matches = [n for _, _, n in _requests(ctx, state) if n["ref"] == cmd["ref"]]
        ensure(len(matches) == 1)
        matches[0].update(given=now, mode=cmd["mode"])
        return {"sent": True}
    if action == "choose":
        ensure(cmd["role"] in trial.ROLES)
        if not p:
            old = state.get("people", {}).get(key, {})
            p = {
                "ticket": ctx["_tickets"][who],
                "already": bool(old),
            }
            state.setdefault("people", {})[key] = p
        p["role"] = cmd["role"]
        p.pop("demo", None)
        return {"chosen": True}
    role = p["role"]
    if action in ("demo", "start", "enroll"):
        if action == "enroll":
            origin = cmd["origin"]
            ensure(
                not p.get("trial")
                and not p["already"]
                and cmd["voluntary"] is True
                and origin in ORIGINS
            )
            ensure(
                origin == "simulated"
                or (state.get("observing") and role not in p.get("exposed", []))
            )
            ensure(origin + "." + role not in state.get("sealed", {}))
            # Block randomization balances order across consecutive arrivals.
            counts = state.setdefault("counts", {})
            bucket = origin + "." + role
            n = counts.get(bucket, 0)
            if n == 0:
                counts[bucket + "_offset"] = int(token_hex(1), 16) % 4
            i = (n + counts[bucket + "_offset"]) % 4
            counts[bucket] = n + 1
            session = f"{i % 2}{i // 2}" + token_hex(15)
            p["trial"] = {
                "origin": origin,
                "key": session,
                "role": role,
                "entries": [],
                "status": "active",
            }
            arm, task = trial.schedule(session, role)[0]
        else:
            task = cmd["task"]
            ensure(task in onboard.BANK and onboard.BANK[task][0] == role)
            arm = "practice"
        if role not in p.setdefault("exposed", []):
            p["exposed"].append(role)
        if action == "demo":
            p["demo"] = task
            return {"demo": True}
        ensure(action == "enroll" or len(p.get("practice", [])) < MAX_ATTEMPTS)
        p.pop("demo", None)
        p["open"] = _issue(p, task, arm, now)
        return {"started": True}
    if action == "consent":
        u = p["trial"]
        ensure(type(cmd["allow"]) is bool and u["status"] == "finished")
        if cmd["allow"]:
            ensure(
                "until" not in u
                and u["origin"] + "." + u["role"] not in state.get("sealed", {})
                and instant(u["finished"]) <= at < instant(u["finished"]) + TTL
            )
            u["until"] = (instant(u["finished"]) + TTL).isoformat()
        else:
            ensure(u.get("until"))
            u["until"] = None
        return {"granted": cmd["allow"]}
    if action == "ask":
        issue = cmd["issue"]
        peer = cmd["reviewer"]
        ensure(peer != who)
        record = next(
            r for r in reversed(p["practice"]) if onboard.BANK[r["task"]][0] == role
        )
        ensure(record["errors"].get(issue) and issue not in record.get("notes", {}))
        record.setdefault("notes", {})[issue] = {
            "reviewer": identity(ctx, peer),
            "ticket": ctx["_tickets"][peer],
            "ref": token_hex(16),
            "until": (at + TTL).isoformat(),
        }
        return {"requested": True}
    if action == "retract":
        for record in p.get("practice", []):
            for issue, note in record.get("notes", {}).items():
                if note["ref"] == cmd["ref"] and "given" not in note:
                    del record["notes"][issue]
                    return {"retracted": True}
        ensure(False)
    raise ValueError("invalid_action")


def run(ctx, state, cmd):
    try:
        return _run(ctx, state, cmd)
    except (KeyError, TypeError, StopIteration) as e:
        raise ValueError("invalid_or_out_of_scope") from e


def examples(ctx, state):
    if state.get("question") or state.get("expired"):
        return [{"label": "放弃本次作答", "cmd": {"action": "cancel"}}]
    return [
        {"label": r + "首周", "cmd": {"action": "choose", "role": r}}
        for r in trial.ROLES
    ]
