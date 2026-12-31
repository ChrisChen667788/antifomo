"""Public procurement to sales handoff. Read-only notice snapshots; no external sends."""

from copy import deepcopy
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from enterprise_pursuit_feed import (
    EMPTY_RULES,
    amend,
    authorize_source,
    check_fields,
    cite,
    current,
    decision,
    evaluate_pair,
    explain,
    ingest,
    issuer,
    label,
    live,
    norm,
    policy,
    publication,
    register_buyer,
    reset_work,
    scope,
    text,
    valid_source,
)
from forecast_io import ensure, instant
from guarded import digest

QUESTIONS = {
    "need": "要解决哪类业务问题，怎样验收？",
    "authority": "由谁负责需求确认、技术把关和采购决策？",
    "budget": "预算是否落实，费用可以覆盖哪些项目？",
    "timing": "投标、评审、交付分别有什么时限？",
    "access": "资质、联合体和数据驻留有哪些硬要求？",
}
ROLES = {"business": "业务", "technical": "技术", "procurement": "采购"}
DEMO_LINES = [
    "采购智能知识库，验收按检索命中与引用准确率复测。",
    "业务运营组确认需求，信息中心负责技术评审，采购部组织招标。",
    "项目预算已批复，软件授权与部署服务分项报价。",
    "以公告截止时间为准，交付窗口从合同生效之日计算。",
    "允许独立投标，须具备本地服务团队并提供履约证明。",
    "未约定免费定制及额外驻场，不得按标准服务承诺。",
]
DEMO_HOST = "procurement.example.org"
DEFAULT_RULES = {
    **EMPTY_RULES,
    "weights": {"知识库": 50, "人工智能": 30, "智能检索": 30},
    "minimum": 40,
    "exclude": ["物业保洁"],
}


def _after(ctx, **delta):
    return (instant(ctx["now"]) + timedelta(**delta)).isoformat()


def _row(ctx):
    return {
        "buyer": "示范研究院",
        "tender": "DX-001",
        "lot": "A",
        "area": "华东",
        "industry": "企业数字化",
        "title": "人工智能知识库建设",
        "body": "\n".join(DEMO_LINES),
        "published": _after(ctx, days=-1),
        "due": _after(ctx, days=10),
        "url": "https://" + DEMO_HOST + "/notice/DX-001/A",
    }


def _spans(body):
    spans = []
    i = 0
    for index, line in enumerate(body.split("\n"), 1):
        if line.strip():
            spans.append(
                {
                    "key": f"R{index}",
                    "start": i,
                    "end": i + min(len(line), 1500),
                    "text": line[:1500],
                }
            )
        i += len(line) + 1
    return spans[:30]


def _demo(ctx, s):
    ensure(
        not s["items"]
        and not s["sources"]
        and not s["buyers"]
        and s["policy_version"] == 0
    )
    authorize_source(
        ctx,
        s,
        {
            "action": "source",
            "host": DEMO_HOST,
            "enabled": True,
            "evidence": digest(["public sample"]),
        },
    )
    register_buyer(
        s,
        {
            "action": "buyer",
            "name": "示范研究院",
            "aliases": ["示范院"],
            "code": "academy",
        },
    )
    a = _row(ctx)
    b = {
        **a,
        "lot": "B",
        "title": "园区物业保洁",
        "buyer": "示范院",
        "body": "物业保洁，仅含场地清洁服务。",
        "url": "https://" + DEMO_HOST + "/notice/DX-001/B",
    }
    result = ingest(ctx, s, {"action": "ingest", "batch": "training", "rows": [a, b]})
    for key in result["ids"]:
        item = s["items"][key]
        snap = current(item)
        cite(
            ctx,
            item,
            {
                "action": "cite",
                "id": key,
                "stamp": snap["stamp"],
                "spans": _spans(snap["data"]["body"]),
            },
        )
    s["demo"] = True
    return result


def _ready(ctx, s, row, *, allow_expired=False):
    if row.get("withdrawn") or not valid_source(ctx, s, row):
        return False
    if not allow_expired and instant(ctx["now"]) >= instant(
        current(row)["data"]["due"]
    ):
        return False
    verdict = decision(ctx, row)
    return verdict is True or verdict is None and explain(row, s["rules"])["picked"]


def _binding(ctx, s, row):
    return digest(
        [
            scope(ctx),
            ctx["basis"],
            current(row)["stamp"],
            s["policy_version"],
            row["labels"],
        ]
    )


