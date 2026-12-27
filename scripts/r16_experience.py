"""Sealed synthetic R16 first-turn benchmark. No user data or external calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from types import SimpleNamespace

from r15_blind import SIZES, audit, correct, local, metrics, prediction, sha
from r15_inheritance import BOOK, QUESTIONS, ROOT, fixture

BANK = ROOT / "scripts/fixtures/r16_blind.json"
PIN = "6e7a9e45f3dea03409f07e8350fbaa6db9087005b1339f462281273f6a518888"
RESULT = ROOT / "docs/r16/2.159"
RANK_RULES = [ROOT / f"backend/app/services/commercial_{n}.py" for n in (
    "experience_rank", "experience_guidance", "memory_policy", "skill_search", "skill_view",
)] + [ROOT / f"scripts/{s}.py" for s in ("r15_inheritance", "r15_blind", "r16_experience")]


def protocol():
    return {
        "bank_sha256": PIN, "first_turn_only": True,
        "synthetic": True, "auto_enable": False, "memos": False,
        "sizes": list(SIZES), "slots": ["without", "local", "supplement", "hybrid"],
        "rrf": {"k": 60, "top": 50, "weights": [1, 1]},
        "embedding": "BAAI/bge-large-zh@b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8",
        "context": "same_authorized_cards_across_arms",
        "supplement": "no local result, at most 200 cards, cosine >= .62, gap >= .055",
        "scoring": "exact initial action and approved top-1, both halves required per pair",
        "gates": {"gain_pp": 5, "oral_pct": 85, "risk_recommendations": 0,
                  "leaks": 0, "additional_p95_pct": 20, "failure_continuity_pct": 100},
        "sha256": {str(p.relative_to(ROOT)): sha(p) for p in RANK_RULES + [ROOT / "docs/r14/questions.json"]},
    }


def normalize(q):
    return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", unicodedata.normalize("NFKC", q).casefold())


def checked_questions(questions):
    audit(questions)
    seen = [q[-1] for q in QUESTIONS]
    seen.extend(q[-1] for qs in BOOK["questions"].values() for q in qs)
    projects = set()
    for bank in ("r15_blind", "r15_feedback"):
        for q in json.loads(BANK.with_name(bank + ".json").read_bytes())["cases"]:
            seen.append(q["query"])
            projects.add(q["project_split"])
    old = {normalize(s) for s in seen}
    new = {normalize(q["query"]) for q in questions}
    if len(new) != len(questions) or new & old or any(q["project_split"] in projects for q in questions):
        raise ValueError("previous project or question reused")
    ids = {card[0] for card in BOOK["cards"]}
    for q in questions:
        refs = set(q["allowed_refs"])
        if q["expected_action"] == "apply":
            if not refs <= ids or q["target"] not in refs:
                raise ValueError("missing target in approved methods")
        elif q["expected_action"] == "clarify":
            # A related method labels the context only. It cannot earn points on a required clarification.
            if refs and (not refs <= ids or q["target"] not in refs):
                raise ValueError("unknown context for clarification")
        elif refs or q["target"] is not None:
            raise ValueError("unexpected target for refusal")
    return questions


def cases(seal):
    if seal != protocol() or sha(BANK) != PIN:
        raise ValueError("ranking rules, fixture or question freeze changed")
    return checked_questions(json.loads(BANK.read_bytes())["cases"])


def failures(questions, predictions):
    return [
        dict(case_id=q["case_id"], role=q["role"], kind=q["kind"], oral=q["oral"],
             expected=q["expected_action"], target=q["target"], action=p["action"], first=p["first"])
        for q in questions if not correct(q, p := predictions[q["case_id"]])
    ]


def evaluate(questions):
    out = {"bank_sha256": PIN, "protocol_sha256": sha(RESULT / "protocol.json"), "sizes": {}}
    for n in SIZES:
        cards = [SimpleNamespace(**r, kind="procedure") for r in fixture(n)["cards"]]
        rows = {q["case_id"]: local(cards, q) for q in questions}
        preds = {k: prediction(row["rank"], row["choice"], row["ms"]) for k, row in rows.items()}
        out["sizes"][str(n)] = dict(metrics=metrics(questions, preds), errors=failures(questions, preds),
                                    rows=rows)
        print(f"Scored {n} cards", flush=True)
    return out


def write_new(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["seal", "local"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("refusing to overwrite existing evidence")
    if args.mode == "seal":
        write_new(args.output, protocol())
    else:
        questions = cases(json.loads((RESULT / "protocol.json").read_bytes()))
        write_new(args.output, evaluate(questions))
