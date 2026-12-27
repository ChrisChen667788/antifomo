"""A deterministic synthetic exercise of the production pairing and costing services.
Scripts set all efforts and judgments. Never interpret these as observed human results.
"""

from pathlib import Path
import argparse
import json
import sys
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services import (
    commercial_paired_trials as trials,
    commercial_paired_costs as costs,
)
from app.services.commercial_runtime import digest


def uid(k):
    return str(uuid5(NAMESPACE_URL, "af-r16-synthetic/" + k))


def cycle(i):
    roles = trials.pilot.ROLES
    people = {role: uid(f"{i}-{role}") for role in roles}
    experience = "new" if i < 4 else "experienced"
    data = dict(
        participants=people,
        worklogs=[],
        start_date="2026-12-01",
        environment="rehearsal",
        cases=[
            dict(kind=k, opportunity_id=uid(f"{i}-{k}"))
            for k in ("ai", "digital", "insufficient")
        ],
    )
    rec = trials.new_set(
        data, uid(str(i)), dict.fromkeys(roles, experience), "r16-virtual", i
    )
    raw = []
    for j, t in enumerate(rec["tasks"]):
        role, arm = t["role"], t["arm"]
        code = f"{i}-{j}"
        local = arm == "local"

        def apply(actor, action, **values):
            trials.transition(
                rec,
                actor,
                trials.Command(
                    action=action,
                    task_ref=t["task_ref"],
                    expected_revision=1,
                    idempotency_key=code + action + actor + str(len(t["attempts"])),
                    **values,
                ),
            )

        incident = t["kind"] == "insufficient" and local
        returned = incident and (role, i) in [("sa", 2), ("delivery", 4)]
        help_needed = incident and (role, i) in [("sa", 3), ("sales", 3)]
        outcome = (
            "abandoned"
            if incident and (role, i) == ("delivery", 6)
            else "failed"
            if incident and (role, i) == ("service", 2)
            else "completed"
        )
        if returned:
            apply(
                role, "submit", lot=t["lot"], outcome="returned", reason="待补独立依据"
            )
        apply(
            role,
            "submit",
            lot=t["lot"],
            product="合成 " + t["deliverable"] if outcome == "completed" else None,
            help_count=int(help_needed),
            outcome=outcome,
            reason="合成终止" if outcome != "completed" else None,
        )
        receiver, *judges = trials.reviewers(role)
        if outcome == "completed":
            words = dict(t["answer"])
            if incident and role == "delivery" and i == 3:
                words["owner"] = "复述漏项"
            apply(receiver, "retell", **words)
            for judge in judges:
                apply(judge, "score", verdict="pass", reason="预设合成判定")
        minutes = (4 if i < 4 else 3) if local else (7 if i < 4 else 5)
        if i >= 4 and role == "sa" and local:
            minutes = 6
        rows = []

        def log(r, phase, start, length, fee=None):
            rate = (9000 + roles.index(r) * 3000) if phase != "wait" else None
            line = dict(
                actor_id=people[r],
                role=r,
                id=uid(code + phase + r),
                provenance="rehearsal",
                opportunity_id=t["opportunity_id"],
                pair_id=t["pair_id"],
                arm=arm,
                task_ref=t["task_ref"],
                proficiency=experience,
                difficulty=t["difficulty"],
                phase=phase,
                hourly_fen=rate,
                start=j * 30 + start,
                end=j * 30 + start + length,
                outcome="qualified" if outcome == "completed" else outcome,
            )
            if fee:
                line["expense"] = dict(
                    category=fee[0],
                    fen=fee[1],
                    share_bp=10000,
                    expense_id=code + "-" + fee[0],
                )
            data["worklogs"].append(line)
            rows.append(
                dict(
                    actor=r,
                    phase=phase,
                    start=line["start"],
                    end=line["end"],
                    hourly_fen=rate,
                    fee=fee,
                )
            )

        log(role, "prepare", 0, 1, ("storage", 4))
        log(role, "work", 1, minutes - 1, ("inference", 28) if local else None)
        log(role, "wait", minutes, 2, ("operations", 8))
        if returned:
            log(role, "rework", 10, 2)
        if help_needed:
            log(receiver, "help", 4, 2)
        if outcome == "completed":
            log(receiver, "check", 13, 1)
            for n, judge in enumerate(judges):
                log(judge, "review", 15, 1, ("review", 40) if not n else None)
        raw.append(
            dict(
                cohort=i,
                role=role,
                experience=experience,
                pair=t["pair_id"],
                arm=arm,
                order=t["order"],
                task=t["task_ref"],
                outcome=outcome,
                helped=help_needed,
                returned=returned,
                votes=[x["verdict"] for x in t["reviews"].values()],
                retold=(t["retell"] or {}).get("matched", {}),
                rows=rows,
            )
        )
    return (rec, data), raw


def exercise():
    samples, raw = zip(*(cycle(i) for i in range(8)))
    raw = sum(raw, [])
    report = dict(
        mode="synthetic_preassigned",
        human_participants=0,
        actual_roi=None,
        source_sha256=digest(raw),
        summary=trials.summary(samples),
        costs=costs.aggregate(samples),
    )
    assert report["summary"]["assigned"] == len(raw) == 192
    assert not report["summary"]["audit"]["blockers"]
    assert report["summary"]["abandoned"] == report["summary"]["failed"] == 1
    assert report["costs"]["unmatched_logs"] == 0
    return raw, report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    target = parser.parse_args().out
    raw, report = exercise()
    target.mkdir(parents=True, exist_ok=True)
    for suffix, data in [("observations", raw), ("report", report)]:
        (target / ("2.163-" + suffix + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        )
    print(report["summary"]["audit"]["novice"])
    print(
        [
            (x["role"], x["experience"], x["saving_pct"])
            for x in report["costs"]["comparisons"]
            if x["base"] == "baseline"
        ]
    )
