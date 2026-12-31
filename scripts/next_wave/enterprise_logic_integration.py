"""Verify local HTTP parity or replay scripted job tasks with frozen inputs."""

import argparse
import json
from pathlib import Path

import enterprise_event_trial as event
from enterprise_logic_trial import questions


def parity():
    from enterprise_structured_http import replay

    folder = event.DOCS / "questions"
    rows = event.load(folder, sorted(f.name for f in folder.glob("*.json")))
    rows += questions() + questions(True) + questions(audit=True)
    if len(rows) != 828 or len({q["text"] for q in rows}) != len(rows):
        raise ValueError("Cohort drift")
    inputs = [
        (q["kind"], pos, q["text"], q["role"], q["gold"]) for pos, q in enumerate(rows)
    ]
    return replay("logic", inputs=inputs)


def scripts(base):
    from enterprise_action_pairs import measure
    from enterprise_role_pairs import process

    if base.resolve() == event.HERE:
        raise ValueError("Select a distinct historical implementation")
    with process(base.resolve()) as prior, process(event.HERE) as newer:
        record = measure({"baseline": prior, "candidate": newer})
        prior(None)
        newer(None)
    return {"synthetic": True, "human_participants": 0, "roles": record}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--http", action="store_true")
    group.add_argument("--roles-against", type=Path, metavar="HISTORICAL_SOURCE")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = parity() if args.http else scripts(args.roles_against)
    with args.out.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    raise SystemExit(int(bool(result.get("mismatches"))))