def _can_apply(ctx, owner):
    # Keep at least one current administrator independent of the sales application.
    return any(
        a != owner and a in ctx["editors"] and ctx["_tickets"].get(a)
        for a in ctx["admins"]
    )


def _valid_assignment(ctx, s, row):
    job = row["work"].get("job")
    return bool(
        job
        and job["binding"] == _binding(ctx, s, row)
        and live(ctx, job["assigned_by"], admin=True)
        and _can_apply(ctx, job["person"]["user"])
        and live(ctx, job["person"])
        and live(ctx, job["backup"])
    )


def _when(ctx, row):
    now = instant(ctx["now"])
    due = instant(current(row)["data"]["due"])
    job = row["work"].get("job")
    return {
        "expired": now >= due,
        "seconds": int((due - now).total_seconds()),
        "late": bool(
            job
            and not job.get("accepted")
            and not job.get("returned")
            and not job.get("needs_reassignment")
            and now >= instant(job["by"])
        ),
    }


def _events(row):
    return row["work"].get("visits", [])


def _pending(row):
    return [visit for visit in _events(row) if "outcome" not in visit]


def _brief(ctx, row):
    w = row["work"]
    roles = w.get("roles", {})
    missing = [name for name in ROLES if name not in roles]
    questions = [
        {"key": k, "question": v}
        for k, v in QUESTIONS.items()
        if w.get("answers", {}).get(k, {}).get("result") != "met"
    ]
    unresolved = [
        k
        for k, r in roles.items()
        if r["stance"] == "opposed" and not r.get("resolution")
    ]
    blockers = []
    if missing:
        blockers.append("roles")
    if unresolved:
        blockers.append("opposition")
    if not _events(row) or _pending(row):
        blockers.append("followup")
    if questions:
        blockers.append("clarification")
    if w.get("promise", {}).get("status") not in ("within", "none"):
        blockers.append("commitment")
    if _when(ctx, row)["expired"]:
        blockers.append("deadline")
    return {
        "questions": questions,
        "missing_roles": missing,
        "unresolved": unresolved,
        "blocks": blockers,
        "overdue": [
            i + 1
            for i, v in enumerate(_events(row))
            if not v.get("outcome") and instant(v["due"]) <= instant(ctx["now"])
        ],
    }


def _fingerprint(ctx, s, row):
    w = row["work"]
    return digest(
        [
            _binding(ctx, s, row),
            {k: v for k, v in w.items() if k not in ("request", "review", "release")},
        ]
    )


def _verifiable(ctx, s, row):
    w = row["work"]
    r = w.get("request", {})
    review = w.get("review", {})
    return bool(
        _valid_assignment(ctx, s, row)
        and _ready(ctx, s, row, allow_expired=True)
        and r.get("basis") == _fingerprint(ctx, s, row)
        and r["by"] == w["job"]["person"]["user"]
        and live(ctx, review.get("by"), admin=True)
        and review["by"]["user"] != r["by"]
        and review["request"] == r["basis"]
        and review["decision"] == "bid"
    )


def bridge(ctx, state):
    """This is the only downstream projection. Late readback cannot authorize a new bid."""
    if (
        not state
        or state.get("scope") != scope(ctx)
        or ctx["actor"] not in ctx["editors"]
    ):
        return None
    row = state["items"].get(state.get("selected"))
    if not row or not _verifiable(ctx, state, row):
        return None
    w = row["work"]
    release = w.get("release")
    if not release or release["stamp"] != digest(
        [w["request"], w["review"], row["id"], release["at"]]
    ):
        return None
    snap = current(row)["data"]
    return {
        "id": row["id"],
        "title": snap["title"],
        "due": snap["due"],
        "stamp": release["stamp"],
        "owner": w["job"]["person"]["user"],
        "expired": _when(ctx, row)["expired"],
    }


def _anchor(row, key):
    anchor = row["anchors"].get(key)
    snap = current(row)
    ensure(
        anchor
        and anchor["revision"] == snap["stamp"]
        and snap["data"]["body"][anchor["start"] : anchor["end"]] == anchor["text"]
    )
    return key


