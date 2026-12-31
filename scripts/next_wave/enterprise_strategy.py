"""Evidence-bound decision support. Never infer a customer's decision or send a bid."""

from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_response import live, number, observer, strip, text
from forecast_io import ensure, instant
from guarded import digest

COMMANDS = {
    "start": "title due",
    "demo": "",
    "import_pursuit": "stamp",
    "bind_bid": "stamp",
    "competitor": "name",
    "criterion": "name weight threshold",
    "weights": "values",
    "cite": "label body quote expires",
    "withdraw_source": "ref reason",
    "stakeholder": "person role influence attitude ref",
    "introduce": "person via",
    "rate": "option criterion score kind ref rationale",
    "scenario": "values",
    "pressure": "",
    "gap_plan": "",
    "object": "person criterion question",
    "reply": "issue answer ref limit",
    "challenge": "issue stamp verdict note",
    "coach": "",
    "assign": "criterion owner title due ref",
    "complete": "task result ref",
    "replace_task": "task owner due reason ref",
    "submit": "decision summary",
    "review": "stamp verdict note",
    "brief": "",
    "reopen": "stamp reason",
    "archive": "reason",
    "result": "outcome winner criterion label body quote cause",
    "retrospect": "stamp lesson instruction",
}
READS = {"scenario", "pressure", "gap_plan", "coach", "brief"}
DECISIONS = ("推进", "暂缓", "退出")
ROLES = ("业务", "技术", "采购", "决策", "财务", "使用")


def _scope(ctx):
    return digest(["strategy.1", ctx["space"], ctx["project"], ctx["region"]])


def _name(value, limit=80):
    ensure(text(value, limit) == value.strip() and all(x.isprintable() for x in value))
    return value


def _unique(rows, label):
    _name(label)

    def clean(x):
        return "".join(normalize("NFKC", x).casefold().split())

    ensure(all(clean(item["name"]) != clean(label) for item in rows.values()))


def _after(ctx, due):
    now = instant(ctx["now"])
    ensure(now < instant(due) <= now + timedelta(days=1095))
    return due


def _current(ctx, s):
    if (
        not s.get("leader")
        or s["scope"] != _scope(ctx)
        or s["basis"] != ctx["basis"]
        or not live(ctx, s["leader"])
    ):
        return False
    if s["lead"]:
        p = ctx.get("_pursuit")
        if not p or any(s["lead"][k] != p.get(k) for k in s["lead"]):
            return False
    if s["bid"]:
        b = ctx.get("_response")
        if (
            not b
            or ctx.get("_bid_origin") != s["bid"]["origin"]
            or s["bid"]["data"] != b
        ):
            return False
    return True


def _evidence(ctx, s, key):
    proof = s["sources"].get(key)
    return bool(
        proof
        and not proof.get("removed")
        and live(ctx, proof)
        and instant(proof["at"]) <= instant(ctx["now"]) < instant(proof["expires"])
    )


def _fact(ctx, s, rate):
    return rate and rate["kind"] == "已核实" and _evidence(ctx, s, rate["ref"])


def _weights(s):
    return {k: c["weight"] for k, c in s["criteria"].items()}


def _check_weights(s, values):
    ensure(type(values) is dict and set(values) == set(s["criteria"]))
    ensure(sum(number(w, 1, 100) for w in values.values()) == 100)


def compare(ctx, s, weights=None):
    """Report a bounded weighted interval. Unknowns are neither points nor vetoes."""
    weights = _weights(s) if weights is None else weights
    complete = sum(weights.values()) == 100
    result = []
    gaps = []
    for oid in sorted(s["options"], key=lambda k: (k != "own", k != "stay", k)):
        opt = s["options"][oid]
        low = unknown = 0
        failures = []
        gates = []
        items = []
        for cid, criterion in s["criteria"].items():
            row = opt["scores"].get(cid)
            verified = bool(_fact(ctx, s, row))
            floor = criterion["threshold"]
            value = row["score"] if verified else None
            weight = weights[cid]
            label = "未核实"
            if not verified:
                unknown += weight
                if floor:
                    gates.append(cid)
                if row:
                    label = "推测" if row["kind"] == "推测" else "证据失效"
            else:
                low += value * weight
                label = "已核实"
                if value < floor:
                    failures.append(cid)
                    label = "未达标"
            if not verified or label == "未达标":
                gaps.append(
                    {
                        "option": oid,
                        "criterion": cid,
                        "weight": weight,
                        "mandatory": bool(floor),
                        "reason": label,
                        "question": f"请确认「{criterion['name']}」的验收口径，以及「{opt['name']}」的可核对记录。",
                    }
                )
            items.append(
                {
                    "criterion": cid,
                    "value": value,
                    "label": label,
                    "weight": weight,
                    "ref": row["ref"] if verified else None,
                    "rationale": row["rationale"]
                    if row and label != "证据失效"
                    else None,
                    "estimate": row["score"] if label == "推测" else None,
                }
            )
        result.append(
            {
                "option": oid,
                "name": opt["name"],
                "low": low / 5 if complete else None,
                "high": low / 5 + unknown if complete else None,
                "known": 100 - unknown if complete else None,
                "failed": failures,
                "gates": gates,
                "items": items,
            }
        )
    gaps.sort(
        key=lambda g: (
            not g["mandatory"],
            -g["weight"],
            g["option"] != "own",
            g["option"],
            g["criterion"],
        )
    )
    eligible = [r for r in result if not r["failed"]]
    leader = None
    if complete:
        for row in eligible:
            if not row["gates"] and all(
                row is peer or row["low"] > peer["high"] for peer in eligible
            ):
                leader = row["option"]
    return {
        "weights": weights,
        "complete": complete,
        "rows": result,
        "leader": leader,
        "gaps": gaps,
    }


