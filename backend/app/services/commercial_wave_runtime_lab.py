"""Fixed synthetic benchmark. A trial can only change its own last-known-good pointer."""

from datetime import timedelta
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException

from app.models.commercial_v4_runner import InferenceHost
from app.services import commercial_v4_comparison as compare
from app.services import commercial_v4_runner as runner
from app.services import commercial_v4_runtime as rt
from app.services.commercial_business import _opportunity
from app.services.commercial_runtime import digest

NATIVE = "native_rules"
LEASE = 150
MAX_RECORDS = 50


def metrics(result):
    answers = [r for r in result["rows"] if not r["error"]]
    return {
        "elapsed_ms": result["elapsed_ms"],
        "samples": result["samples"],
        "exact": sum(r["actual"] == r["expected"] for r in answers),
        "answered": len(answers),
        "unavailable": result["unavailable"],
        "critical_misses": sum(len(r["critical"]) for r in answers),
    }


def baseline():
    start = monotonic()
    pairs = {
        (i, m["topic"])
        for i, (_, _, line, _, _) in enumerate(compare.CASES, 1)
        for m in rt.clauses.analyse(line, "rules")["matches"]
    }
    return metrics(compare.score(pairs, round(1000 * (monotonic() - start))))


def probe(spec):
    result = {
        "reason": "disabled",
        "capacity": spec["params"]["context"],
        "ready": False,
    }
    if not spec["digest"]:
        return result
    try:
        pin = rt.identity(spec)[0]
        if spec["runtime"] == "ollama":
            info = rt.adapter._request("/api/show", {"model": spec["name"]})
            details = info.get("model_info")
            if (
                info.get("remote_host")
                or info.get("remote_model")
                or not isinstance(details, dict)
            ):
                raise rt.adapter.Unavailable("invalid")
            size = details.get(
                str(details.get("general.architecture")) + ".context_length"
            )
            if type(size) is not int or size < result["capacity"]:
                raise rt.adapter.Unavailable("budget")
            result["max_context"] = size
        required = rt.estimate(spec)
        result.update(required_mib=required, available_mib=rt.free_mib())
        rt.guard_memory(required)
        result.update(reason="ready", ready=True, identity=pin, format="gguf")
    except rt.adapter.Unavailable as exc:
        result["reason"] = str(exc) if str(exc) in rt.SAFE else "invalid"
    except (ValueError, RuntimeError, OSError, TypeError):
        result["reason"] = "unavailable"
    return result


def measure(cmd, spec):
    start = monotonic()
    lines = [c[2] for c in compare.CASES]
    budget = rt.budget(lines)
    record = {
        "at": runner.now().isoformat(),
        "kind": cmd.action,
        "runtime": cmd.runtime,
        "state": "done",
        "baseline": baseline(),
        "input_upper_bound": budget["input"],
        "model": None,
        "manifest": compare.MANIFEST,
    }
    if cmd.action == "compare":
        readiness = probe(spec)
        record["state"] = "fallback"
        record["reason"] = readiness["reason"]
        if readiness["ready"] and budget["fits"]:
            raw, identity = compare._model(spec, lines)
            record["model"] = metrics(raw)
            if identity and identity["identity"] == readiness["identity"]:
                record["pin"] = identity["identity"]
                if record["model"]["exact"] == len(compare.CASES):
                    record.update(state="done", reason="verified")
                else:
                    record["reason"] = "mismatch"
            else:
                record["reason"] = "not_verified"
    record["total_ms"] = round((monotonic() - start) * 1000)
    return record


def scope(opp, actor):
    return digest(["runtime_lab/1", str(opp.space_id), str(opp.id), str(actor.user_id)])


def status(db, key):
    row = db.get(InferenceHost, key, populate_existing=True)
    data = row.state if row else {}
    return {
        "revision": row.serial if row else 0,
        "profile": data.get("profile", NATIVE),
        "history": data.get("history", []),
        "can_rollback": bool(data.get("prior")),
        "application_changed": False,
    }


def held(data):
    return data.get("until", "") > runner.now().isoformat()