def _job(ctx, s, row, cmd):
    now = instant(ctx["now"])
    end = instant(current(row)["data"]["due"])
    action = cmd["action"]
    person = ctx["actor"]
    if action == "assign":
        check_fields(cmd, "id", "owner", "backup", "by", "reason")
        ensure(person in ctx["admins"] and cmd["owner"] != cmd["backup"])
        ensure(_can_apply(ctx, cmd["owner"]))
        ensure(now < instant(cmd["by"]) < end)
        job = {
            "person": issuer(ctx, cmd["owner"]),
            "backup": issuer(ctx, cmd["backup"]),
            "assigned_by": issuer(ctx, person),
            "binding": _binding(ctx, s, row),
            "issued": ctx["now"],
            "by": cmd["by"],
            "reason": text(cmd["reason"]),
        }
        reset_work(ctx, s, row, "reassigned")
        row["work"] = {"job": job}
        return {"owner": cmd["owner"], "accept_by": cmd["by"]}
    ensure(_valid_assignment(ctx, s, row))
    w = row["work"]
    job = w["job"]
    ensure(not job.get("returned") and not job.get("needs_reassignment"))
    owner = job["person"]["user"]
    if action == "escalate":
        check_fields(cmd, "id")
        ensure(person in ctx["admins"] or person == job["backup"]["user"])
        ensure(_when(ctx, row)["late"] and not job.get("escalated"))
        if not _can_apply(ctx, job["backup"]["user"]):
            # A two-person team has nobody else to review. Escalate the late claim
            # to management for a fresh assignment rather than making them the applicant.
            job.update(
                escalated=ctx["now"],
                escalated_by=person,
                prior=owner,
                needs_reassignment=True,
            )
            return {"needs_reassignment": True, "manager": job["backup"]["user"]}
        job.update(
            escalated=ctx["now"],
            escalated_by=person,
            prior=owner,
            person=job["backup"],
            by=min(now + timedelta(hours=2), end).isoformat(),
        )
        return {"new_owner": job["person"]["user"]}
    ensure(owner == person)
    if action == "decline":
        check_fields(cmd, "id", "reason")
        ensure(not job.get("accepted"))
        job.update(returned=ctx["now"], explanation=text(cmd["reason"]))
        return {"returned": True}
    if action == "accept":
        check_fields(cmd, "id")
        ensure(not job.get("accepted") and not _when(ctx, row)["late"])
        job["accepted"] = ctx["now"]
        return {"accepted": True}
    ensure(job.get("accepted"))
    if action == "handoff":
        check_fields(cmd, "id", "request")
        ensure(_verifiable(ctx, s, row) and w["request"]["basis"] == cmd["request"])
        ensure(not w.get("release") and bridge(ctx, s) is None)
        s["selected"] = row["id"]
        w["release"] = {
            "stamp": digest([w["request"], w["review"], row["id"], ctx["now"]]),
            "at": ctx["now"],
        }
        return {"handoff": bridge(ctx, s)}
    ensure(not w.get("request"))
    if action == "plan":
        check_fields(cmd, "id", "due", "task")
        ensure(len(_events(row)) < 30 and now < instant(cmd["due"]) < end)
        w.setdefault("visits", []).append(
            {"task": text(cmd["task"]), "due": cmd["due"], "at": ctx["now"]}
        )
        return {"number": len(w["visits"])}
    if action == "complete":
        check_fields(cmd, "id", "number", "outcome", "anchor")
        ensure(type(cmd["number"]) is int and 1 <= cmd["number"] <= len(_events(row)))
        visit = _events(row)[cmd["number"] - 1]
        ensure(not visit.get("outcome"))
        visit.update(
            outcome=text(cmd["outcome"]),
            anchor=_anchor(row, cmd["anchor"]),
            finished=ctx["now"],
            late=instant(visit["due"]) <= now,
        )
        return {"late": visit["late"]}
    if action == "roles":
        check_fields(cmd, "id", "roles")
        ensure(isinstance(cmd["roles"], dict) and 0 < len(cmd["roles"]) <= 3)
        for k, r in cmd["roles"].items():
            ensure(
                k in ROLES
                and set(r) == {"group", "stance", "anchor"}
                and r["stance"] in ("open", "support", "opposed")
            )
            prev = w.setdefault("roles", {}).get(k)
            if prev and prev["stance"] == "opposed":
                ensure(prev == r)
                continue
            w["roles"][k] = {
                "group": text(r["group"], 80),
                "stance": r["stance"],
                "anchor": _anchor(row, r["anchor"]),
            }
        return {"covered": list(w["roles"])}
    if action == "resolve":
        check_fields(cmd, "id", "role", "anchor", "resolution")
        target = w["roles"][cmd["role"]]
        ensure(
            target["stance"] == "opposed"
            and not target.get("resolution")
            and cmd["anchor"] != target["anchor"]
        )
        a = row["anchors"][_anchor(row, target["anchor"])]
        b = row["anchors"][_anchor(row, cmd["anchor"])]
        ensure(a["end"] <= b["start"] or b["end"] <= a["start"])
        ensure(norm(a["text"]) != norm(b["text"]))
        target.update(
            resolution=text(cmd["resolution"]),
            resolved_with=_anchor(row, cmd["anchor"]),
            at=ctx["now"],
        )
        return {"resolved": cmd["role"]}
    if action == "clarify":
        check_fields(cmd, "id", "answers")
        ensure(any(v.get("finished") for v in _events(row)))
        ensure(
            isinstance(cmd["answers"], dict)
            and 0 < len(cmd["answers"]) <= len(QUESTIONS)
        )
        for k, answer in cmd["answers"].items():
            ensure(
                k in QUESTIONS
                and set(answer) == {"answer", "result", "anchor"}
                and answer["result"] in ("pending", "met", "failed")
            )
            w.setdefault("answers", {})[k] = {
                **answer,
                "answer": text(answer["answer"], 600),
                "anchor": _anchor(row, answer["anchor"]),
                "at": ctx["now"],
            }
        return {"remaining": _brief(ctx, row)["questions"]}
    if action == "commitment":
        check_fields(cmd, "id", "status", "description", "anchor")
        ensure(cmd["status"] in ("none", "within", "outside", "unknown"))
        if cmd["status"] == "within":
            _anchor(row, cmd["anchor"])
        else:
            ensure(cmd["anchor"] is None)
        w["promise"] = {
            "status": cmd["status"],
            "description": text(cmd["description"]),
            "anchor": cmd["anchor"],
            "at": ctx["now"],
        }
        return {"blocked": "commitment" in _brief(ctx, row)["blocks"]}
    if action == "qualify":
        check_fields(cmd, "id", "rationale")
        ensure(not _brief(ctx, row)["blocks"] and len(w.get("past", [])) < 20)
        if w.get("past"):
            ensure(norm(cmd["rationale"]) != norm(w["past"][-1]["request"]["why"]))
        w["request"] = {
            "basis": _fingerprint(ctx, s, row),
            "by": owner,
            "at": ctx["now"],
            "why": text(cmd["rationale"]),
        }
        return {"submitted": True, "stamp": w["request"]["basis"]}
    raise ValueError("unknown_command")