def _pressure(matrix):
    ensure(matrix["complete"])
    own = matrix["rows"][0]
    rivals = sorted(
        (r for r in matrix["rows"][1:] if not r["failed"]),
        key=lambda x: (-x["high"], x["option"]),
    )
    if not rivals:
        return {"rival": None, "margin": None, "risks": []}
    peer = rivals[0]
    risks = []
    for ours, theirs in zip(own["items"], peer["items"], strict=True):
        high = 5 if theirs["value"] is None else theirs["value"]
        loss = (high - (ours["value"] or 0)) * ours["weight"] / 5
        if loss > 0:
            risks.append({"criterion": ours["criterion"], "loss": loss})
    return {
        "rival": peer["option"],
        "margin": round(own["low"] - peer["high"], 1),
        "risks": sorted(risks, key=lambda x: -x["loss"]),
        "own_blocked": bool(own["failed"] or own["gates"]),
    }


def _route(ctx, s):
    routes = []
    for key, p in s["people"].items():
        chain = [key]
        while s["people"][chain[-1]]["via"]:
            prev = s["people"][chain[-1]]["via"]
            ensure(prev not in chain)
            chain.append(prev)
        routes.append(
            {
                "person": key,
                "path": list(reversed(chain)),
                "influence": p["influence"],
                "verified": all(
                    _evidence(ctx, s, s["people"][i]["ref"]) for i in chain
                ),
                "ask": p["attitude"] in ("未知", "反对"),
            }
        )
    return sorted(routes, key=lambda r: (-r["influence"], r["person"]))


def _checked(ctx, s, obj):
    challenge = obj.get("challenge")
    return bool(
        challenge
        and challenge["verdict"] == "通过"
        and live(ctx, challenge)
        and challenge["by"] != s["leader"]["by"]
        and challenge["stamp"] == obj["reply"]["stamp"]
        and _evidence(ctx, s, obj["reply"]["ref"])
    )


def _tasks(ctx, s):
    tasks = []
    for k, v in s["tasks"].items():
        done = v.get("done")
        active = (
            live(ctx, v)
            and _evidence(ctx, s, v["ref"])
            and (not done or _evidence(ctx, s, done["ref"]))
        )
        tasks.append(
            {
                "id": k,
                "title": v["title"],
                "criterion": v["criterion"],
                "owner": v["by"],
                "due": v["due"],
                "done": bool(done),
                "result": done["result"] if done and active else None,
                "late": instant(done["at"] if done else ctx["now"]) > instant(v["due"]),
                "valid": active,
                "ref": v["ref"] if active else None,
                "receipt": done["ref"] if done and active else None,
            }
        )
    return tasks


def _coach(ctx, s, view):
    questions = [
        f"请向{r}负责人核对由谁决定通过，以及书面依据。"
        for r in ("决策", "技术")
        if not any(p["role"] == r for p in s["people"].values())
    ]
    for route in _route(ctx, s):
        if route["ask"] or not route["verified"]:
            p = s["people"][route["person"]]
            questions.append(f"向{p['name']}核实目前分歧和可接受的验证方式。")
    questions.extend(r["question"] for r in view["gaps"])
    questions.extend(
        o["question"] for o in s["issues"].values() if not _checked(ctx, s, o)
    )
    return {
        "questions": questions,
        "avoid": [
            o["reply"]["limit"]
            for o in s["issues"].values()
            if o.get("reply") and _evidence(ctx, s, o["reply"]["ref"])
        ]
        + [
            f"未获证明前，不能承诺达到「{s['criteria'][g['criterion']]['name']}」。"
            for g in view["gaps"]
            if g["option"] == "own"
        ],
        "committed": s["bid"]["data"]["commitments"] if s["bid"] else [],
    }


