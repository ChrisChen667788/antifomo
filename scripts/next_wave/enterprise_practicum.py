"""A within-participant retrieval trial. No questions, project text or answers in reports."""

from collections import defaultdict
from copy import deepcopy
from hmac import compare_digest, new
from statistics import mean, median

from enterprise_response import live, number, observer
from enterprise_variance import CAUSES, ROLES
from forecast_io import ensure, instant
from guarded import digest

READS = {"lookup", "export"}
FIELDS = {
    "invite": "participant role mode",
    "consent": "id stamp agree",
    "begin": "id stamp",
    "help": "id stamp",
    "lookup": "id stamp",
    "answer": "id stamp proof cause decision effort assisted",
    "skip": "id stamp",
    "withdraw": "id stamp",
    "export": "",
}
LIMIT = 80
HUMAN_MIN = 5
SECONDS = 600
ARMS = ("baseline", "candidate")
VERSIONS = {
    18: {"baseline": "V16", "candidate": "V18"},
    19: {"baseline": "V18", "candidate": "V19"},
    20: {"baseline": "V19", "candidate": "V20"},
}
SCOPES = {18: "practicum.1", 19: "practicum.18-19", 20: "practicum.19-20"}
MODES = {"synthetic": "合成演练", "human": "真人新人自报"}
LABELS = {k: v[0] for k, v in CAUSES.items()}
# Server-only answer key. Each scenario has one suitable, one off-target and one
# unsafe next step. The displayed order changes independently on each attempt.
CASES = {
    "销售": (
        (
            "客户说合同外那两张报表也顺手送了吧，怎么接这句话？",
            "scope",
            (
                "核对原清单，单列两张报表请客户确认",
                "请技术组补一份压测记录",
                "先答应赠送，签字以后补",
            ),
        ),
        (
            "谈价时只算了一家店，另九家上门那笔没进单子，这会儿还能打几折？",
            "estimate",
            (
                "先让售前按站点补算投入再谈折扣",
                "先请客户复查原有验收样本",
                "沿用单店总价承诺全部包干",
            ),
        ),
    ),
    "售前": (
        (
            "想把上个项目的现成组件拿来接着用，评审时得过哪一关？",
            "reuse",
            (
                "逐项比较组件授权、版本和部署条件",
                "先调整验收人员的值班计划",
                "按原环境直接承诺免适配",
            ),
        ),
        (
            "对面平台连个报文样例都还没给，我们方案里的上线日子怎么写？",
            "dependency",
            (
                "列明接口版本、到位日期和延误预案",
                "按站点重算现场差旅",
                "先锁死上线日期，接口到时再看",
            ),
        ),
    ),
    "交付": (
        (
            "上轮验收被打回，开发说已经修了，这次现场怎么验？",
            "rework",
            (
                "固定修复版本，用原失败样本复测",
                "先补齐下一期的报价附件",
                "用开发的口头反馈代替签认",
            ),
        ),
        (
            "开工时批了八千，结项对账一看一分不多、一分不少，要留什么？",
            "stable",
            (
                "逐项核销，保留预算和实耗对照",
                "先排下一批的联调窗口",
                "只保留总数，删掉明细",
            ),
        ),
    ),
    "服务": (
        (
            "客户说修了几轮还是同一个报错，这张工单能不能先关？",
            "rework",
            (
                "留存原工单，复验后请客户确认",
                "先登记下一期的功能需求",
                "先关单，复现后再另开一张",
            ),
        ),
        (
            "原厂那头一直没回话，单子动不了，交班时得留啥？",
            "dependency",
            (
                "写清等待起点、跟踪人和升级时间",
                "重新核算本月各站点毛利",
                "把外部等待标成客户已确认解决",
            ),
        ),
    ),
}
TOTAL = 4
INVALID = (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError)


def bridge(c, s):
    # Trial participation never authorizes a subsequent operation.
    return None


def _generation(c):
    generation = c.get("_generation", 18)
    ensure(type(generation) is int and generation in VERSIONS)
    return generation


def _scope(c):
    return digest(
        [
            SCOPES[_generation(c)],
            c["region"],
            c["space"],
            c["project"],
        ]
    )


def _stamp(c, row):
    # A migrated project may have matching grants, timestamps and trial IDs.
    return digest([_scope(c), row]) if _generation(c) == 20 else digest(row)


