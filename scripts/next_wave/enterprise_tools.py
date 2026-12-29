"""Bound af.tool.2 to live opportunity fields. No plugin or model code is loaded."""

from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import guarded
import ops_plugins
from forecast_io import ensure
from guarded import digest

DEFAULT = {
    "plugin": {
        "name": "handoff",
        "version": "1.0.0",
        "task": "visit_preparation",
        "runner": "template",
    },
    "declaration": {
        "required": ["title", "stage"],
        "optional": ["next_action"],
        "permissions": ["evidence.read", "draft.create"],
        "human_confirmation": True,
        "dependencies": [],
    },
}
BUDGET = {"calls": 8, "milliseconds": 5000, "memory_mb": 2048}
FIELDS = {"title", "stage", "next_action"}


def examples(ctx, state):
    options = []

    def add(label, action, **params):
        options.append({"label": label, "cmd": {"action": action, **params}})

    add("盘点旧工具与写权限", "inventory", inventory=ops_plugins.example())
    if ctx["actor"] in ctx["admins"]:
        add("登记或升级受控工具", "install", **DEFAULT, budget=BUDGET)
        if state.get("active"):
            add(
                "停用当前清单并取回旧描述",
                "rollback",
                fingerprint=state["active"]["fingerprint"],
            )
    active_id = (state.get("active") or {}).get("generation")
    for job in reversed(state.get("runs", [])):
        if job["generation"] != active_id:
            add("查看退役前的核查记录", "history", archive=job["id"])
    if not active_id and state.get("retired"):
        add("转交原生人工复核", "draft", remove=[], stop_after=1)
    for case in state.get("native", []):
        if (
            case["status"] == "pending"
            and case["basis"] == ctx["basis"]
            and case["owner"] == ctx["actor"]
            and case.get("ticket") == ctx["_tickets"].get(ctx["actor"])
        ):
            add("记录人工办理依据", "complete_native", case=case["id"], receipt="")
    if state.get("active"):
        add("检查将使用的项目字段", "preview", remove=[])
        add("试写本地草案", "draft", remove=[], stop_after=1)
        for job in reversed(state.get("runs", [])):
            if job["generation"] != state["active"]["generation"]:
                continue
            if job["owner"] == ctx["actor"] and job["status"] == "paused":
                add("核对权限并继续", "resume", job=job["id"])
            add("逐步核对原文", "trace", job=job["id"])
            if ctx["actor"] != job["owner"] and ctx["actor"] in ctx["admins"]:
                add(
                    "登记复核意见",
                    "correct",
                    job=job["id"],
                    link=job["checkpoint"]["steps"][0]["link"],
                    kind="misquote",
                    note="",
                )
    return options


def envelope(ctx, active, remove, actor_type):
    scope = {"space_id": ctx["space"], "project_id": ctx["project"]}
    now = datetime.fromisoformat(ctx["now"])
    manifest = active["manifest"]
    ref = {**scope, "lot": "opportunity"}
    grant = {
        **ref,
        "subject": "u" + ctx["actor"],
        "actor": actor_type,
        "project_revision": ctx["basis"],
        "tool": active["fingerprint"],
        "observed_at": ctx["now"],
        "expires_at": (now + timedelta(minutes=2)).isoformat(),
        "fields": sorted(FIELDS),
        "permissions": ["evidence.read", "draft.create"],
        "offline": True,
        "limit": active["budget"],
    }
    base = {"manifest": manifest, "grant": grant, "at": ctx["now"]}
    ledger = {
        "snapshot": ctx["basis"],
        "index_verified": True,
        "can_rebuild": True,
        "entries": [],
    }
    values = {}
    evidence = []
    for key in manifest["required"] + manifest["optional"]:
        if key in remove:
            continue
        text = ctx["_source"].get(key)
        if not text:
            continue
        values[key] = text
        doc = digest([ctx["region"], scope, key])
        anchor = digest([doc, ctx["basis"]])
        checksum = sha256(text.encode()).hexdigest()
        ledger["entries"].append(
            {
                "lot": ref["lot"],
                "ref": anchor,
                "document": doc,
                "text": text,
                "text_digest": checksum,
                "event": None,
            }
        )
        address = {
            **ref,
            "document": doc,
            "ref": anchor,
            "expected_text": checksum,
            "revision": ctx["basis"],
            "schema_version": "af.ref.2",
        }
        evidence.append(
            {"field": key, "address": address, "start": 0, "end": len(text)}
        )
    return base, {
        "context": values,
        "projects": [{**scope, "ledger": ledger}],
        "evidence": evidence,
        "remove": remove,
    }


