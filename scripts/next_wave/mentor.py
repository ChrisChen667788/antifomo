"""Review an authorized case snapshot, practise locally or score an arm schedule."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from mentor_case import Case, case_review, example_case, fingerprint
from mentor_trial import Outcomes, Trial, plan, sample_attempts, sample_trial, score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate_field")
    return result


def load(path, model):
    if path.is_symlink() or not path.is_file():
        raise ValueError("input_file")
    with path.open("rb") as stream:
        data = stream.read(4_194_305)
    if len(data) > 4_194_304:
        raise ValueError("input_size")
    return model.model_validate(json.loads(data.decode(), object_pairs_hook=unique))


def book():
    rows = json.loads((ROOT / "docs/r14/questions.json").read_text())["cards"]
    cards = {
        key: SimpleNamespace(
            id=key,
            role=role,
            title=title,
            steps=step,
            stop=stop,
            handoff=out,
            content=f"适用岗位：{role}\n适用情形：{title}\n停止或转人工的条件：{stop}\n办理步骤：\n{step}\n交给下一岗的产物：{out}",
        )
        for key, role, title, step, stop, out in rows
    }
    with (ROOT / "docs/r15/questions.tsv").open() as file:
        questions = list(csv.reader(file, delimiter="\t"))[1:]
    if len(cards) != 16 or len(questions) != 52:
        raise ValueError("unexpected_fixture")
    return cards, questions


STEPS = ("S1", "S3", "P1", "P3", "D1", "C3")


def train(answers):
    cards, questions = book()
    if len(answers) > len(STEPS):
        raise ValueError("training_complete")
    for i, selection in enumerate(answers):
        if selection not in cards:
            raise ValueError("unknown_choice")
        if selection != STEPS[i]:
            return {
                "stage": i + 1,
                "retry": True,
                "review": cards[STEPS[i]].stop,
                "accepted": answers[:i],
                "independent": False,
            }
    index = len(answers)
    if index == len(STEPS):
        return {
            "complete": True,
            "handoff": [cards[k].handoff for k in STEPS],
            "practice_only": True,
        }
    key = STEPS[index]
    c = cards[key]
    prompt = next(q for role, _, k, q in questions if k == key and c.role == role)
    hints = [c.steps, c.stop] if index < 2 else [c.stop] if index < 4 else []
    return {
        "stage": index + 1,
        "role": c.role,
        "question": prompt,
        "hints": hints,
        "choices": {k: a.title for k, a in cards.items() if a.role == c.role},
        "previous_handoff": cards[answers[-1]].handoff if index else None,
        "practice_only": True,
    }


def replay():
    from app.services.commercial_experience_rank import rank_experience

    cards, questions = book()
    rows = []
    for role, _, goal, query in questions:
        matches, _, choice = rank_experience(query, list(cards.values()), role=role)
        top = matches[0].id if matches else None
        rows.append((role, choice, top, goal))
    return rows


def exit_drill():
    # Import lazily so all other local operations work without a runtime or provider.
    from app.services.commercial_v4_memory_trial import Rehearsal, digest

    initial = replay()
    example = example_case()["procedure"]
    data = {
        "fields": {
            f: example[f]
            for f in ("condition", "question", "stop", "handoff", "verify")
        },
        "scope": "synthetic",
        "job": "售前",
        "region": "sim",
        "stage": "qualified",
        "purpose": "dry_run",
        "version": 1,
        "expires": "session",
    }
    memory = Rehearsal()
    token = memory.accept(data, enabled=True, consent=True)
    memory.index(token, data["scope"], current=True)
    if (
        memory.status(token, data["scope"], digest(data["fields"]))
        != "verified_locally"
    ):
        raise ValueError("not_visible")
    stopped = memory.stop(token)
    if memory.status(token, data["scope"], digest(data["fields"])) != "stopped":
        raise ValueError("not_stopped")
    try:
        memory.accept(data, enabled=True, consent=True)
    except PermissionError:
        pass
    else:
        raise ValueError("revoked_reaccepted")
    final = replay()
    return {
        "kind": "synthetic",
        "rehearsal": stopped,
        "unchanged": initial == final,
        "rows": len(initial),
        "roles": sorted({r[0] for r in initial}),
        "before": fingerprint(initial),
        "after": fingerprint(final),
        "targeted": sum(r[3] != "-" for r in final),
        "target_hits": sum(r[2] == r[3] for r in final if r[3] != "-"),
        "misses": [
            {
                "question": n,
                "job": r[0],
                "action": r[1],
                "actual": r[2],
                "expected": r[3],
            }
            for n, r in enumerate(final, 1)
            if r[3] != "-" and r[3] != r[2]
        ],
        "non_target_with_result": sum(r[2] is not None for r in final if r[3] == "-"),
        "auto_enable": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="cmd", required=True)
    commands.add_parser("example").add_argument(
        "name", choices=["case", "trial", "outcomes"]
    )
    procedure = commands.add_parser("case")
    procedure.add_argument("input", type=Path)
    procedure.add_argument("--confirm")
    procedure.add_argument(
        "--checked",
        nargs="+",
        choices=["person", "customer", "quote", "project"],
        default=[],
    )
    commands.add_parser("train").add_argument("answers", nargs="*")
    commands.add_parser("plan").add_argument("trial", type=Path)
    result = commands.add_parser("score")
    result.add_argument("trial", type=Path)
    result.add_argument("outcomes", type=Path)
    commands.add_parser("exit-drill")
    args = cli.parse_args()

    # Restrict the CLI only. Never install process hooks when imported in the app.
    def offline(event, _):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise PermissionError("offline_only")

    sys.addaudithook(offline)
    try:
        if args.cmd == "example":
            data = {
                "case": example_case,
                "trial": sample_trial,
                "outcomes": sample_attempts,
            }[args.name]()
        elif args.cmd == "case":
            data = case_review(
                load(args.input, Case), confirm=args.confirm, checked=args.checked
            )
        elif args.cmd == "train":
            data = train(args.answers)
        elif args.cmd == "plan":
            data = plan(load(args.trial, Trial))
        elif args.cmd == "score":
            data = score(load(args.trial, Trial), load(args.outcomes, Outcomes))
        else:
            data = exit_drill()
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        # Never echo case fragments, paths or private validation errors.
        code = (
            str(exc)
            if type(exc) is ValueError
            and len(str(exc)) < 40
            and str(exc).isascii()
            and str(exc).replace("_", "").isalpha()
            else "invalid_input"
        )
        cli.error(code)


if __name__ == "__main__":
    main()
