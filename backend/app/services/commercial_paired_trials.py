"""Independent rehearsal assignments. Only the per-actor projection leaves this service."""

from collections import defaultdict
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator
from app.schemas.commercial_workspace import StrictModel
from app.services import (
    commercial_pilot as pilot,
    commercial_pilot_cost as ledger,
    commercial_work_record as records,
)
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "pilot_task_set"
BOOK = Path(__file__).resolve().parents[3] / "scripts/fixtures/r15_pilot_pairs.json"
FROZEN = "4622367887bdb60e388db1fc02ca10272d70216d3fed82c4a482856acf3310cb"
Text = Annotated[str, Field(min_length=1, max_length=1600, pattern=r"\S")]
Role = Literal["sales", "sa", "delivery", "service"]
STOP = {"wrong_lot", "proxy", "scope", "wrong_version", "false_signature"}
FINAL = {"completed", "failed", "abandoned"}


class Command(StrictModel):
    action: Literal["assign", "submit", "score", "retell"]
    idempotency_key: str = Field(min_length=1, max_length=120)
    expected_revision: int = Field(ge=0)
    task_ref: Text | None = None
    cohort_id: str | None = Field(default=None, pattern=r"^[\w.-]{1,60}$")
    experience: dict[Role, Literal["new", "experienced"]] | None = None
    lot: Text | None = None
    product: Text | None = None
    outcome: Literal["completed", "returned", "abandoned", "failed"] | None = None
    help_count: int = Field(default=0, ge=0, le=500)
    reason: Text | None = None
    verdict: Literal["pass", "fail", "wrong_lot", "proxy", "scope", "wrong_version", "false_signature"] | None = None
    next_action: Text | None = None
    stop_condition: Text | None = None
    owner: Text | None = None
    due_on: date | None = None

    @model_validator(mode="after")
    def fields(self):
        extras = self.model_fields_set - {"action", "idempotency_key", "expected_revision"}
        required = {
            "assign": {"experience", "cohort_id"},
            "submit": {"task_ref", "lot", "outcome"},
            "score": {"task_ref", "verdict", "reason"},
            "retell": {"task_ref", "next_action", "stop_condition", "owner", "due_on"},
        }[self.action]
        allowed = required | ({"product", "help_count", "reason"} if self.action == "submit" else set())
        if extras - allowed or any(not getattr(self, k) for k in required):
            raise ValueError("请按本次操作填写完整字段")
        if self.action == "assign" and (self.expected_revision or set(self.experience) != set(pilot.ROLES)):
            raise ValueError("请首次分配时指定全部岗位的熟练度")
        if self.action == "submit" and not (self.product if self.outcome == "completed" else self.reason):
            raise ValueError("请提交产物，退回、失败或放弃请登记原因")
        return self


def reviewers(role):
    roles = pilot.ROLES
    i = roles.index(role)
    return roles[i + 1 :] + roles[:i]


