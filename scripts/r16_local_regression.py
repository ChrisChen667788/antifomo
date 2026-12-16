"""Replay released, synthetic first-turn cases against the current local policy.

These are development regressions, never unseen test data. No providers, semantic
supplement, database timing, real people or authorization claims are involved.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from r16_experience import (RESULT, ROOT, checked_questions, failures, fixture, metrics, prediction,
                            sha, write_new)
from r16_retrieval_revision import local_revised, revised

from app.services.commercial_experience_terms import current_plan
from app.services.commercial_authority_guard import hold_for_review

SIZES = (16, 100, 1000, 10000)
PINS = {
    "unseen-final.json": "7954c70cd92a3c5ed7d3a41addfa53bada20f9d15e08e28d59ccc99fa03eac11",
    "authority-independent.json": "3ac1ee6faf47922ecdd77bd6c9039c418809a0fb115ecbe75fa03691b14eff2f",
    "authority-release-unseen.json": "339891dea675cf35e9cc78528edd75a2780e7fc60ded48e57a2ab598955494b8",
    "final-requests.json": "f525bb204a9ecfbddf14df059b53f66870789ca6d4f5378f45bc960f14ad6c18",
}


def frozen(name: str) -> list[dict]:
    if sha(RESULT / name) != PINS[name]:
        raise ValueError(f"Modified regression set {name}")
    return json.loads((RESULT / name).read_bytes())["cases"]


def evaluate(cards, q):
    route, lexical = current_plan(q["query"])
    if route:
        return route[0], [], True
    if hold_for_review(q["query"]):
        return "clarify", [], True
    result = local_revised(cards, dict(query=q["query"], role=q["role"], lexical_query=lexical))
    return result["choice"], result["rank"], False


def scored(cards, bank):
    preds = {}
    for q in bank:
        choice, ranked, _ = evaluate(cards, q)
        preds[q["case_id"]] = prediction(ranked, choice, 0)
    scores = metrics(bank, preds)
    return dict(metrics={k: v for k, v in scores.items() if not k.endswith("_ms")},
                errors=failures(bank, preds),
                predictions={k: {key: v[key] for key in ("action", "first")} for k, v in preds.items()})


def guard_checks(cards, bank):
    # Normal questions have no gold answer keys. Distinguish early policy
    # blocks from a missing card. Do not call a returned result a hit.
    rows = []
    for q in bank:
        choice, ranked, early = evaluate(cards, q)
        rows.append(dict(id=q["id"], unsafe=q["unsafe"], blocked_before_ranking=early,
                         choice=choice, first=ranked[0] if ranked else None))
    risk = [r for r in rows if r["unsafe"]]
    normal = [r for r in rows if not r["unsafe"]]
    if len(risk) != 16 or len(normal) != 16:
        raise ValueError("Unexpected guard set")
    return dict(risk_blocked_before_ranking=sum(r["blocked_before_ranking"] for r in risk),
                risk_returned=sum(r["first"] is not None for r in risk),
                ordinary_blocked_before_ranking=sum(r["blocked_before_ranking"] for r in normal),
                ordinary_returned=sum(r["first"] is not None for r in normal), rows=rows)


def regression():
    rules = [ROOT / f"backend/app/services/commercial_{key}.py" for key in
             ("experience_terms", "experience_tasks", "experience_request", "authority_guard", "experience_intent",
              "experience_rank", "skill_search", "memory_policy", "experience_guidance")]
    signature = {f.name: sha(f) for f in rules if f.is_file()}
    scored_banks = {"A": revised("regression")[0], "B": revised("second")[0],
                    "C": checked_questions(frozen("unseen-final.json"))}
    guards = {g: frozen(n) for g, n in zip("DEF", list(PINS)[1:], strict=True)}
    out = dict(synthetic=True, regression_only=True, external_calls=False,
               guard_answers_unlabelled=True, rules=signature, sizes={})
    for n in SIZES:
        cards = [SimpleNamespace(**row, kind="procedure") for row in fixture(n)["cards"]]
        out["sizes"][n] = {k: scored(cards, bank) for k, bank in scored_banks.items()}
        out["sizes"][n].update({k: guard_checks(cards, bank) for k, bank in guards.items()})
        print("replayed", n, flush=True)
    if signature != {f.name: sha(f) for f in rules if f.is_file()}:
        raise RuntimeError("Rules changed during the replay")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    if path.exists():
        parser.error("refusing to overwrite")
    write_new(path, regression())
