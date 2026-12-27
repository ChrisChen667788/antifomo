"""Append-only release review. This module cannot publish, dispatch, or enable integrations."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from typing import Literal, Annotated
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field, ValidationError, StrictBool, StrictFloat

from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_pilot as pilot, commercial_work_record as records
from app.services.commercial_release_controls import gaps
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "release_register"
Component = Literal["classic", "native", "crm", "mobile", "hybrid", "memos", "rollout"]
Role = Literal["sales", "sa", "delivery", "service"]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
REGISTRY = {
    "classic": {"classic_package": "经典线独立安装与恢复"},
    "native": {"empty": "独立空库办理", "restored": "独立还原办理"},
    "crm": {"permission": "CRM 限域写授权", "reconciliation": "幂等核销与撤权"},
    "mobile": {"loss": "现场丢稿与重录", "consent": "本人授权与失效清理"},
    "hybrid": {"comparison": "普通检索独立对照", "budget": "等质成本"},
    "memos": {"transfer": "跨项目经验继承", "deletion": "多库核销", "budget": "与普通混合的成本对照"},
    "rollout": {"deployment": "目标版本原生交接", "budget": "岗位成本已核"},
}


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def line(component):
    return "classic" if component == "classic" else "commercial"


class Register(StrictModel):
    component: Component
    role: Role
    action: Literal["register", "revoke"]
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
    build_digest: Hash
    scope: str = Field(pattern=r"^[\w.\-]{1,40}$")
    rollback_to: str = Field(pattern=r"^v?\d{1,4}(?:\.\d{1,4}){1,3}$")
    review_on: date
    expires_at: date


class Proof(StrictModel):
    """Content-addressed attestation from the deployment's trusted offline reviewer directory."""

    product_line: Literal["classic", "commercial"]
    space_id: str
    pilot_id: str
    build_digest: Hash
    component: Component
    role: Role
    scope: str
    provenance: Literal["rehearsal", "internal", "customer"]
    fact: str
    issued_on: date
    expires_at: date
    signed_by: str = Field(min_length=1, max_length=80)
    result: Literal["verified", "withdrawn"]
    evidence_sha256: Hash
    values: dict[str, StrictFloat | StrictBool] = Field(default_factory=dict)


def evidence(sid, pid, build):
    """Ignore revoked, inconsistent and missing material. Fail closed for a corrupt index."""
    root = os.environ.get("COMMERCIAL_RELEASE_EVIDENCE_DIR")
    if not root:
        return []
    folder = Path(root)
    if not folder.is_absolute() or folder.is_symlink():
        return []

    def raw(name):
        f = folder / name
        info = f.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 262144:
            raise ValueError("invalid receipt file")
        return f.read_bytes()

    result = []
    try:
        names = json.loads(raw(f"{sid}-{pid}-{build}.json"))
        if not isinstance(names, list) or len(names) > 256:
            return []
        import re

        for code in names:
            if not isinstance(code, str) or not re.fullmatch(r"[0-9a-f]{64}", code):
                return []
            body = raw(f"{code}.json")
            if sha256(body).hexdigest() != code:
                return []
            fact = Proof.model_validate_json(body)
            if (fact.space_id, fact.pilot_id, fact.build_digest) != (str(sid), str(pid), build):
                continue
            if fact.product_line != line(fact.component):
                continue
            result.append((code, fact))
    except (OSError, ValueError, ValidationError, TypeError):
        return []
    return result


def expansion_requirements(data, quality, capacity):
    errors = []
    for role in pilot.ROLES:
        proof = data["confirmations"].get(role, {})
        if (
            data["environment"] == "rehearsal"
            or proof.get("attestation") != "participant"
            or proof.get("actor_id") != data["participants"].get(role)
        ):
            errors.append("缺本人确认 · " + role)
    for n, c in enumerate(data["cases"], 1):
        if c["opportunity_id"] not in quality:
            errors.append(f"缺有效质量样本 · 项目 {n}")
    for key, label in (("target", "目标负载"), ("2.20", "2.20 连续 24 小时"), ("2.21", "2.21 连续 24 小时")):
        if capacity.get(key, {}).get("status") != "passed":
            errors.append("缺" + label)
    if not any(d["choice"] == "expand" for d in data["decisions"]):
        errors.append("缺原试点扩围决定")
    return errors