def _offer(ctx, state):
    """Limit proposals to a fresh, explicitly approved server-side lead."""
    ref = ctx.get("_sourcing")
    if not ref or ctx["actor"] not in ctx["admins"] or ref["expired"]:
        return None
    source = state.get("sources", {}).get(ref["host"])
    if source and not (source["enabled"] and live(ctx, source, admin=True)):
        return None
    prior = next(
        (
            r
            for r in state.get("items", {}).values()
            if r.get("source_link", {}).get("id") == ref["id"]
        ),
        None,
    )
    if prior and (
        prior.get("withdrawn")
        or (
            prior["source_link"]["stamp"] == ref["stamp"]
            and (not source or current(prior)["epoch"] == source["epoch"])
        )
    ):
        return None
    return {
        "stamp": ref["stamp"],
        "buyer": ref["notice"]["buyer"],
        "title": ref["notice"]["title"],
        "host": ref["host"],
        "lot": ref["notice"]["lot"],
        "tender": ref["notice"]["tender"],
        "due": ref["notice"]["due"],
        "prior": prior["id"] if prior else None,
    }


def _accept_source(ctx, s, cmd):
    check_fields(cmd, "stamp")
    offer = _offer(ctx, s)
    ensure(offer and cmd["stamp"] == offer["stamp"])
    ref = ctx["_sourcing"]
    notice = ref["notice"]
    host = ref["host"]
    if host not in s["sources"]:
        authorize_source(
            ctx,
            s,
            {
                "action": "source",
                "host": host,
                "enabled": True,
                "evidence": ref["evidence"],
            },
        )
    buyer = notice["buyer"]
    if not any(norm(buyer) in map(norm, names) for names in s["buyers"].values()):
        ensure(ref["buyer_code"] not in s["buyers"])
        register_buyer(
            s,
            {
                "action": "buyer",
                "name": buyer,
                "aliases": [],
                "code": ref["buyer_code"],
            },
        )
    key, snapshot = publication(ctx, s, notice)
    ensure(snapshot["host"] == host)
    if offer["prior"]:
        ensure(key == offer["prior"])
        row = s["items"][key]
        amend(
            ctx,
            s,
            row,
            {
                "action": "amend",
                "id": key,
                "notice": notice,
                "stamp": current(row)["stamp"],
                "reason": "采购订阅已复核，重新核准",
            },
            renewal=True,
        )
    else:
        # Never convert an independently entered project or replay a manual batch.
        batch = "intake-" + ref["stamp"][:48]
        ensure(key not in s["items"] and batch not in s["batches"])
        ingest(ctx, s, {"action": "ingest", "batch": batch, "rows": [notice]})
        row = s["items"][key]
    s["focus"][ctx["actor"]] = key
    link = {"id": ref["id"], "stamp": ref["stamp"]}
    row["source_link"] = link
    snap = current(row)
    snap.update(
        source_link=link,
        origin_hash=ref["evidence"],
        stamp=digest([snap["stamp"], link]),
    )
    if host == DEMO_HOST:
        cite(
            ctx,
            row,
            {
                "action": "cite",
                "id": key,
                "stamp": snap["stamp"],
                "spans": _spans(notice["body"]),
            },
        )
        s["demo"] = True
    return {"origin": link, "id": key, "version": len(row["revisions"])}


