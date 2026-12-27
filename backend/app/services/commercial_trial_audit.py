"""Owner-only, aggregate diagnostics. Never authorize a pilot or claim human outcomes."""

from collections import Counter, defaultdict
from hashlib import sha256
import json

from fastapi import HTTPException

from app.services import commercial_pilot_cost as ledger


def audit(samples):
    from app.services import commercial_paired_trials as trials

    content = trials.BOOK.read_bytes()
    if sha256(content).hexdigest() != trials.FROZEN:
        raise HTTPException(409, "请核对题组版本")
    material = json.loads(content)["pairs"]
    groups = defaultdict(Counter)
    people = defaultdict(dict)
    incidents = Counter()
    receiver_totals = defaultdict(Counter)
    mismatch = set()
    trials_seen = set()
    for rec, data in samples:
        if rec["provenance"] != "rehearsal" or data["environment"] != "rehearsal":
            raise HTTPException(409, "来源不同")
        if rec["pilot_id"] in trials_seen:
            mismatch.add("重复试点")
            continue
        trials_seen.add(rec["pilot_id"])
        if (
            rec["frozen"] != trials.FROZEN
            or rec["participants"] != data["participants"]
            or len(set(rec["participants"].values())) != 4
        ):
            mismatch.add("题组或登记人员已变")
        if rec.get("incident"):
            incidents[rec["incident"]["code"]] += 1
        cases = {c["kind"]: c["opportunity_id"] for c in reversed(data["cases"])}
        assigned = {(t["pair_id"], t["arm"]): t for t in rec["tasks"]}
        if len(assigned) != len(rec["tasks"]) or len(assigned) != len(material) * 2:
            mismatch.add("配对端缺失或重复")
        for n, p in enumerate(material):
            who = rec["participants"][p["role"]]
            for i in (0, 1):
                seq = rec["sequence"]
                arm = ("baseline", "local")[(n + seq + i) % 2]
                t = assigned.get((p["pair_id"], arm))
                expected = p["variants"][(n + seq // 2 + i) % 2]
                if (
                    not t
                    or any(t.get(k) != v for k, v in expected.items())
                    or any(
                        t[k] != p[k]
                        for k in (
                            "role",
                            "kind",
                            "standard",
                            "difficulty",
                            "deliverable",
                        )
                    )
                    or (
                        t["order"] != i + 1
                        or t["opportunity_id"] != cases.get(p["kind"])
                        or t["actual_path"] != arm
                    )
                ):
                    mismatch.add("题面、难度、项目或先后顺序不一致")
                    continue
                role = t["role"]
                receiver, *judges = trials.reviewers(role)
                good, disputed, _ = trials.assess(t)
                done = t["outcome"] == "completed"
                retell = t.get("retell") or {}
                complete = bool(
                    done and retell and retell.get("values") == expected["answer"]
                )
                rows = trials.matching(t, data)
                own = [
                    r
                    for r in rows
                    if r["actor_id"] == who
                    and r["role"] == role
                    and r["phase"] != "wait"
                ]
                mins = ledger.length((r["start"], r["end"]) for r in own)
                consistent = all(r["proficiency"] == t["experience"] for r in own)
                if not consistent:
                    mismatch.add("计时与分配的熟练度不符")
                qualified = (
                    done
                    and good
                    and complete
                    and not rec["paused"]
                    and set(t["reviews"]) == set(judges)
                )
                assistance = any(r["phase"] == "help" for r in rows) or any(
                    a["help_count"] for a in t["attempts"]
                )
                timely = qualified and consistent and 0 < mins <= 5 and not assistance
                counters = groups[role, t["experience"], arm]
                counters.update(
                    assigned=1,
                    first=int(i == 0),
                    qualified=int(qualified),
                    timely=int(timely),
                    repeated=max(0, len(t["attempts"]) - 1),
                    assisted=int(assistance),
                    no_time=int(not mins),
                    overtime=int(mins > 5),
                    disputed=int(disputed),
                    failed=int(t["outcome"] == "failed"),
                    abandoned=int(t["outcome"] == "abandoned"),
                )
                receiver_totals[receiver, arm].update(
                    assigned=1, submitted=int(bool(retell)), complete=int(complete)
                )
                if arm == "local" and t["experience"] == "new":
                    history = people[role].setdefault(who, {})
                    history[p["pair_id"]] = bool(
                        timely and history.get(p["pair_id"], True)
                    )
    gates = {}
    for role in ("sales", "sa"):
        pop = people[role]
        num = sum(len(x) == 3 and all(x.values()) for x in pop.values())
        gates[role] = dict(
            people=len(pop),
            qualified=num,
            meets=bool(
                len(pop) >= 4
                and 4 * num >= 3 * len(pop)
                and not incidents
                and not mismatch
            ),
        )
    return dict(
        protocol_sha256=trials.FROZEN,
        blockers=sorted(mismatch),
        incidents=dict(incidents),
        novice=gates,
        groups=[
            dict(role=k[0], experience=k[1], arm=k[2], **v)
            for k, v in sorted(groups.items())
        ],
        handoffs=[
            dict(receiver=k[0], arm=k[1], **v)
            for k, v in sorted(receiver_totals.items())
        ],
        human_result=None,
        eligible_for_release=False,
    )
