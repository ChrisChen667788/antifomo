"""Standalone final-frozen assay. PYTHONPATH=scripts backend/.venv311/bin/python output/r16/run_final_retrieval.py --help"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from types import SimpleNamespace

from r16_retrieval import ARMS, run, score
from r16_experience import ROOT, SIZES, sha, write_new, checked_questions, normalize, fixture
from r16_retrieval_revision import revised, seal
from r15_blind import ROLES, rrf
from app.services.commercial_skill_search import blocked
from app.services.commercial_experience_terms import current_plan

SAVED = ROOT / "docs/r16/2.159"
RAW = SAVED / "four-arms-final.json"
REPORT = SAVED / "final-report.json"
BANK = SAVED / "unseen-final.json"
RULE = ROOT / "backend/app/services/commercial_experience_terms.py"
TERMS = "2ae8da0b1b36b7d287356fa81a79a3202c3328d76ee26d6ab6f62fa54e6be33a"
LOCAL = ROOT / "output/r16/third.json"


def policy(q):
    branch, lexical_query = current_plan(q["query"])
    return {**q, "lexical_query": lexical_query}, branch[0] if branch else None


def inputs(pin):
    if sha(BANK) != pin or sha(RULE) != TERMS:
        raise ValueError("incorrect unseen bank or released language revision")
    new = checked_questions(json.loads(BANK.read_bytes())["cases"])
    old = revised("regression")[0] + revised("second")[0]
    for attr, normalize_value in (("query", normalize), ("project_split", str)):
        if {normalize_value(q[attr]) for q in old} & {normalize_value(q[attr]) for q in new}:
            raise ValueError(f"reused {attr}")
    meta = seal()
    meta["previous"] = [meta["previous"], meta["bank_sha256"]]
    meta["bank_sha256"] = pin
    meta["revision_sha256"][str(RULE.relative_to(ROOT))] = TERMS
    meta["adapter_sha256"] = sha(Path(__file__))
    return new, meta


def audit(new, meta, local):
    if local["bank_sha256"] != meta["bank_sha256"] or local["terms_sha256"] != TERMS:
        raise ValueError("incorrect untimed reference")
    raw = json.loads(RAW.read_bytes())
    if raw["protocol"] != meta:
        raise ValueError("assay drift")
    report = score(new, raw)
    report["raw_sha256"] = sha(RAW)
    matched = 0
    for n in SIZES:
        size = str(n)
        items = fixture(n)["cards"]
        cards = {item["id"]: SimpleNamespace(**item, kind="procedure") for item in items}
        batch = raw["sizes"][size]
        receipt = batch["receipt"]
        if receipt["other_tenant"] != "denied" or receipt["leaks"]:
            raise ValueError("unsafe cohort")
        checks = receipt["checks"]
        if checks["rejected_canaries"] != 5*checks["approved_scans"] or checks["compared_card_digests"] != n*checks["approved_scans"]:
            raise ValueError("scope audit incomplete")
        if any(checks.get(f"{r}/{f}") != 1 for r in ROLES for f in ("offline","timeout","503")):
            raise ValueError("fault probes incomplete")
        cold = False
        citations = dict.fromkeys(ARMS, 0)
        for q in new:
            key = q["case_id"]
            row = batch["runs"][key]
            expected = local["sizes"][size]["predictions"][key]
            actual = row["predictions"]["local"]
            if any(actual[k] != expected[k] for k in ("action", "first")):
                raise ValueError(f"{size} {key}: changed decision after PostgreSQL")
            matched += 1
            order, hits = row["lexical_top50"], row["dense_top50"]
            if len(order)>50 or len(set(order)) != len(order) or not set(order) <= cards.keys():
                raise ValueError("untrusted lexical order")
            if hits:
                indices = [k for k, value in hits if k in cards and -1.001 <= value <= 1.001]
                if len(hits)!=50 or len(set(indices))!=50 or any(x[1] < y[1] for x,y in zip(hits,hits[1:])):
                    raise ValueError("incorrect dense snapshot")
                hybrid = rrf(order,[i for i in indices if not blocked(q["query"], cards[i])])
                if not cold and row["predictions"]["hybrid"]["extra_ms"] < receipt["model"]["cold_ms"]:
                    raise ValueError("cold load cost omitted")
                cold = True
            else:
                hybrid = order
            for arm, pred in row["predictions"].items():
                first = pred["first"]
                if first is not None:
                    if first not in cards or pred["action"] != "apply" or row["quote_ms"][arm] <= 0:
                        raise ValueError("citation missing")
                    citations[arm] += 1
                if arm in ("local", "hybrid"):
                    ranked = order if arm=="local" else hybrid
                    if first != (ranked[0] if ranked else None):
                        raise ValueError("first-choice drift")
                if arm=="supplement" and row["status"][arm] != "matched" and first != actual["first"]:
                    raise ValueError("incorrect local fallback")
                if arm=="without" and first is not None:
                    raise ValueError("non-empty control")
                total = row["policy_actor_ms"] + row["quote_ms"][arm]
                if arm != "without":
                    total += row["authorized_read_ms"] + row["lexical_ms"] + pred["extra_ms"]
                if not math.isclose(total, pred["ms"], abs_tol=.002):
                    raise ValueError("timing anomaly")
        if not cold or any(checks.get(k+"_citations",0)!=v for k,v in citations.items()):
            raise ValueError("incomplete citation receipt")
    report["audit"] = {"local_reference_sha256":sha(LOCAL), "first_and_action_identical":matched,
                       "fusion_recomputed":True, "clock_verified":True}
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pin", required=True)
    ap.add_argument("--pg-bin",type=Path)
    args=ap.parse_args()
    new, meta = inputs(args.pin)
    if args.pg_bin:
        if RAW.exists() or REPORT.exists():
            ap.error("refusing to replace prior evidence")
        output = run(args.pg_bin.resolve(), new, meta, policy, None)
        with RAW.open("x", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    checked = audit(new, meta, json.loads(LOCAL.read_bytes()))
    if REPORT.exists():
        if checked != json.loads(REPORT.read_bytes()):
            raise ValueError("re-scored audit differs")
    else:
        write_new(REPORT, checked)
    print(checked["audit"])