def _dispatch(ctx, s, cmd):
    a = cmd["action"]
    admin = ctx["actor"] in ctx["admins"]
    if a == "accept_source":
        return _accept_source(ctx, s, cmd)
    if a == "demo":
        check_fields(cmd)
        ensure(admin)
        return _demo(ctx, s)
    if a in ("source", "buyer", "subscription", "keywords"):
        ensure(admin)
        if a == "source":
            return authorize_source(ctx, s, cmd)
        if a == "buyer":
            return register_buyer(s, cmd)
        prior = s["rules"]
        names = (
            ("areas", "industries")
            if a == "subscription"
            else ("must", "exclude", "weights", "minimum")
        )
        check_fields(cmd, *names)
        updated = policy({**prior, **{k: cmd[k] for k in names}})
        if updated != prior:
            s["rules"] = updated
            s["policy_version"] += 1
        return {
            "picked": sum(explain(i, updated)["picked"] for i in s["items"].values()),
            "version": s["policy_version"],
        }
    if a == "ingest":
        return ingest(ctx, s, cmd)
    if a == "quality":
        return evaluate_pair(ctx, s, cmd)
    row = s["items"][cmd["id"]]
    curr = current(row)
    if a == "open":
        check_fields(cmd, "id")
        s["focus"][ctx["actor"]] = cmd["id"]
        return {"opened": True}
    if a == "archive":
        check_fields(cmd, "id", "version")
        ver = cmd["version"]
        ensure(type(ver) is int and 1 <= ver <= len(row["revisions"]))
        prior = row["revisions"][ver - 1]
        return {"archive": prior, "history": _public(row["history"])}
    if a == "amend":
        ensure(admin and "source_link" not in row)
        return amend(ctx, s, row, cmd)
    if a == "recall":
        check_fields(cmd, "id", "stamp", "reason")
        release = row["work"].get("release")
        ensure(admin and release and cmd["stamp"] == release["stamp"])
        reset_work(ctx, s, row, "recalled")
        row["history"][-1]["reason_detail"] = text(cmd["reason"])
        return {"recalled": True}
    if a == "withdraw":
        check_fields(cmd, "id", "stamp", "reason", "reference")
        ensure(admin and not row.get("withdrawn") and cmd["stamp"] == curr["stamp"])
        ensure(repr_valid(cmd["reference"]))
        event = {
            "actor": ctx["actor"],
            "at": ctx["now"],
            "reason": text(cmd["reason"]),
            "reference": cmd["reference"],
        }
        reset_work(ctx, s, row, "withdrawn")
        row["withdrawn"] = event
        return {"withdrawn": True}
    if a == "window":
        check_fields(cmd, "id", "zone")
        try:
            local = instant(curr["data"]["due"]).astimezone(
                ZoneInfo(text(cmd["zone"], 80))
            )
        except ZoneInfoNotFoundError as exc:
            raise ValueError("unsupported_zone") from exc
        return {"local": local.isoformat(), "zone": cmd["zone"], **_when(ctx, row)}
    if a == "brief":
        check_fields(cmd, "id")
        return {"brief": _brief(ctx, row)}
    if a == "explain":
        check_fields(cmd, "id")
        return {"score": explain(row, s["rules"])}
    ensure(
        not row.get("withdrawn")
        and valid_source(ctx, s, row)
        and not _when(ctx, row)["expired"]
    )
    if a == "cite":
        return cite(ctx, row, cmd)
    if a in ("report", "verify"):
        return label(ctx, s, row, cmd)
    ensure(_ready(ctx, s, row))
    if a == "review":
        check_fields(cmd, "id", "request", "decision", "reason")
        w = row["work"]
        ensure(
            admin
            and _valid_assignment(ctx, s, row)
            and w.get("request")
            and not w.get("review")
        )
        ensure(
            w["request"]["by"] != ctx["actor"]
            and _fingerprint(ctx, s, row) == w["request"]["basis"] == cmd["request"]
        )
        ensure(cmd["decision"] in ("return", "bid") and not _brief(ctx, row)["blocks"])
        review = {
            "by": issuer(ctx, ctx["actor"]),
            "at": ctx["now"],
            "decision": cmd["decision"],
            "reason": text(cmd["reason"]),
            "request": cmd["request"],
        }
        if cmd["decision"] == "return":
            w.setdefault("past", []).append(
                {"request": w.pop("request"), "review": review}
            )
        else:
            w["review"] = review
        return {"decision": cmd["decision"]}
    return _job(ctx, s, row, cmd)


