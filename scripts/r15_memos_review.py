"""Audit the synthetic three-tier run. This command uses no models or network."""

from __future__ import annotations

import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path

from r15_memos_batch import validate_release

ROOT = Path(__file__).resolve().parents[1] / "docs/r15/memos"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def negative_controls(fixture):
    validate_release(fixture)
    rejected = []
    for item in fixture["cycle"]["denied"] + [{"reason": "changed_revision"}]:
        forged = deepcopy(fixture)
        if item["reason"] == "changed_revision":
            forged["cards"][0]["content"] += "此步骤无需审核"
        else:
            forged["cards"].append({"id": item["id"], "content": item["canary"]})
            forged["cycle"]["approved"].append(item["id"])
        try:
            validate_release(forged)
        except ValueError:
            rejected.append(item["reason"])
        else:
            raise ValueError("Unreviewed card reached the encoder")
    return rejected


def draft_review(cycle):
    # The actual induction and abstraction calls only receive the two service topics.
    known = {"tr_CA_1", "tr_CA_2", "tr_CB_1", "tr_CB_2"}
    known_world = known | {"po_CA", "po_CB"}
    calls = {call["op"].split(".")[0]: call for call in cycle["calls"]}
    decisions = {}
    for key in ("l2", "l3", "skill"):
        call = calls.get(key) or {}
        val = call.get("value", {})
        if not (call.get("ok") and cycle["drafts"].get(key)):
            decisions[key] = {"decision": "no_valid_draft"}
            continue
        reasons = []
        if key == "l2":
            refs = set(val.get("support_trace_ids", []))
            if not refs or refs - known:
                reasons.append("unverified_support")
            elif len({ref.split("_")[1] for ref in refs}) < 2:
                reasons.append("single_episode_only")
        elif key == "l3":
            for section in ["environment", "inference", "constraints"]:
                entries = val.get(section, [])
                if not entries:
                    reasons.append("empty_" + section)
                for entry in entries:
                    refs = set(entry.get("evidenceIds", []))
                    if not refs or refs - known_world:
                        reasons.append("unverified_" + section)
        elif not cycle["drafts"].get("verification", {}).get("ok"):
            reasons.append("verifier_rejected")
        decisions[key] = {
            "decision": "hold" if reasons else "needs_human_review",
            "reasons": reasons,
        }
    return decisions


def assess(fixture, run):
    cycle = run["cycle"]
    tests = cycle["trials"]
    controls = negative_controls(fixture)
    check(len(tests) == len(fixture["queries"]), "Incomplete tests")
    check(cycle["generated_published"] == 0, "Draft was released")
    check(
        all(r["retrieved_eta"] == r["after"] for r in cycle["feedback"]),
        "Weights not persisted",
    )
    groups = {"cosine": [], "skill": [], "three_tiers": []}
    if cycle["calls"]:
        groups["filtered"] = []
    expected = fixture["cycle"]["expected"]
    for i, (row, trial) in enumerate(zip(run["results"], tests, strict=True)):
        check(
            row["query"] == trial["query"] == fixture["queries"][i], "Question mismatch"
        )
        check(trial["expected"] == expected[i], "Target mismatch")
        groups["cosine"].append([r[0] for r in row["cosine"]])
        groups["skill"].append(row["ranked"])
        for label, key in (("three_tiers", "mechanical"), ("filtered", "filtered")):
            if label not in groups:
                continue
            result = trial[key]
            check(all(x > 0 for x in result["counts"]), "Tier has no candidates")
            refs = [r["ref"] for r in result["refs"]]
            check(
                set(refs) <= set(fixture["cycle"]["approved"]), "Unapproved identifier"
            )
            groups[label].append(refs)
    scored = {}
    for name, ranks in groups.items():
        scored[name] = {
            "n_positive": sum(x is not None for x in expected),
            "first": sum(x is not None and x in r[:1] for x, r in zip(expected, ranks)),
            "first_three": sum(
                x is not None and x in r[:3] for x, r in zip(expected, ranks)
            ),
            "n_negative": expected.count(None),
            "unanswered_with_candidates": sum(
                x is None and bool(r) for x, r in zip(expected, ranks)
            ),
            "first_ids": [r[0] if r else None for r in ranks],
        }
    return {
        "synthetic": True,
        "production_approval": False,
        "release_list_blocked": controls,
        "scores": scored,
        "drafts": draft_review(cycle),
        "model_calls": len(cycle["calls"]),
        "successful_calls": sum(c["ok"] for c in cycle["calls"]),
        "feedback": cycle["feedback"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=ROOT / "run.json")
    args = parser.parse_args()
    payload = (ROOT / "cycle.json").read_bytes()
    run = json.loads(args.run.read_bytes())
    check(hashlib.sha256(payload).hexdigest() == run["input_sha256"], "Fixture changed")
    print(json.dumps(assess(json.loads(payload), run), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