NATIVE = {
    "qualification": "核对客户资格与准入条件",
    "visit_preparation": "准备首访问题并确认下一步",
    "customer": "核对客户主档与责任人",
    "contract": "送商务人员核对合同条件",
    "issue": "交给签发负责人核对依据",
}


def manual(ctx, state, cmd):
    """Queue a human task; never reuse a plugin result or re-send a paused action."""
    actor = ctx["actor"]
    grant = ctx["_tickets"].get(actor)
    ensure(grant)
    cases = state.get("native", [])
    if cmd["action"] == "complete_native":
        ensure(set(cmd) == {"action", "case", "receipt"})
        case = next((x for x in cases if x["id"] == cmd["case"]), None)
        ensure(
            case
            and case["owner"] == actor
            and case["ticket"] == grant
            and case["basis"] == ctx["basis"]
            and case["status"] == "pending"
        )
        proof = cmd["receipt"]
        ensure(
            isinstance(proof, str)
            and len(proof) == 64
            and set(proof) <= set("abcdef0123456789")
        )
        case.update(status="recorded", receipt=proof, recorded=ctx["now"])
        return {
            "status": "recorded",
            "approved": False,
            "sent": False,
            "case": case["id"],
        }
    latest = state["retired"][-1]
    manifest = latest["manifest"]
    ensure(digest(manifest) == latest["fingerprint"])
    ensure(
        set(cmd) == {"action", "remove", "stop_after"}
        and isinstance(cmd["remove"], list)
        and set(cmd["remove"]) <= set(manifest["optional"])
        and type(cmd["stop_after"]) is int
        and cmd["stop_after"] >= 0
    )
    task = manifest["task"]
    identity = digest(
        [
            ctx["space"],
            ctx["project"],
            ctx["region"],
            ctx["basis"],
            actor,
            grant,
            latest["generation"],
        ]
    )
    case = next((x for x in cases if x["id"] == identity), None)
    if not case:
        ensure(len(cases) < 500)
        case = {
            "id": identity,
            "basis": ctx["basis"],
            "owner": actor,
            "ticket": grant,
            "task": task,
            "instruction": NATIVE[task],
            "status": "pending",
            "at": ctx["now"],
        }
        state.setdefault("native", []).append(case)
    return {
        "status": "native_fallback",
        "case": identity,
        "task": task,
        "instruction": NATIVE[task],
        "progress": case["status"],
        "approved": False,
        "sent": False,
    }


def visible(ctx, state):
    public = dict(state)
    for key in ("runs", "native"):
        if key in state:
            public[key] = [
                {k: v for k, v in row.items() if k != "ticket"} for row in state[key]
            ]
    return public


