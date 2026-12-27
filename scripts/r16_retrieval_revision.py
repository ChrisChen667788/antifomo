"""Post-review revision. New questions are available only after a separate protocol freeze."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from r16_experience import (BANK, RESULT, ROOT, SIZES, cases, checked_questions, failures, fixture, metrics,
                            normalize, prediction, protocol, sha, write_new)
from app.services.commercial_experience_intent import plan
from app.services.commercial_experience_rank import rank_experience
from app.services import commercial_skill_search as search

SECOND = BANK.with_name("r16_blind_2.json")
PIN_2 = "ad15ae378478dd7b855fb330afd193e724700d98f92b4e5315f555046e0daf03"


def seal():
    meta = protocol()
    meta["previous"] = meta["bank_sha256"]
    meta["bank_sha256"] = PIN_2
    files = [Path(__file__), ROOT / "backend/app/services/commercial_experience_intent.py"]
    files.extend(ROOT / f"scripts/r16_{name}.py" for name in ("retrieval", "retrieval_pg", "dense", "retrieval_graph"))
    meta["revision_sha256"] = {str(p.relative_to(ROOT)): sha(p) for p in files}
    return meta


def policy(q):
    branch, lexical_query = plan(q["query"])
    return {**q, "lexical_query": lexical_query}, branch[0] if branch else None


def local_revised(cards, request):
    start = perf_counter()
    text = request["query"]
    order, _, choice = rank_experience(request["lexical_query"], cards, role=request["role"])
    eligible = [r for r in order if not search.blocked(text, r)]
    stopped = bool((order and not eligible) or search.clarify_between(text, eligible))
    return {"rank": [] if stopped else [r.id for r in eligible[:50]],
            "protected": stopped or choice == "source_required",
            "choice": "clarify" if stopped else choice,
            "ms": (perf_counter()-start)*1000}


def revised(name):
    original = cases(json.loads((RESULT / "protocol.json").read_bytes()))
    if name == "regression":
        meta = seal()
        meta["bank_sha256"] = meta["previous"]
        meta["regression_only"] = True
        return original, meta, policy
    meta = json.loads((RESULT / "protocol-second.json").read_bytes())
    if name != "second" or meta != seal() or sha(SECOND) != PIN_2:
        raise ValueError("revised implementation or second question freeze changed")
    rows = checked_questions(json.loads(SECOND.read_bytes())["cases"])
    if {normalize(q["query"]) for q in original} & {normalize(q["query"]) for q in rows}:
        raise ValueError("questions reused")
    if {q["project_split"] for q in original} & {q["project_split"] for q in rows}:
        raise ValueError("projects reused")
    return rows, meta, policy


def regression(sizes=SIZES):
    questions, meta, _ = revised("regression")
    out = {"protocol": meta, "sizes": {}}
    for n in sizes:
        cards = [SimpleNamespace(**r, kind="procedure") for r in fixture(n)["cards"]]
        preds = {}
        for q in questions:
            request, branch = policy(q)
            if branch:
                result = prediction([], branch, 0)
            else:
                row = local_revised(cards, request)
                result = prediction(row["rank"], row["choice"], row["ms"])
            preds[q["case_id"]] = result
        out["sizes"][str(n)] = dict(metrics=metrics(questions, preds), errors=failures(questions, preds),
                                    predictions=preds)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["seal", "regression"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_new(args.output, seal() if args.mode == "seal" else regression())