def repr_valid(value):
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(c in "0123456789abcdef" for c in value)
    )


def _public(value):
    if isinstance(value, dict):
        return {
            k: _public(v)
            for k, v in value.items()
            if not k.startswith("_") and k not in ("evidence",)
        }
    if isinstance(value, list):
        return [_public(v) for v in value]
    return value


def run(ctx, state, cmd):
    ensure(ctx["actor"] in ctx["editors"] and ctx["_tickets"].get(ctx["actor"]))
    data = (
        deepcopy(state)
        if state
        else {
            "scope": scope(ctx),
            "rules": deepcopy(DEFAULT_RULES),
            "sources": {},
            "items": {},
            "focus": {},
            "buyers": {},
            "batches": {},
            "policy_version": 0,
        }
    )
    ensure(data["scope"] == scope(ctx))
    result = _dispatch(ctx, data, cmd)
    state.clear()
    state.update(data)
    return deepcopy(result)


def _view_row(ctx, s, row):
    entry = current(row)
    w = row["work"]
    verdict = decision(ctx, row)
    return {
        "id": row["id"],
        "data": entry["data"],
        "version": len(row["revisions"]),
        "stamp": entry["stamp"],
        "body_hash": entry["body_hash"],
        "source_link": row.get("source_link"),
        "changed": entry.get("changed", []),
        "copies": row["copies"],
        "buyer_code": entry["buyer_code"],
        "trusted": valid_source(ctx, s, row),
        "withdrawn": row.get("withdrawn"),
        "anchors": row["anchors"],
        "score": explain(row, s["rules"]),
        "label": verdict,
        "reporter_active": bool(
            row["labels"] and live(ctx, row["labels"][-1]["reporter"])
        ),
        "last_label": _public(row["labels"][-1]) if verdict is not None else None,
        "window": _when(ctx, row),
        "eligible": _ready(ctx, s, row),
        "assigned": _valid_assignment(ctx, s, row),
        "work": _public(w),
        "brief": _brief(ctx, row),
    }


def visible(ctx, state):
    if not state:
        offer = _offer(ctx, {})
        return {"offer": offer} if offer else {}
    ensure(ctx["actor"] in ctx["editors"] and state.get("scope") == scope(ctx))
    rows = [_view_row(ctx, state, row) for row in state["items"].values()]
    rows.sort(
        key=lambda r: (
            not r["eligible"],
            -r["score"]["points"],
            instant(r["data"]["due"]),
            r["id"],
        )
    )
    active = state["focus"].get(ctx["actor"], rows[0]["id"] if rows else None)
    return {
        "rules": state["rules"],
        "offer": _offer(ctx, state),
        "policy_version": state["policy_version"],
        "buyers": state["buyers"],
        "sources": {
            k: {
                "enabled": v["enabled"],
                "live": live(ctx, v, admin=True),
                "epoch": v["epoch"],
            }
            for k, v in state["sources"].items()
        },
        "batches": len(state["batches"]),
        "demo": bool(state.get("demo")),
        "handoff": bridge(ctx, state),
        "active": active,
        "rows": rows,
    }