def run(ctx, state, cmd):
    action = cmd["action"]
    admin = ctx["actor"] in ctx["admins"]
    if action == "inventory":
        ensure(set(cmd) == {"action", "inventory"})
        return ops_plugins.report(cmd["inventory"])
    if action == "install":
        ensure(admin and set(cmd) == {"action", "plugin", "declaration", "budget"})
        tool = guarded.convert({k: cmd[k] for k in ("plugin", "declaration")})
        m = tool["manifest"]
        ensure(set(m["required"] + m["optional"]) <= FIELDS)
        budget = guarded.Limit.model_validate(cmd["budget"]).model_dump()
        ensure(all(budget[k] <= v for k, v in BUDGET.items()))
        previous = state.get("active")
        if previous:
            ensure(previous["fingerprint"] != tool["fingerprint"])
            state.setdefault("retired", []).append(
                {**previous, "retired_by": ctx["actor"], "retired_at": ctx["now"]}
            )
        state["active"] = {
            **tool,
            "budget": budget,
            "installed": ctx["now"],
            "generation": uuid4().hex,
        }
        return tool
    active = state.get("active")
    if action == "history":
        ensure(set(cmd) == {"action", "archive"})
        cmd = {"action": "trace", "job": cmd["archive"]}
        action = "trace"
    archived = False
    if action == "complete_native" or (
        not active and action == "draft" and state.get("retired")
    ):
        return manual(ctx, state, cmd)
    if action == "trace":
        previous = next(
            (j for j in state.get("runs", []) if j["id"] == cmd.get("job")), None
        )
        ensure(previous)
        if not active or previous["generation"] != active["generation"]:
            archived = True
            active = next(
                (
                    item
                    for item in state.get("retired", [])
                    if item["generation"] == previous["generation"]
                ),
                None,
            )
    ensure(active and guarded.digest(active["manifest"]) == active["fingerprint"])
    if action == "rollback":
        ensure(
            admin
            and set(cmd) == {"action", "fingerprint"}
            and cmd["fingerprint"] == active["fingerprint"]
        )
        restored = guarded.rollback({k: active[k] for k in ("manifest", "fingerprint")})
        state.setdefault("retired", []).append(
            {
                **state.pop("active"),
                "retired_at": ctx["now"],
                "retired_by": ctx["actor"],
            }
        )
        return restored
    ensure(action in {"preview", "draft", "resume", "trace", "correct"})
    job = None
    if action in ("resume", "trace", "correct"):
        expected = {"action", "job"}
        if action == "correct":
            expected |= {"kind", "link", "note"}
        ensure(set(cmd) == expected)
        job = next((j for j in state.get("runs", []) if j["id"] == cmd["job"]), None)
        ensure(job and job["generation"] == active["generation"])
        remove = job["remove"]
    else:
        ensure(
            set(cmd)
            == (
                {"action", "remove"}
                if action == "preview"
                else {"action", "remove", "stop_after"}
            )
        )
        remove = cmd["remove"]
        ensure(
            type(remove) is list
            and len(set(remove)) == len(remove)
            and set(remove) <= set(active["manifest"]["optional"])
        )
    base, data = envelope(
        ctx, active, remove, "human" if action in ("trace", "correct") else "model"
    )
    if job:
        base["checkpoint"] = job["checkpoint"]
        if action in ("trace", "correct"):
            base["grant"]["review_subject"] = job["checkpoint"]["subject"]
            if action == "trace":
                base["grant"]["retired"] = archived
                report = guarded.operate("history", base)
                if not report["stale"]:
                    for step in report["steps"]:
                        text = ctx["_source"][step["field"]]
                        ensure(
                            sha256(text.encode()).hexdigest()
                            == step["address"]["expected_text"]
                        )
                        step["text"] = text
                return report
            ensure(
                admin
                and ctx["actor"] != job["owner"]
                and job["checkpoint"]["project_revision"] == ctx["basis"]
            )
            base["correction"] = {
                "kind": cmd["kind"],
                "link": cmd["link"],
                "note": cmd["note"],
                "reviewer": base["grant"]["subject"],
            }
            result = guarded.operate("review", base)
            ensure(
                not any(
                    entry["issue"]["link"] == cmd["link"]
                    and entry["issue"]["kind"] == cmd["kind"]
                    for entry in job.get("reviews", [])
                )
            )
            job.setdefault("reviews", []).append({**result, "at": ctx["now"]})
            job["status"] = "needs_revision"
            return result
        ensure(
            job["status"] == "paused"
            and job["owner"] == ctx["actor"]
            and job["ticket"] == ctx["_tickets"][ctx["actor"]]
        )
    if action == "draft":
        data["stop_after"] = cmd["stop_after"]
    report = guarded.operate(action, {**base, **data})
    if "checkpoint" in report:
        if not job:
            job = {
                "owner": ctx["actor"],
                "ticket": ctx["_tickets"][ctx["actor"]],
                "id": uuid4().hex,
                "tool": active["fingerprint"],
                "generation": active["generation"],
                "remove": remove,
                "at": ctx["now"],
            }
            state.setdefault("runs", []).append(job)
        job.update(checkpoint=report["checkpoint"], status=report["status"])
        report.update(job=job["id"], sent=False, approved=False)
    return report