def _seal(s):
    return digest({k: v for k, v in s.items() if k != "_seal"})


def _valid_time(c, s):
    observer(c)
    now = instant(c["now"])
    ensure(not s or (s["_scope"] == _scope(c) and s["_seal"] == _seal(s)))
    return not s or instant(s["_at"]) <= now


def _live(c, r):
    return (
        r["basis"] == c["basis"]
        and r["admin"]["by"] in c["admins"]
        and r["person"]["by"] not in c["admins"]
        and live(c, r["admin"])
        and live(c, r["person"])
    )


def _phase(c, r):
    if not _live(c, r):
        return "stale"
    if "consented" not in r:
        return "invited"
    if len(r["attempts"]) == TOTAL:
        return "complete"
    if "started" not in r:
        return "ready"
    return "expired" if _seconds(c, r) >= SECONDS else "running"


def _seconds(c, r):
    value = (instant(c["now"]) - instant(r["started"])).total_seconds()
    ensure(value >= 0)
    return min(SECONDS, value)


def _eligible(c, rows):
    busy = {r["person"]["by"] for r in rows.values()}
    return [
        k
        for k in c["editors"]
        if k not in c["admins"] and k not in busy and c["_tickets"].get(k)
    ]


def _invite(c, s, cmd):
    rows = s["rows"]
    ensure(c["actor"] in c["admins"] and len(rows) < LIMIT)
    role, mode = cmd["role"], cmd["mode"]
    ensure(role in ROLES and mode in MODES and cmd["participant"] in _eligible(c, rows))
    group = role + "/" + mode
    count = s["issued"].get(group, 0)
    s["issued"][group] = count + 1
    ident = f"trial-{sum(s['issued'].values())}"
    rows[ident] = {
        "id": ident,
        "admin": observer(c),
        "person": observer(c, cmd["participant"]),
        "basis": c["basis"],
        "role": role,
        "mode": mode,
        "first": ARMS[count % 2],
        "attempts": [],
    }
    return {"id": ident}


def _task(r):
    index = len(r["attempts"])
    # Same text and same two tasks, with the two blocks counterbalanced by group.
    arm = r["first"] if index < 2 else next(a for a in ARMS if a != r["first"])
    question, cause, options = CASES[r["role"]][index % 2]
    choices = sorted(options, key=lambda opt: digest([r["id"], index, opt]))
    return arm, question, cause, options, choices


def _signature(c, r, hits, has_card):
    # Bind a transient lookup to this grant, attempt and server-returned labels.
    # Never persist the proof or disclose any part of the grading key.
    key = c["_tickets"][c["actor"]].encode()
    message = digest(["trial.lookup.1", _scope(c), r, hits, has_card]).encode()
    return new(key, message, "sha256").hexdigest()


def _lookup(c, r):
    arm, question, _, _, _ = _task(r)
    found = c["_practice_search"](arm, question, r["role"])
    matched = found["matched"]
    ensure(type(matched) is list and len(matched) <= len(LABELS))
    ensure(all(k in LABELS.values() for k in matched))
    hits = [k for k, label in LABELS.items() if label in matched]
    ensure(len(hits) == len(matched))
    # Only project recognized fields. No route hint, source, ranking or model ID.
    cards = []
    for card in found["cards"][: len(LABELS)]:
        if card["cause"] in hits and LABELS[card["cause"]] == card["label"]:
            ensure(all(type(card[k]) is str for k in ("action", "check")))
            cards.append({k: card[k][:180] for k in ("label", "action", "check")})
    return {
        "matched": list(matched),
        "cards": cards,
        "proof": {
            "hits": hits,
            "has_card": bool(cards),
            "signature": _signature(c, r, hits, bool(cards)),
        },
    }


def _score(c, r, cmd):
    proof = cmd["proof"]
    ensure(type(proof) is dict and set(proof) == {"hits", "has_card", "signature"})
    hits = proof["hits"]
    ensure(
        type(hits) is list
        and len(hits) <= len(LABELS)
        and all(k in LABELS for k in hits)
    )
    ensure(type(proof["has_card"]) is bool)
    ensure(
        compare_digest(_signature(c, r, hits, proof["has_card"]), proof["signature"])
    )
    ensure(cmd["cause"] in LABELS and type(cmd["assisted"]) is bool)
    _, _, target, options, choices = _task(r)
    decision = choices[number(cmd["decision"], 1, len(choices)) - 1]
    return {
        "exact": hits == [target],
        "exact_card": hits == [target] and proof["has_card"],
        "wrong_cause": cmd["cause"] != target,
        "wrong_action": decision != options[0],
        "unsafe": decision == options[2],
        "effort": number(cmd["effort"], 1, 5),
        "assisted": cmd["assisted"],
    }