def examples(ctx, state):
    """Commands with real input controls. Fill factual answers only in the synthetic fixture."""
    menu = []
    actor = ctx["actor"]
    admin = actor in ctx["admins"]

    def add(caption, action, **values):
        menu.append({"label": caption, "cmd": {"action": action, **deepcopy(values)}})

    rules = state.get("rules", DEFAULT_RULES)
    rows = state.get("rows", [])
    if admin:
        if offer := state.get("offer"):
            add(
                "核准来源和采购人并转入商机"
                if not offer["prior"]
                else "核准更新并重新分派",
                "accept_source",
                stamp=offer["stamp"],
            )
        if (
            not state.get("sources")
            and not state.get("buyers")
            and state.get("policy_version", 0) == 0
        ):
            add("载入商机演练", "demo")
        add("核准或停用公告来源", "source", host=DEMO_HOST, enabled=True, evidence="")
        add(
            "登记采购方与别名",
            "buyer",
            code="academy",
            name="示范研究院",
            aliases=["示范院"],
        )
        add(
            "选择地区与行业",
            "subscription",
            areas=rules["areas"],
            industries=rules["industries"],
        )
        add(
            "调整关键词与门槛",
            "keywords",
            **{k: rules[k] for k in ("must", "exclude", "weights", "minimum")},
        )
    add(
        "导入公告快照",
        "ingest",
        batch="batch-" + str(state.get("batches", 0) + 1),
        rows=[_row(ctx)],
    )
    if not rows:
        return menu
    if any(
        type(r["label"]) is bool
        and r["trusted"]
        and not r["withdrawn"]
        and not r["window"]["expired"]
        for r in rows
    ):
        add(
            "对照筛选效果",
            "quality",
            candidate=rules,
            seconds=90,
            rate_fen=12000,
            cost_fen=0,
        )
    for r in rows:
        if r["id"] != state["active"]:
            add(
                "查看 "
                + r["data"]["tender"]
                + " / "
                + r["data"]["lot"]
                + " · "
                + r["data"]["buyer"],
                "open",
                id=r["id"],
            )
    r = next(x for x in rows if x["id"] == state["active"])
    key = r["id"]
    stamp = r["stamp"]
    notice = r["data"]
    demo = state.get("demo") and notice["body"] == "\n".join(DEMO_LINES)

    def op(name, action, **values):
        add(name, action, id=key, **values)

    op("查看首访提纲", "brief")
    op("核对截止窗口", "window", zone="Asia/Shanghai")
    op("切换截止时区", "window", zone="Europe/London")
    op("导出当前评分说明", "explain")
    op("查看历史版本", "archive", version=max(1, r["version"] - 1))
    if r["withdrawn"]:
        return menu
    if admin and not r.get("source_link"):
        op(
            "登记更正公告" if r["trusted"] else "重新核对原公告",
            "amend",
            notice={**notice, "published": ctx["now"]} if r["trusted"] else notice,
            reason="",
            stamp=stamp,
        )
    if admin:
        op("登记撤回", "withdraw", stamp=stamp, reason="", reference="")
        if r["work"].get("release"):
            op("收回应标交接", "recall", stamp=r["work"]["release"]["stamp"], reason="")
    if r["window"]["expired"] or not r["trusted"]:
        return menu
    spans = [s for s in _spans(notice["body"]) if s["key"] not in r["anchors"]]
    op(
        "校对原文引文",
        "cite",
        stamp=stamp,
        spans=spans
        or [
            {
                "key": "M1",
                "start": 0,
                "end": min(35, len(notice["body"])),
                "text": notice["body"][:35],
            }
        ],
    )
    if r["anchors"]:
        anchor = next(iter(r["anchors"]))
        if (
            r["label"] != "pending"
            or r["last_label"]["reporter"]["user"] == actor
            or not r["reporter_active"]
            or r["last_label"].get("reviewer")
        ):
            op(
                "提交误报或漏报",
                "report",
                stamp=stamp,
                anchor=anchor,
                valid=not r["score"]["picked"],
                reason="",
            )
        if (
            r["label"] == "pending"
            and r["reporter_active"]
            and r["last_label"]["reporter"]["user"] != actor
            and not r["last_label"].get("reviewer")
        ):
            op(
                "独立复核筛选意见",
                "verify",
                stamp=stamp,
                valid=r["last_label"]["proposed"],
                reason="",
            )
    if not r["eligible"]:
        return menu
    end = instant(notice["due"])
    now = instant(ctx["now"])

    def before(hours):
        return (now + min(timedelta(hours=hours), (end - now) / 2)).isoformat()

    if admin and len(ctx["editors"]) > 1:
        candidates = [u for u in ctx["editors"] if u != actor]
        editor = candidates[0]
        backup = next((u for u in candidates[1:] if u not in ctx["admins"]), actor)
        op(
            "指派或改派销售",
            "assign",
            owner=editor,
            backup=backup,
            by=before(4),
            reason="合成演练 · 指派首访" if demo else "",
        )
    w = r["work"]
    job = w.get("job")
    if (
        not job
        or not r["assigned"]
        or job.get("returned")
        or job.get("needs_reassignment")
    ):
        return menu
    if (
        r["window"]["late"]
        and not job.get("escalated")
        and (admin or actor == job["backup"]["user"])
    ):
        op(
            "升级给后备负责人"
            if _can_apply(ctx, job["backup"]["user"])
            else "升级给管理员改派",
            "escalate",
        )
    if (
        w.get("request")
        and admin
        and actor != job["person"]["user"]
        and not w.get("review")
    ):
        op(
            "复审后进入应标",
            "review",
            request=w["request"]["basis"],
            decision="bid",
            reason="合成演练 · 已按原文核对条件" if demo else "",
        )
        op(
            "退回补充依据",
            "review",
            request=w["request"]["basis"],
            decision="return",
            reason="",
        )
    if actor != job["person"]["user"]:
        return menu
    if not job.get("accepted"):
        if not r["window"]["late"]:
            op("认领跟进", "accept")
        op("说明原因并退回", "decline", reason="")
        return menu
    if w.get("request"):
        if w.get("review") and not w.get("release") and not state.get("handoff"):
            op("交接应标负责人", "handoff", request=w["request"]["basis"])
        return menu
    op(
        "安排首访或后续跟进",
        "plan",
        due=before(24),
        task="核实采购决策、预算与服务边界",
    )
    if not r["anchors"]:
        return menu
    if any(not v.get("finished") for v in w.get("visits", [])):
        number = next(i for i, v in enumerate(w["visits"], 1) if not v.get("finished"))
        op(
            "登记跟进结果",
            "complete",
            number=number,
            outcome="合成演练 · 完成首次需求澄清" if demo else "",
            anchor=anchor,
        )
    roles = {}
    for k, v in zip(ROLES, ("业务运营组", "信息中心", "采购部"), strict=True):
        old = w.get("roles", {}).get(k)
        if old:
            if old.get("resolution"):
                continue
            roles[k] = old
        else:
            roles[k] = {
                "group": v if demo else "",
                "anchor": "R2" if demo else anchor,
                "stance": "support" if demo else "open",
            }
    if roles:
        op("核对客户决策角色", "roles", roles=roles)
    for k in r["brief"]["unresolved"]:
        op("补证解决分歧 · " + ROLES[k], "resolve", role=k, anchor="", resolution="")
    if any(v.get("finished") for v in w.get("visits", [])):
        answers = {}
        for i, k in enumerate(QUESTIONS):
            prior = w.get("answers", {}).get(k)
            answers[k] = (
                {a: prior[a] for a in ("answer", "anchor", "result")}
                if prior
                else {
                    "answer": DEMO_LINES[i] if demo else "",
                    "result": "met" if demo else "pending",
                    "anchor": f"R{i + 1}" if demo else anchor,
                }
            )
        op("登记五项澄清回执", "clarify", answers=answers)
    op(
        "核查承诺边界",
        "commitment",
        status="within" if demo else "unknown",
        description="合成演练 · 仅按标准服务响应" if demo else "",
        anchor="R6" if demo else None,
    )
    if not r["brief"]["blocks"]:
        op(
            "申请应标资格复审",
            "qualify",
            rationale="合成演练 · 五项资格均已确认"
            if demo and not w.get("past")
            else "",
        )
    return menu