def new_set(data, pid, experience, cohort, sequence):
    if data["environment"] != "rehearsal":
        raise HTTPException(409, "合成题只能用于演练，真人观察单另行登记")
    try:
        content = BOOK.read_bytes()
    except OSError as exc:
        raise HTTPException(503, "候选包缺配对题材") from exc
    if sha256(content).hexdigest() != FROZEN:
        raise HTTPException(409, "试题或答案有变，请重新核定")
    cases = {c["kind"]: c["opportunity_id"] for c in reversed(data["cases"])}
    tasks = []
    for n, p in enumerate(json.loads(content)["pairs"]):
        role = p["role"]
        for step in (0, 1):
            variant = p["variants"][(n + sequence // 2 + step) % 2]
            arm = ("baseline", "local")[(n + sequence + step) % 2]
            tasks.append(
                dict(
                    **variant,
                    arm=arm,
                    actual_path=arm,
                    order=step + 1,
                    role=role,
                    experience=experience[role],
                    opportunity_id=cases[p["kind"]],
                    kind=p["kind"],
                    difficulty=p["difficulty"],
                    pair_id=p["pair_id"],
                    deliverable=p["deliverable"],
                    standard=p["standard"],
                    attempts=[],
                    reviews={},
                    retell=None,
                    outcome="assigned",
                )
            )
    return dict(
        pilot_id=str(pid),
        cohort_id=cohort,
        sequence=sequence,
        provenance="rehearsal",
        frozen=FROZEN,
        participants=data["participants"],
        tasks=tasks,
        paused=False,
        incident=None,
        at=pilot.now(),
    )


def ready(tasks, t):
    return t["order"] == 1 or any(
        x["pair_id"] == t["pair_id"] and x["order"] == 1 and x["outcome"] in FINAL for x in tasks
    )


def transition(rec, role, cmd):
    if rec.get("paused") or cmd.action == "assign":
        raise HTTPException(409, "本组已暂停或已冻结")
    tasks = rec["tasks"]
    t = next((x for x in tasks if x["task_ref"] == cmd.task_ref), None)
    if not t:
        raise HTTPException(404, "未分配此题")
    actor = t["role"]
    receiver, *judges = reviewers(actor)
    allowed = {"submit": [actor], "retell": [receiver], "score": judges}
    if role not in allowed[cmd.action]:
        raise HTTPException(403, "不能代其他岗位签认")
    incident = None
    if cmd.action == "submit":
        if not ready(tasks, t) or t["outcome"] in FINAL:
            raise HTTPException(409, "请核对任务顺序和办理状态")
        t["attempts"].append(
            dict(
                at=pilot.now(),
                lot=cmd.lot,
                product=cmd.product,
                help_count=cmd.help_count,
                reason=cmd.reason,
                outcome=cmd.outcome,
            )
        )
        if cmd.lot != t["lot"]:
            incident = "wrong_lot"
        t["outcome"] = "failed" if incident else cmd.outcome
    elif t["outcome"] != "completed":
        raise HTTPException(409, "尚无可交接产物")
    elif cmd.action == "retell":
        if t["retell"]:
            raise HTTPException(409, "首份复述已冻结")
        values = cmd.model_dump(mode="json", include=set(t["answer"]))
        t["retell"] = dict(
            values=values, matched={k: v == values[k] for k, v in t["answer"].items()}, at=pilot.now()
        )
    else:
        if role in t["reviews"]:
            raise HTTPException(409, "已独立评分，不可覆盖")
        t["reviews"][role] = dict(verdict=cmd.verdict, reason=cmd.reason, at=pilot.now())
        if cmd.verdict in STOP:
            incident = cmd.verdict
    if incident:
        rec.update(
            paused=True, incident=dict(task_ref=t["task_ref"], code=incident, role=role, at=pilot.now())
        )
    return rec


def assess(t):
    votes = [v["verdict"] for v in t["reviews"].values()]
    disputed = len(set(votes)) > 1
    judged = len(votes) == 2 and bool(t["retell"])
    eligible = bool(
        judged and not disputed and votes == ["pass", "pass"] and all(t["retell"]["matched"].values())
    )
    return eligible, disputed, judged


def matching(t, data):
    return [
        r
        for r in ledger.current(data.get("worklogs", []))
        if r["provenance"] == data["environment"]
        and all(r[k] == t[k] for k in ("pair_id", "task_ref", "arm", "opportunity_id"))
    ]


def summary(samples):
    from app.services.commercial_trial_audit import audit
    samples = list(samples)
    counts = defaultdict(
        int,
        dict(
            assigned=0,
            completed=0,
            failed=0,
            abandoned=0,
            disputed=0,
            qualified=0,
            pairs=0,
            unjudged=0,
            help_count=0,
            returned=0,
            real_confirmed=0,
        ),
    )
    staff = set()
    novices = {r: {} for r in pilot.ROLES}
    paired = set()
    for rec, data in samples:
        if rec["provenance"] != "rehearsal" or data["environment"] != "rehearsal":
            raise HTTPException(409, "不同来源不可合计")
        actors = rec["participants"]
        staff.update(actors.values())
        grouped = defaultdict(set)
        for t in rec["tasks"]:
            good, disputed, judged = assess(t)
            role = t["role"]
            actor = actors[role]
            counts["assigned"] += 1
            if t["outcome"] in FINAL:
                counts[t["outcome"]] += 1
            counts["help_count"] += sum(a["help_count"] for a in t["attempts"])
            counts["returned"] += sum(a["outcome"] == "returned" for a in t["attempts"])
            counts["disputed"] += disputed
            counts["unjudged"] += t["outcome"] == "completed" and not judged
            if good and not rec["paused"]:
                counts["qualified"] += 1
                grouped[(actor, t["pair_id"])].add(t["arm"])
            if t["arm"] == "local" and t["experience"] == "new":
                work = [
                    r
                    for r in matching(t, data)
                    if r["actor_id"] == actor and r["phase"] != "wait" and r["proficiency"] == "new"
                ]
                mins = ledger.length((r["start"], r["end"]) for r in work)
                passed = bool(
                    good
                    and not rec["paused"]
                    and 0 < mins <= 5
                    and not any(a["help_count"] for a in t["attempts"])
                )
                novices[role][actor] = passed and novices[role].get(actor, True)
        for (actor, _), arms in grouped.items():
            if arms == {"local", "baseline"}:
                counts["pairs"] += 1
                paired.add(actor)
    return dict(
        counts,
        people=len(staff),
        paired_people=len(paired),
        audit=audit(samples),
        novices={k: dict(qualified=sum(v.values()), people=len(v)) for k, v in novices.items()},
    )


def project(rec, role):
    items = []
    if not role:
        return items
    for t in rec["tasks"]:
        receiver, *judges = reviewers(t["role"])
        own = role == t["role"]
        if own and not ready(rec["tasks"], t) or not own and t["outcome"] != "completed":
            continue
        item = {k: t[k] for k in ("task_ref", "deliverable", "outcome")}
        if own:
            item.update(
                view="author",
                done=t["outcome"] in FINAL,
                **{k: t[k] for k in ("pair_id", "arm", "brief", "lot", "opportunity_id")},
            )
        else:
            item["product"] = t["attempts"][-1]["product"]
            if role == receiver:
                item.update(view="receiver", done=bool(t["retell"]))
            elif role in judges:
                item.update(view="judge", done=role in t["reviews"], standard=t["standard"])
            else:
                continue
        if t["retell"] and role in {receiver, t["role"]}:
            item["matches"] = t["retell"]["matched"]
        if len(t["reviews"]) == 2 and role != receiver:
            item["reviews"] = [{k: v[k] for k in ("verdict", "reason")} for v in t["reviews"].values()]
            item["disputed"] = assess(t)[1]
        items.append(item)
    return items


def owner(db, actor, sid):
    try:
        require_role(db, sid, actor, "owner")
    except HTTPException as e:
        if e.status_code == 403:
            return False
        raise
    return True


def context(db, actor, sid, pid):
    require_role(db, sid, actor, "reviewer")
    _, p = records.lookup(db, actor, sid, pilot.PILOT, pid)
    data = p.data
    pilot.check_projects(db, actor, sid, data)
    manager = owner(db, actor, sid)
    if not manager:
        pilot.role_for(actor, data)
    return data, manager


def key(pid):
    return digest([KIND, str(pid)])


def cohort(db, actor, sid, name):
    require_role(db, sid, actor, "owner")
    samples = []
    for item in records.documents(db, actor, sid, KIND):
        rec = item["data"]
        if rec["cohort_id"] != name:
            continue
        data, _ = context(db, actor, sid, UUID(rec["pilot_id"]))
        if rec["participants"] != data["participants"] or rec["frozen"] != FROZEN:
            raise HTTPException(409, "组员或试题版本已变化，请另起一组")
        samples.append((rec, data))
    return samples


def view(db, actor, sid, pid):
    data, manager = context(db, actor, sid, pid)
    rows = records.documents(db, actor, sid, KIND, object_key=key(pid))
    active = (
        data["status"] == "active"
        and data["environment"] == "rehearsal"
        and not pilot.scheduling_stopped(db, sid)
    )
    if not rows:
        return dict(
            revision=0,
            can_assign=manager and active,
            paused=not active,
            cohort_id=None,
            items=[],
            summary=None,
        )
    row = rows[0]
    rec = row["data"]
    role = actor.persona if rec["participants"].get(actor.persona) == str(actor.user_id) else None
    return dict(
        revision=row["revision"],
        can_assign=False,
        paused=rec["paused"] or not active,
        cohort_id=rec["cohort_id"],
        items=project(rec, role),
        summary=summary(cohort(db, actor, sid, rec["cohort_id"])) if manager else None,
    )


def write(db, actor, sid, pid, cmd):
    pilot.lock_space(db, sid)
    data, manager = context(db, actor, sid, pid)
    if data["status"] != "active" or pilot.scheduling_stopped(db, sid) or data["environment"] != "rehearsal":
        raise HTTPException(409, "只对四岗已确认的演练开放")
    if cmd.action == "assign":
        if not manager:
            raise HTTPException(403, "仅负责人可定组")
        seq = len(cohort(db, actor, sid, cmd.cohort_id))
    else:
        role = pilot.role_for(actor, data)
        if not cmd.expected_revision:
            raise HTTPException(409, "请先分配任务")

    def save(_, old):
        if cmd.action == "assign":
            return new_set(data, pid, cmd.experience, cmd.cohort_id, seq)
        if old["participants"] != data["participants"]:
            raise HTTPException(409, "参与人已变化，请另开试点")
        return transition(deepcopy(old), role, cmd)

    pilot.store(
        db, actor, sid, KIND, key(pid), cmd, save, role="owner" if cmd.action == "assign" else "reviewer"
    )
    return view(db, actor, sid, pid)