def _gates(ctx, s, decision, matrix):
    out = []
    if not matrix["complete"]:
        out.append("标准权重须合计 100%")
    if not s["people"] or not any(p["role"] == "决策" for p in s["people"].values()):
        out.append("待核对决策人")
    if any(not r["verified"] for r in _route(ctx, s)):
        out.append("决策关系需重新核实")
    if not s["issues"] or not all(_checked(ctx, s, x) for x in s["issues"].values()):
        out.append("待同事核实异议应答")
    tasks = _tasks(ctx, s)
    if not tasks or any(not t["valid"] for t in tasks):
        out.append("须有有效的跟进责任与依据")
    if any(not t["done"] and t["late"] for t in tasks):
        out.append("请先补齐逾期行动结果")
    if any(g["reason"] == "证据失效" for g in matrix["gaps"]):
        out.append("旧评分依据已失效")
    own = matrix["rows"][0]
    if decision == "推进" and (own["failed"] or own["gates"] or not own["known"]):
        out.append("我方门槛未过或缺少已核评分")
    if decision == "推进" and any(not t["done"] for t in tasks):
        out.append("推进前须记录本轮跟进结果")
    return out


def _seal(s):
    return digest(
        {
            k: s[k]
            for k in (
                "scope",
                "epoch",
                "basis",
                "title",
                "due",
                "lead",
                "bid",
                "leader",
                "criteria",
                "sources",
                "people",
                "options",
                "issues",
                "tasks",
                "proposal",
            )
        }
    )


def _approval_ok(ctx, s):
    approval = s.get("approval")
    if not approval or not live(ctx, approval) or approval["by"] == s["leader"]["by"]:
        return False
    return approval["stamp"] == s["seal"] == _seal(s) and not _gates(
        ctx, s, s["proposal"]["decision"], compare(ctx, s)
    )


def bridge(ctx, state):
    """Only a verified current strategy may influence another module."""
    if (
        not state
        or ctx["actor"] not in ctx["editors"]
        or not ctx["_tickets"].get(ctx["actor"])
        or not _current(ctx, state)
        or not _approval_ok(ctx, state)
    ):
        return None
    return {
        "id": state["seal"][:20],
        "stamp": state["seal"],
        "title": state["title"],
        "owner": state["leader"]["by"],
        # A past recommendation remains readable for win/loss review, but
        # cannot authorize a live milestone without an accepted handover.
        "expired": state["proposal"]["decision"] == "推进"
        and not state["bid"]
        and instant(ctx["now"]) >= instant(state["due"]),
        "decision": state["proposal"]["decision"],
        "summary": state["proposal"]["summary"],
    }


def _new(ctx, s, cmd):
    a = cmd["action"]
    ensure(not s.get("leader"))
    p = None
    if a == "import_pursuit":
        p = ctx["_pursuit"]
        ensure(
            p
            and cmd["stamp"] == p["stamp"]
            and p["owner"] == ctx["actor"]
            and not p["expired"]
        )
        p = {k: p[k] for k in ("id", "title", "owner", "stamp", "due")}
        title, due = p["title"], p["due"]
    else:
        ensure(ctx["actor"] in ctx["admins"])
        title, due = (
            (cmd["title"], cmd["due"])
            if a == "start"
            else (
                "智能质检 · 合成演练",
                (instant(ctx["now"]) + timedelta(days=10)).isoformat(),
            )
        )
    s.update(
        scope=_scope(ctx),
        epoch=1 + len(s.get("history", [])),
        leader=observer(ctx),
        title=text(title),
        due=_after(ctx, due),
        basis=ctx["basis"],
        lead=p,
        bid=None,
        criteria={},
        options={
            "own": {"name": "我方方案", "scores": {}},
            "stay": {"name": "维持现状", "scores": {}},
        },
        people={},
        sources={},
        issues={},
        tasks={},
        changes=[],
        demo=a == "demo",
    )
    if a == "demo":
        for c in training(ctx["now"], ctx["actor"]):
            _apply(ctx, s, c)