def reserve(db, opp, actor, cmd, key, spec):
    host = runner._lock(db)
    row = db.get(InferenceHost, key, populate_existing=True)
    if not row:
        row = InferenceHost(id=key, serial=0, state={})
        db.add(row)
    token = digest([key, cmd.request_key])
    basis = digest(
        [
            cmd.action,
            cmd.runtime,
            spec["key"] if cmd.action == "compare" else None,
            compare.MANIFEST,
        ]
    )
    data = row.state
    if data.get("restore", {}).get("token") == token:
        if data["restore"]["basis"] != basis:
            raise HTTPException(409)
        return {"state": "replayed"}
    for old in data.get("history", []):
        if old["token"] == token:
            if old["basis"] != basis:
                raise HTTPException(409)
            return {"state": "replayed", "record": old}
    if row.serial != cmd.revision:
        raise HTTPException(409)
    if held(data):
        if data["token"] == token:
            if data["basis"] != basis:
                raise HTTPException(409)
            return {"state": "running"}
        if cmd.action != "baseline":
            return {"state": "busy"}
    if cmd.action == "rollback":
        if not data.get("prior"):
            raise HTTPException(409)
        row.state = {
            **data,
            "profile": data["prior"],
            "prior": None,
            "restore": {"token": token, "basis": basis},
        }
        row.serial += 1
        db.commit()
        return {"state": "restored"}
    if cmd.action == "baseline":
        record = {**measure(cmd, spec), "token": token, "basis": basis}
        row.state = {
            **data,
            "history": [record, *data.get("history", [])][:MAX_RECORDS],
        }
        row.serial += 1
        db.commit()
        return {"state": "done", "record": record}
    if runner._jobs(db) or host.state.get("probe_until", "") > runner.now().isoformat():
        return {"state": "busy"}
    try:
        rt.assert_health(runner._health(host, spec["key"]), True)
    except rt.adapter.Unavailable:
        return {"state": "busy"}
    lease = str(uuid4())
    until = (runner.now() + timedelta(seconds=LEASE)).isoformat()
    row.state = {**data, "token": token, "basis": basis, "lease": lease, "until": until}
    host.state = {**host.state, "probe_token": lease, "probe_until": until}
    db.commit()
    return lease


def execute(db, opp, actor, cmd, key):
    oid = opp.id
    spec = rt.configuration(cmd.runtime)
    lease = reserve(db, opp, actor, cmd, key, spec)
    if isinstance(lease, dict):
        db.rollback()
        return lease
    try:
        record = measure(cmd, spec)
    except (
        rt.adapter.Unavailable,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
        OverflowError,
    ):
        # A faulty adapter must release its reservation and leave native work available.
        # Never persist its exception message, which may contain an excerpt.
        fallback = cmd.model_copy(update={"action": "baseline"})
        record = {
            **measure(fallback, spec),
            "kind": "compare",
            "reason": "unavailable",
            "state": "fallback",
        }
    db.expire_all()
    host = runner._lock(db)
    row = db.get(InferenceHost, key, populate_existing=True)
    if (
        host.state.get("probe_token") != lease
        or not row
        or row.state.get("lease") != lease
        or not held(row.state)
    ):
        raise HTTPException(409)
    host.state = {
        k: v for k, v in host.state.items() if k not in ("probe_token", "probe_until")
    }
    data = {
        k: v
        for k, v in row.state.items()
        if k not in ("lease", "token", "basis", "until")
    }
    token, basis = row.state["token"], row.state["basis"]
    row.state = data
    try:
        _opportunity(db, actor, oid, "owner")
    except HTTPException:
        db.commit()  # Release this lease, without saving a result after a revocation.
        raise
    current = data.get("profile", NATIVE)
    if record["state"] == "done":
        if record["pin"] != current:
            data = {**data, "profile": record["pin"], "prior": current}
    elif current != NATIVE:
        data = {**data, "profile": data.get("prior") or NATIVE, "prior": None}
    record.update(token=token, basis=basis)
    row.state = {**data, "history": [record, *data.get("history", [])][:MAX_RECORDS]}
    row.serial += 1
    db.commit()
    return {"state": record["state"], "record": record}