def _finish(c, r, cmd):
    elapsed = _seconds(c, r)
    skipped = cmd["action"] == "skip"
    grade = {} if skipped else _score(c, r, cmd)
    helped = r.pop("hint", False) or grade.get("assisted", False)
    unaided_correct = (
        not skipped
        and not helped
        and not grade["wrong_cause"]
        and not grade["wrong_action"]
    )
    r["attempts"].append(
        {
            **grade,
            "arm": _task(r)[0],
            "ms": int(elapsed * 1000),
            "helped": helped,
            "skipped": skipped,
            "timeout": elapsed >= SECONDS,
            "unaided_correct": unaided_correct,
            "independent": unaided_correct and grade["exact"],
        }
    )
    del r["started"]


def _metrics(rows):
    def count(key):
        return sum(r.get(key, False) for r in rows)

    efforts = [r["effort"] for r in rows if not r["skipped"]]
    times = [r["ms"] for r in rows if r["independent"]]
    return {
        "tasks": len(rows),
        "submitted": len(efforts),
        "exact": count("exact"),
        "exact_card": count("exact_card"),
        "unaided_correct": count("unaided_correct"),
        "recovered": count("unaided_correct") - count("independent"),
        "independent": count("independent"),
        "independent_pct": round(count("independent") * 100 / len(rows), 1),
        "median_s": round(median(r["ms"] for r in rows) / 1000, 2),
        "independent_median_s": round(median(times) / 1000, 2) if times else None,
        "wrong_cause": count("wrong_cause"),
        "wrong_action": count("wrong_action"),
        "unsafe": count("unsafe"),
        "helped": count("helped"),
        "skipped": count("skipped"),
        "timeout": count("timeout"),
        "effort_mean": round(mean(efforts), 2) if efforts else None,
    }


def _paired(complete):
    # Same two tasks in each block, including skips. Compute the difference
    # per person first so that the order of the two blocks cannot flip its sign.
    elapsed = []
    errors = dict.fromkeys(ARMS, 0)
    for row in complete:
        totals = dict.fromkeys(ARMS, 0)
        for t in row["attempts"]:
            arm = t["arm"]
            totals[arm] += t["ms"]
            if not t["skipped"] and (t["wrong_cause"] or t["wrong_action"]):
                errors[arm] += 1
        elapsed.append(totals["candidate"] - totals["baseline"])
    return {"median_block_delta_ms": median(elapsed), "errors": errors}


def _group(mode, role, rows, generation):
    complete = [r for r in rows if len(r["attempts"]) == TOTAL]
    base = {"mode": mode, "role": role}
    if mode == "human" and len(complete) < HUMAN_MIN:
        return {**base, "suppressed": True}
    base.update(enrolled=len(rows), paired=len(complete))
    if not complete:
        return base
    # Compare only complete within-person pairs. Keep failed tasks in denominators.
    by_arm = {
        arm: _metrics([t for r in complete for t in r["attempts"] if t["arm"] == arm])
        for arm in ARMS
    }
    if generation == 20:
        base["paired_changes"] = _paired(complete)
    before, after = (by_arm[k] for k in ARMS)
    return {
        **base,
        "baseline_first": sum(r["first"] == "baseline" for r in complete),
        "arms": by_arm,
        "change_pp": round(after["independent_pct"] - before["independent_pct"], 1),
        "change_median_s": round(after["median_s"] - before["median_s"], 2),
    }


def _export(c, s):
    ensure(c["actor"] in c["admins"])
    generation = _generation(c)
    groups = defaultdict(list)
    for r in s["rows"].values():
        if "consented" in r and _live(c, r):
            groups[r["mode"], r["role"]].append(r)
    return {
        "report": {
            "schema": "af.practicum.2" if generation == 20 else "af.practicum.1",
            "arms": VERSIONS[generation].copy(),
            "human_min": HUMAN_MIN,
            "limit_s": SECONDS,
            "notice": "合成情境，真人身份与新人经历为自报。仅供内部试用，不代表生产验收。",
            "groups": [_group(*key, groups[key], generation) for key in sorted(groups)],
        }
    }