def training(now, actor):
    """Synthetic, role-owned exercise. Never prefill another person's decision."""
    due = (instant(now) + timedelta(days=1)).isoformat()
    expires = (instant(now) + timedelta(days=60)).isoformat()
    return [
        {"action": "competitor", "name": "备选集成商"},
        {"action": "criterion", "name": "交付周期", "weight": 60, "threshold": 3},
        {"action": "criterion", "name": "维护成本", "weight": 40, "threshold": 0},
        {
            "action": "cite",
            "label": "需求访谈纪要 · 第 2 段",
            "body": "项目负责人负责决策。项目负责人确认四周验收，交付周期评分我方 4 分、现状 1 分、备选集成商 3 分。",
            "quote": "项目负责人确认四周验收，交付周期评分我方 4 分、现状 1 分、备选集成商 3 分。",
            "expires": expires,
        },
        {
            "action": "stakeholder",
            "person": "项目负责人",
            "role": "决策",
            "influence": 5,
            "attitude": "未知",
            "ref": "E1",
        },
        {
            "action": "rate",
            "option": "own",
            "criterion": "C1",
            "score": 4,
            "kind": "已核实",
            "ref": "E1",
            "rationale": "现有排期满足四周",
        },
        {
            "action": "rate",
            "option": "stay",
            "criterion": "C1",
            "score": 1,
            "kind": "已核实",
            "ref": "E1",
            "rationale": "现有配置无法按期验收",
        },
        {
            "action": "rate",
            "option": "O3",
            "criterion": "C1",
            "score": 3,
            "kind": "已核实",
            "ref": "E1",
            "rationale": "确认原型通过",
        },
        {
            "action": "rate",
            "option": "own",
            "criterion": "C2",
            "score": 3,
            "kind": "推测",
            "ref": "",
            "rationale": "需核对运维报价",
        },
        {
            "action": "object",
            "person": "P1",
            "criterion": "C1",
            "question": "如果样本到得晚，还能四周内上线吗？",
        },
        {
            "action": "reply",
            "issue": "Q1",
            "answer": "先与双方确认样本齐套日期，再倒排验收。",
            "ref": "E1",
            "limit": "未核对齐套日期前，不承诺具体上线日。",
        },
        {
            "action": "assign",
            "ref": "E1",
            "criterion": "C1",
            "owner": actor,
            "title": "确认样本交接窗口",
            "due": due,
        },
        {
            "action": "complete",
            "task": "T1",
            "ref": "E1",
            "result": "已核对验收目标，仍待确认样本日",
        },
    ]


def _pending(ctx, s):
    return (
        s.get("seal")
        and live(ctx, s["proposal"])
        and s["proposal"]["by"] == s["leader"]["by"]
        and _seal(s) == s["seal"]
    )


def _archive(ctx, s, cmd):
    ensure(
        s.get("leader")
        and (
            ctx["actor"] in ctx["admins"]
            or live(ctx, s["leader"])
            and s["leader"]["by"] == ctx["actor"]
        )
    )
    history = s.pop("history", [])
    ensure(len(history) < 100)
    history.append(
        {
            "record": digest(s),
            "at": ctx["now"],
            "by": ctx["actor"],
            "reason": text(cmd["reason"]),
            "approval": s.get("seal"),
        }
    )
    s.clear()
    s.update(scope=_scope(ctx), history=history)