def live_checks(db, actor, sid, pid, data):
    from app.services.commercial_pilot_capacity import readiness
    from app.services.commercial_quality import dashboard

    ids = {x["opportunity_id"] for x in data["cases"]}
    board = dashboard(db, actor, sid, opportunity_ids=ids)
    policy = board["policy"]
    quality = {
        s["data"]["opportunity_id"]
        for s in board["samples"]
        if policy
        and board["gates"]["status"] == "observed"
        and s["data"]["policy_revision"] == policy["revision"]
        and s["data"]["provenance"] != "synthetic"
        and any(v["workflow"] == "assisted" and v["outcome"] != "excluded" for v in s["data"]["observations"])
    }
    return expansion_requirements(data, quality, readiness(sid, pid)["checks"])


def assess(component, role, scope, proofs, source, expansion, reviewer, asof):
    from app.services.commercial_paired_costs import gates

    facts = {}
    for code, p in proofs:
        if (p.component, p.role, p.scope, p.provenance) != (component, role, scope, source):
            continue
        if p.fact not in REGISTRY[component] or not p.issued_on <= asof <= p.expires_at:
            continue
        if p.signed_by == reviewer:
            continue
        facts.setdefault(p.fact, {})[code] = p
    valid = {
        tag: next(iter(receipts.items()))
        for tag, receipts in facts.items()
        if len(receipts) == 1 and next(iter(receipts.values())).result == "verified"
    }
    missing = [label for tag, label in REGISTRY[component].items() if tag not in valid]
    missing += gaps(component, valid)
    if component == "rollout":
        missing += expansion
    if component == "native":
        if len(valid) == 2 and len({p.evidence_sha256 for _, p in valid.values()}) != 2:
            missing.append("两条安装路径不能复用同一凭据")
        for tag, (_, p) in valid.items():
            v = p.values
            if not (
                v.get("steps") == 7
                and v.get("independent") is True
                and v.get("signed_pair") is True
                and all(
                    type(v.get(k)) in (int, float)
                    for k in ("denied_downloads", "external_calls", "help_count")
                )
                and v.get("denied_downloads") == 0
                and v.get("external_calls") == 0
                and v.get("help_count") == 0
            ):
                missing.append(REGISTRY[component][tag] + "未达标")
    if component in {"hybrid", "memos"}:
        metrics = valid["budget"][1].values if "budget" in valid else {}
        check = gates(
            metrics,
            metrics.get("base_minutes"),
            metrics.get("actual_minutes"),
            equivalent=metrics.get("equivalent") is True,
            priced=metrics.get("priced") is True,
            cheaper_hybrid=component == "memos" and metrics.get("cheaper_hybrid") is not False,
        )
        if not check["eligible_for_review"]:
            missing.append("岗位七项准入或成本证据不足")
    if source == "rehearsal" and component != "native":
        missing.append("演练不能代签")
    state = "hold" if component in {"crm", "mobile", "rollout"} else "pending"
    if not missing:
        state = "limited" if component == "native" else "ready"
        if component == "crm" and valid["permission"][1].values.get("production_scope") is False:
            state = "sandbox"
    return state, missing, sorted(code for code, _ in valid.values())


