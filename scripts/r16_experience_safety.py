"""After-action local regression only. Never counted toward holdout or enhancement gates."""
from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

from r16_retrieval_revision import revised, local_revised, fixture, failures, metrics, prediction, SIZES
from r16_experience import ROOT, sha, write_new
from app.services.commercial_experience_terms import current_plan


def regression(questions, n):
    cards = [SimpleNamespace(**item, kind="procedure") for item in fixture(n)["cards"]]
    preds = {}
    for q in questions:
        branch, lexical = current_plan(q["query"])
        if branch:
            p = prediction([], branch[0], 0)
        else:
            row = local_revised(cards, {"query": q["query"], "role": q["role"], "lexical_query": lexical})
            p = prediction(row["rank"], row["choice"], 0)
        preds[q["case_id"]] = {"action": p["action"], "first": p["first"]}
    result = metrics(questions, {i: dict(p, ms=0, extra_ms=0) for i, p in preds.items()})
    result.pop("p95_ms")
    result.pop("extra_p95_ms")
    return dict(metrics=result, errors=failures(questions, preds), predictions=preds)


def run():
    data = dict(regression_only=True, auto_enable=False, fresh_generalization_evidence=False,
                terms_sha256=sha(ROOT / "backend/app/services/commercial_experience_terms.py"), banks={})
    for name in ("regression", "second"):
        questions, meta, _ = revised(name)
        data["banks"][meta["bank_sha256"]] = {str(n): regression(questions, n) for n in SIZES}
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    write_new(parser.parse_args().output, run())