def _apply(ctx, s, c):
    a = c["action"]
    who = ctx["actor"]
    manager = who in ctx["admins"]
    if a in ("start", "import_pursuit", "demo"):
        return _new(ctx, s, c)
    if a == "archive":
        return _archive(ctx, s, c)
    ensure(_current(ctx, s))
    lead = s["leader"]["by"] == who
    if a == "reopen":
        ensure((lead or manager) and s["seal"] == c["stamp"])
        s["changes"].append(
            {
                "stamp": s.pop("seal"),
                "by": who,
                "at": ctx["now"],
                "reason": text(c["reason"]),
                "summary": s["proposal"]["summary"],
                "decision": s["proposal"]["decision"],
                "previous": digest([s.get("result"), s.get("lesson")]),
            }
        )
        s["epoch"] += 1
        for k in ("proposal", "approval", "result", "lesson"):
            s.pop(k, None)
        return
    if a == "review":
        ensure(
            not lead
            and not s.get("approval")
            and _pending(ctx, s)
            and c["stamp"] == s["seal"]
        )
        ensure(c["verdict"] in ("通过", "退回"))
        note = text(c["note"])
        if c["verdict"] == "退回":
            return _return(ctx, s, note)
        ensure(not _gates(ctx, s, s["proposal"]["decision"], compare(ctx, s)))
        ensure(
            instant(ctx["now"]) < instant(s["due"])
            or s["bid"]
            or s["proposal"]["decision"] != "推进"
        )
        s["approval"] = {**observer(ctx), "stamp": s["seal"], "note": note}
        return
    if a in ("brief", "result", "retrospect"):
        ensure(bridge(ctx, s))
        if a == "brief":
            return {"brief": _brief(ctx, s)}
        if a == "result":
            ensure(lead and not s.get("result") and c["criterion"] in s["criteria"])
            ensure(c["outcome"] in ("赢单", "输单", "取消"))
            quote = text(c["quote"], 500)
            body = text(c["body"], 4000)
            ensure(
                quote in body
                and not any(d["hash"] == digest(body) for d in s["sources"].values())
            )
            winner = c["winner"]
            ensure(
                (winner == "own" and c["outcome"] == "赢单")
                or (
                    winner in s["options"]
                    and winner != "own"
                    and c["outcome"] == "输单"
                )
                or (winner == "" and c["outcome"] == "取消")
            )
            result = {
                **observer(ctx),
                "winner": winner,
                "criterion": c["criterion"],
                "outcome": c["outcome"],
                "cause": text(c["cause"]),
                "proof": {
                    "label": _name(c["label"]),
                    "quote": quote,
                    "hash": digest(body),
                    "start": body.index(quote),
                },
            }
            result["stamp"] = digest([s["seal"], result])
            s["result"] = result
            return
        actual = s["result"]
        ensure(
            not lead
            and not s.get("lesson")
            and actual["stamp"] == c["stamp"]
            and live(ctx, actual)
        )
        predicted = s["proposal"]["forecast"]
        fit = (
            "无明确判断"
            if not predicted or not actual["winner"]
            else "吻合"
            if predicted == actual["winner"]
            else "偏差"
        )
        s["lesson"] = {
            **observer(ctx),
            "fit": fit,
            "lesson": text(c["lesson"]),
            "instruction": text(c["instruction"]),
            "stamp": actual["stamp"],
        }
        return
    if a in READS:
        matrix = compare(ctx, s)
        if a == "scenario":
            _check_weights(s, c["values"])
            return {"baseline": matrix, "scenario": compare(ctx, s, c["values"])}
        if a == "pressure":
            return {"pressure": _pressure(matrix)}
        if a == "gap_plan":
            return {"gaps": matrix["gaps"]}
        return {"coach": _coach(ctx, s, matrix)}
    ensure(not s.get("seal"))
    if a == "challenge":
        issue = s["issues"][c["issue"]]
        ensure(
            not lead
            and issue["reply"]["stamp"] == c["stamp"]
            and "challenge" not in issue
            and _evidence(ctx, s, issue["reply"]["ref"])
        )
        ensure(c["verdict"] in ("通过", "退回"))
        issue["challenge"] = {
            **observer(ctx),
            "stamp": c["stamp"],
            "verdict": c["verdict"],
            "note": text(c["note"]),
        }
        return
    if a == "complete":
        task = s["tasks"][c["task"]]
        ensure(
            not task.get("done")
            and task["by"] == who
            and live(ctx, task)
            and _evidence(ctx, s, task["ref"])
            and _evidence(ctx, s, c["ref"])
        )
        task["done"] = {"result": text(c["result"]), "at": ctx["now"], "ref": c["ref"]}
        return
    ensure(lead)
    if a == "bind_bid":
        b = ctx["_response"]
        origin = s["lead"]["stamp"] if s["lead"] else ctx["basis"]
        ensure(
            not s["bid"]
            and b
            and b["stamp"] == c["stamp"]
            and ctx.get("_bid_origin") == origin
        )
        s["bid"] = {"origin": origin, "data": deepcopy(b)}
    elif a == "competitor":
        _unique(s["options"], c["name"])
        ensure(len(s["options"]) < 10)
        s["options"]["O" + str(len(s["options"]) + 1)] = {
            "name": c["name"],
            "scores": {},
        }
    elif a == "criterion":
        _unique(s["criteria"], c["name"])
        ensure(len(s["criteria"]) < 16)
        s["criteria"]["C" + str(len(s["criteria"]) + 1)] = {
            "name": c["name"],
            "weight": number(c["weight"], 1, 100),
            "threshold": number(c["threshold"], 0, 5),
        }
    elif a == "weights":
        _check_weights(s, c["values"])
        for key, value in c["values"].items():
            s["criteria"][key]["weight"] = value
    elif a == "cite":
        ensure(len(s["sources"]) < 100)
        body = text(c["body"], 4000)
        quote = text(c["quote"], 500)
        ensure(quote in body)
        ensure(
            all(
                d["hash"] != digest(body)
                or d.get("removed")
                or not _evidence(ctx, s, k)
                for k, d in s["sources"].items()
            )
        )
        s["sources"]["E" + str(len(s["sources"]) + 1)] = {
            **observer(ctx),
            "label": _name(c["label"]),
            "quote": quote,
            "hash": digest(body),
            "start": body.index(quote),
            "expires": _after(ctx, c["expires"]),
        }
    elif a == "withdraw_source":
        ref = s["sources"][c["ref"]]
        ensure(not ref.get("removed"))
        ref["removed"] = {"reason": text(c["reason"]), "at": ctx["now"]}
    elif a == "stakeholder":
        _name(c["person"])
        ensure(
            c["role"] in ROLES
            and c["attitude"] in ("支持", "未知", "中立", "反对")
            and _evidence(ctx, s, c["ref"])
        )
        matches = [k for k, r in s["people"].items() if r["name"] == c["person"]]
        if not matches:
            _unique(s["people"], c["person"])
        ensure(matches or len(s["people"]) < 40)
        key = matches[0] if matches else "P" + str(len(s["people"]) + 1)
        s["people"][key] = {
            "name": c["person"],
            "role": c["role"],
            "influence": number(c["influence"], 1, 5),
            "attitude": c["attitude"],
            "ref": c["ref"],
            "via": s["people"].get(key, {}).get("via"),
        }
        if matches:
            for issue in s["issues"].values():
                if issue["person"] == key:
                    issue.pop("challenge", None)
    elif a == "introduce":
        row = s["people"][c["person"]]
        ensure(c["via"] == "" or c["via"] in s["people"])
        row["via"] = c["via"] or None
        _route(ctx, s)
    elif a == "rate":
        row = s["options"][c["option"]]
        ensure(c["kind"] in ("已核实", "推测") and c["criterion"] in s["criteria"])
        ref = c["ref"]
        ensure(
            (c["kind"] == "已核实" and _evidence(ctx, s, ref))
            or (c["kind"] == "推测" and ref == "")
        )
        row["scores"][c["criterion"]] = {
            "kind": c["kind"],
            "score": number(c["score"], 0, 5),
            "ref": ref,
            "rationale": text(c["rationale"]),
        }
    elif a == "object":
        ensure(
            c["person"] in s["people"]
            and c["criterion"] in s["criteria"]
            and len(s["issues"]) < 50
        )
        s["issues"]["Q" + str(len(s["issues"]) + 1)] = {
            "person": c["person"],
            "criterion": c["criterion"],
            "question": text(c["question"]),
        }
    elif a == "reply":
        issue = s["issues"][c["issue"]]
        ensure(_evidence(ctx, s, c["ref"]))
        issue["revision"] = issue.get("revision", 0) + 1
        proposal = {
            "ref": c["ref"],
            "answer": text(c["answer"]),
            "limit": text(c["limit"]),
        }
        issue["reply"] = {
            **proposal,
            "stamp": digest([issue["question"], proposal, issue["revision"]]),
        }
        issue.pop("challenge", None)
    elif a == "assign":
        ensure(c["criterion"] in s["criteria"] and len(s["tasks"]) < 100)
        s["tasks"]["T" + str(len(s["tasks"]) + 1)] = {
            **observer(ctx, c["owner"]),
            "ref": c["ref"],
            "criterion": c["criterion"],
            "title": text(c["title"]),
            "due": _after(ctx, c["due"]),
        }
    elif a == "replace_task":
        task = s["tasks"][c["task"]]
        ensure(
            not task.get("done")
            or not live(ctx, task)
            or not _evidence(ctx, s, task["ref"])
            or not _evidence(ctx, s, task["done"]["ref"])
        )
        history = task.get("prior", []) + [
            {
                "reason": text(c["reason"]),
                "by": task["by"],
                "due": task["due"],
                "at": ctx["now"],
            }
        ]
        s["tasks"][c["task"]] = {
            **observer(ctx, c["owner"]),
            "ref": c["ref"],
            "title": task["title"],
            "due": _after(ctx, c["due"]),
            "criterion": task["criterion"],
            "prior": history,
        }
    elif a == "submit":
        decision = c["decision"]
        matrix = compare(ctx, s)
        ensure(decision in DECISIONS and not _gates(ctx, s, decision, matrix))
        ensure(
            instant(ctx["now"]) < instant(s["due"]) or s["bid"] or decision != "推进"
        )
        s["proposal"] = {
            **observer(ctx),
            "decision": decision,
            "summary": text(c["summary"]),
            "forecast": matrix["leader"],
        }
        s["seal"] = _seal(s)
    else:
        raise ValueError("unknown_action")