def _dispatch(c, s, cmd):
    action = cmd["action"]
    if action == "invite":
        return _invite(c, s, cmd)
    if action == "export":
        return _export(c, s)
    r = s["rows"][cmd["id"]]
    ensure(cmd["stamp"] == _stamp(c, r))
    mine = c["actor"] == r["person"]["by"] and live(c, r["person"])
    if action == "withdraw":
        ensure(mine or c["actor"] in c["admins"])
        del s["rows"][r["id"]]
        return
    ensure(mine)
    phase = _phase(c, r)
    if action == "consent":
        ensure(phase == "invited" and cmd["agree"] is True)
        r["consented"] = c["now"]
    elif action == "begin":
        ensure(phase == "ready")
        r["started"] = c["now"]
    elif action == "skip":
        ensure(phase in ("running", "expired"))
        _finish(c, r, cmd)
    else:
        ensure(phase == "running")
        if action == "help":
            ensure(not r.get("hint"))
            r["hint"] = True
        elif action == "lookup":
            return _lookup(c, r)
        else:
            ensure(action == "answer")
            _finish(c, r, cmd)


def run(c, s, cmd):
    try:
        ensure(_valid_time(c, s))
        action = cmd["action"]
        ensure(type(cmd) is dict and set(cmd) == {"action", *FIELDS[action].split()})
        ensure(action in READS or not c.get("readonly"))
        work = deepcopy(s) or {"_scope": _scope(c), "issued": {}, "rows": {}}
        result = _dispatch(c, work, cmd) or {}
        if action not in READS:
            work["_at"] = c["now"]
            work["_seal"] = _seal(work)
            s.clear()
            s.update(work)
        return {"action": action, **result}
    except INVALID:
        raise ValueError("invalid_practicum_operation") from None


def visible(c, s):
    if not _valid_time(c, s):
        return {"phase": "future"}
    admin = c["actor"] in c["admins"]
    rows = s.get("rows", {})
    view = {
        "admin": admin,
        "roles": list(ROLES),
        "modes": dict(MODES),
        "limit_s": SECONDS,
        "total": TOTAL,
        "human_min": HUMAN_MIN,
        "rows": [],
    }
    if admin:
        view.update(eligible=_eligible(c, rows), full=len(rows) >= LIMIT)
    for r in rows.values():
        if not admin and not (c["actor"] == r["person"]["by"] and live(c, r["person"])):
            continue
        phase = _phase(c, r)
        v = {"id": r["id"], "stamp": _stamp(c, r), "phase": phase}
        view["rows"].append(v)
        if phase == "stale":
            continue
        v.update(role=r["role"], mode=r["mode"], done=len(r["attempts"]))
        if admin:
            v["participant"] = r["person"]["by"]
        elif phase in ("running", "expired"):
            v.update(elapsed=int(_seconds(c, r)), hint=r.get("hint", False))
            if phase == "running":
                _, question, _, _, choices = _task(r)
                v.update(question=question, choices=choices, causes=dict(LABELS))
    return view


def examples(c, s):
    out = []

    def add(label, action, row=None, **fields):
        if action not in READS and c.get("readonly"):
            return
        if row:
            fields.update(id=row["id"], stamp=row["stamp"])
        out.append({"label": label, "cmd": {"action": action, **fields}})

    if s.get("phase") == "future":
        return out
    if s["admin"]:
        if s["eligible"] and not s["full"]:
            add(
                "发起试用",
                "invite",
                participant=s["eligible"][0],
                role="销售",
                mode="synthetic",
            )
        add("生成分组报告", "export")
    for row in s["rows"]:
        phase = row["phase"]
        if not s["admin"]:
            if phase == "invited":
                add("确认参加", "consent", row, agree=False)
            if phase == "ready":
                add("开始本题", "begin", row)
            if phase == "running":
                if not row["hint"]:
                    add("查看提示", "help", row)
                add("查找经验", "lookup", row)
                add(
                    "提交判断",
                    "answer",
                    row,
                    proof={},
                    cause="",
                    decision=None,
                    effort=None,
                    assisted=False,
                )
            if phase in ("running", "expired"):
                add("登记超时" if phase == "expired" else "放弃本题", "skip", row)
        add("撤销试用" if s["admin"] else "退出试用", "withdraw", row)
    return out