def evaluate(build, component, role, source, proofs, expansion, reviewer, previous=None, cmd=None):
    now = today()
    scope = cmd.scope if cmd else previous["scope"] if previous else ""
    state, missing, refs = assess(component, role, scope, proofs, source, expansion, reviewer, now)
    if cmd and cmd.action == "revoke":
        state = "revoked"
        missing = ["已撤销，需重新审核"]
    elif previous and not cmd:
        if previous["state"] == "revoked":
            state = "revoked"
            missing = ["已撤销，需重新审核"]
        elif (
            date.fromisoformat(previous["expires_at"]) < now
            or date.fromisoformat(previous["review_on"]) <= now
        ):
            state = "pending"
            missing.append("复核日已到或记录已过期")
        elif refs != previous["receipt_digests"] or state != previous["state"]:
            state = "pending"
            missing.append("依据已变，须重新登记")
    entry = dict(
        component=component,
        role=role,
        product_line=line(component),
        state=state,
        missing=missing,
        revision=cmd.expected_revision + 1 if cmd else previous["revision"] if previous else 0,
        build_digest=build,
        scope=scope,
        reviewer="空间负责人",
        receipt_digests=refs,
        provenance=source,
    )
    for k in ("review_on", "expires_at", "rollback_to"):
        entry[k] = str(getattr(cmd, k)) if cmd else previous[k] if previous else ""
    return dict(**entry, digest=digest(entry))


def lookup(db, actor, sid, pid):
    require_role(db, sid, actor, "owner")
    _, p = records.lookup(db, actor, sid, pilot.PILOT, pid)
    pilot.check_projects(db, actor, sid, p.data)
    rows = records.documents(db, actor, sid, KIND, object_key=digest([KIND, str(pid)]))
    return p.data, rows[0]["data"]["history"] if rows else []


def latest(history, build, component, role):
    return next(
        (
            x
            for x in reversed(history)
            if (x["build_digest"], x["component"], x["role"]) == (build, component, role)
        ),
        None,
    )


def view(db, actor, sid, pid, build):
    data, history = lookup(db, actor, sid, pid)
    build = build or (history[-1]["build_digest"] if history else None)
    items = []
    if build:
        proofs = evidence(sid, pid, build)
        expansion = live_checks(db, actor, sid, pid, data)
        for component in REGISTRY:
            for role in pilot.ROLES:
                items.append(
                    evaluate(
                        build,
                        component,
                        role,
                        data["environment"],
                        proofs,
                        expansion,
                        str(actor.user_id),
                        latest(history, build, component, role),
                    )
                )
    return dict(revision=len(history), build_digest=build, items=items, history=history, external_actions=0)


def append(db, actor, sid, pid, cmd):
    pilot.lock_space(db, sid)
    data, _ = lookup(db, actor, sid, pid)

    def save(_, old):
        history = old.get("history", [])
        prior = latest(history, cmd.build_digest, cmd.component, cmd.role)
        if not today() < cmd.review_on <= today() + timedelta(
            days=30
        ) or not cmd.review_on <= cmd.expires_at <= today() + timedelta(days=90):
            raise HTTPException(422, "请在未来 30 天内复核，有效期最长 90 天且不早于复核日")
        if cmd.action == "revoke":
            if not prior or prior["state"] == "revoked" or prior["scope"] != cmd.scope:
                raise HTTPException(409, "仅可撤销当前候选、岗位和范围的原登记")
        elif pilot.scheduling_stopped(db, sid):
            raise HTTPException(409, "试点已停止")
        elif any(
            x["build_digest"] == cmd.build_digest
            and x["component"] == cmd.component
            and x["role"] == cmd.role
            and x["scope"] == cmd.scope
            and x["state"] == "revoked"
            for x in history
        ):
            # Old attestations cannot override a withdrawal on the same build.
            raise HTTPException(409, "已撤销，需新范围或新候选")
        review = evaluate(
            cmd.build_digest,
            cmd.component,
            cmd.role,
            data["environment"],
            evidence(sid, pid, cmd.build_digest),
            live_checks(db, actor, sid, pid, data),
            str(actor.user_id),
            prior,
            cmd,
        )
        return dict(history=[*history, review])

    pilot.store(db, actor, sid, KIND, digest([KIND, str(pid)]), cmd, save)
    return view(db, actor, sid, pid, cmd.build_digest)