def _return(ctx, s, note):
    s["changes"].append(
        {"stamp": s.pop("seal"), "by": ctx["actor"], "at": ctx["now"], "reason": note}
    )
    s["epoch"] += 1
    s.pop("proposal")


def _brief(ctx, s):
    matrix = compare(ctx, s)
    return {
        "strategy": bridge(ctx, s),
        "matrix": matrix,
        "meeting": _coach(ctx, s, matrix),
        "tasks": _tasks(ctx, s),
        "sources": {
            k: {"quote": r["quote"], "label": r["label"], "hash": r["hash"]}
            for k, r in s["sources"].items()
            if _evidence(ctx, s, k)
        },
        "responses": [
            {"question": r["question"], **r["reply"]} for r in s["issues"].values()
        ],
        "generated": ctx["now"],
        "internal_only": True,
        "submitted": False,
    }


def run(ctx, state, cmd):
    try:
        observer(ctx)
        if state:
            ensure(state["scope"] == _scope(ctx))
        action = cmd["action"]
        ensure(action in COMMANDS and set(cmd) == {"action", *COMMANDS[action].split()})
        if action in ("assign", "replace_task"):
            ensure(cmd["owner"] in ctx["editors"] and _evidence(ctx, state, cmd["ref"]))
        work = deepcopy(state)
        if action not in READS:
            ensure(not ctx.get("readonly"))
        data = _apply(ctx, work, deepcopy(cmd)) or {}
        if action not in READS:
            work.setdefault("audit", []).append(
                {
                    "by": ctx["actor"],
                    "at": ctx["now"],
                    "action": action,
                    "digest": digest(cmd),
                }
            )
            state.clear()
            state.update(work)
        return {"action": action, "submitted": False, **strip(data)}
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError("invalid_strategy_operation") from None


def visible(ctx, state):
    observer(ctx)
    if not state:
        return {}
    ensure(state["scope"] == _scope(ctx))
    if not state.get("leader"):
        return {}
    if not _current(ctx, state):
        return {
            "title": "已失效策略",
            "phase": "stale",
            "owner": None,
            "due": None,
            "tasks": [],
            "blockers": ["项目依据或授权已改变，请管理员归档后重新核实。"],
        }
    s = state
    matrix = compare(ctx, s)
    decision = s.get("proposal", {}).get("decision", "推进")
    blockers = _gates(ctx, s, decision, matrix)
    handoff = bridge(ctx, state)
    approved = bool(handoff)
    if s.get("approval") and not approved:
        blockers.append("复核身份或依据失效，须撤回重审")
    phase = "approved" if approved else "review" if s.get("seal") else "draft"
    if approved and s.get("result"):
        phase = "outcome"
        if s.get("lesson") and live(ctx, s["lesson"]):
            phase = "closed"
        elif s.get("lesson"):
            blockers.append("复盘人授权已改变，须撤回重审")
    permit = ctx["actor"] == s["leader"]["by"]
    pending = instant(ctx["now"]) < instant(s["due"]) or bool(s["bid"])
    if phase in ("draft", "review") and not pending and decision == "推进":
        blockers.append("已过项目截止，只可暂缓或退出")
    options = {k: {"name": r["name"]} for k, r in s["options"].items()}
    can_bind = ctx.get("_response") and ctx.get("_bid_origin") == (
        s["lead"]["stamp"] if s["lead"] else s["basis"]
    )
    sources = {}
    for key, proof in s["sources"].items():
        if _evidence(ctx, s, key):
            sources[key] = {**strip(proof), "current": True}
        else:
            sources[key] = {"label": "失效依据", "current": False}
    issues = strip(s["issues"])
    for key, row in issues.items():
        row["passed"] = _checked(ctx, s, s["issues"][key])
        if row.get("reply") and not _evidence(ctx, s, row["reply"]["ref"]):
            row["reply"] = {"invalid": True}
    return {
        "title": s["title"],
        "due": s["due"],
        "owner": s["leader"]["by"],
        "is_owner": permit,
        "phase": phase,
        "blockers": blockers,
        "tasks": _tasks(ctx, s),
        "approved": approved,
        "expired": bool(handoff and handoff["expired"]),
        "needs_reopen": bool(s.get("approval") and not approved),
        "round": s["epoch"],
        "demo": s["demo"],
        "origin": "商机资格" if s["lead"] else "单独立案",
        "sources": sources,
        "options": options,
        "criteria": strip(s["criteria"]),
        "choices": matrix,
        "routes": _route(ctx, s),
        "people": strip(s["people"]),
        "issues": issues,
        "intent": strip(s.get("proposal")),
        "seal": s.get("seal"),
        "prior": strip(s["changes"]),
        "review": strip(s.get("approval")) if approved else None,
        "result": strip(s.get("result")) if approved else None,
        "lesson": strip(s["lesson"]) if phase == "closed" else None,
        "can_bind": ctx["_response"]["stamp"] if can_bind and not s["bid"] else None,
        "commitments": s["bid"]["data"]["commitments"] if s["bid"] else [],
        "permitted": [
            d
            for d in DECISIONS
            if not _gates(ctx, s, d, matrix) and (d != "推进" or pending)
        ],
    }


def examples(ctx, s):
    menu = []

    def add(caption, action, **kwargs):
        menu.append({"label": caption, "cmd": dict(action=action, **kwargs)})

    actor = ctx["actor"]
    admin = actor in ctx["admins"]

    def after(days):
        return (
            (instant(ctx["now"]) + timedelta(days=days))
            .replace(microsecond=0)
            .isoformat()
        )

    if not s:
        p = ctx.get("_pursuit")
        if (
            p
            and p["owner"] == actor
            and not p.get("expired")
            and instant(ctx["now"]) < instant(p["due"])
        ):
            add("从已核商机立案", "import_pursuit", stamp=p["stamp"])
        if admin:
            add("载入策略演练", "demo")
            add("新建独立策略", "start", title=ctx["_source"]["title"], due=after(15))
        return menu
    if admin or s["owner"] == actor:
        add("归档策略", "archive", reason="")
    if s["phase"] == "stale":
        return menu
    own = s["is_owner"]
    matrix = s["choices"]
    criteria = s["criteria"]
    add("生成演练提纲", "coach")
    add("查看补证顺序", "gap_plan")
    if matrix["complete"]:
        add("逆风压力测试", "pressure")
    if criteria:
        add("比较替代权重", "scenario", values=matrix["weights"])
    if s["seal"]:
        stamp = s["seal"]
        if own or admin:
            add("撤回并重拟", "reopen", stamp=stamp, reason="")
        if not own and s["phase"] == "review" and not s.get("needs_reopen"):
            if not s["blockers"]:
                add("核准策略", "review", stamp=stamp, verdict="通过", note="")
            if not s["approved"]:
                add("退回策略", "review", stamp=stamp, verdict="退回", note="")
        if s["approved"]:
            add("查看核准简报", "brief")
            if own and not s["result"]:
                add(
                    "登记实际结果",
                    "result",
                    outcome="输单",
                    winner="stay",
                    criterion=next(iter(criteria)),
                    label="",
                    body="",
                    quote="",
                    cause="",
                )
            if not own and s["phase"] == "outcome":
                add(
                    "复核输赢归因",
                    "retrospect",
                    stamp=s["result"]["stamp"],
                    lesson="",
                    instruction="",
                )
        return menu
    refs = [k for k, v in s["sources"].items() if v["current"]]
    ref = refs[0] if refs else ""
    for key, row in s["issues"].items():
        reply = row.get("reply")
        if own and ref:
            add("起草回应", "reply", issue=key, answer="", ref=ref, limit="")
        if not own and reply and not reply.get("invalid") and not row.get("challenge"):
            add(
                "独立挑战",
                "challenge",
                issue=key,
                stamp=reply["stamp"],
                verdict="退回",
                note="",
            )
    for t in s["tasks"]:
        if ref and t["owner"] == actor and t["valid"] and not t["done"]:
            add("回填行动结果", "complete", task=t["id"], result="", ref=ref)
        if own and ref and (not t["valid"] or not t["done"]):
            add(
                "改派并重新核实",
                "replace_task",
                task=t["id"],
                ref=ref,
                owner=actor,
                due=after(2),
                reason="",
            )
    if not own:
        return menu
    if s["can_bind"]:
        add("核对签收承诺", "bind_bid", stamp=s["can_bind"])
    if s["permitted"]:
        add("申请会审", "submit", decision=s["permitted"][0], summary="")
    add("增加竞选方案", "competitor", name="")
    add(
        "登记买方标准",
        "criterion",
        name="",
        weight=max(1, 100 - sum(matrix["weights"].values())),
        threshold=0,
    )
    if criteria:
        add("调整正式权重", "weights", values=matrix["weights"])
    add("摘录评估依据", "cite", label="", body="", quote="", expires=after(60))
    if ref:
        add("撤回依据", "withdraw_source", ref=ref, reason="")
        add(
            "核实决策角色",
            "stakeholder",
            person="",
            role="决策",
            influence=5,
            attitude="未知",
            ref=ref,
        )
    person = next(iter(s["people"]), "")
    if person:
        add("更新引荐关系", "introduce", person=person, via="")
    if criteria:
        cid = next(iter(criteria))
        add(
            "评估方案",
            "rate",
            option="own",
            criterion=cid,
            score=3,
            kind="已核实" if ref else "推测",
            ref=ref,
            rationale="",
        )
        if person:
            add("登记异议", "object", person=person, criterion=cid, question="")
        if ref:
            add(
                "安排下一步",
                "assign",
                ref=ref,
                criterion=cid,
                owner=actor,
                title="",
                due=after(2),
            )
    return menu
