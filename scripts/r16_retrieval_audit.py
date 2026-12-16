"""Independently validate paired inputs, top-50 fusion, timing sums and six-gate summaries."""
from __future__ import annotations

import hashlib
import json
import math
from types import SimpleNamespace

from r16_experience import RESULT, SIZES, cases, fixture, sha
from r16_retrieval import ARMS, score
from r16_retrieval_revision import revised
from r15_blind import ROLES, rrf
from app.services.commercial_skill_search import blocked


def load(path):
    return json.loads((RESULT / path).read_bytes())


def check(name):
    if name == "first":
        meta = load("protocol.json")
        qs = cases(meta)
    elif name == "second":
        qs, meta, _ = revised(name)
    else:
        raise ValueError(name)
    raw_name = "four-arms-" + name + ".json"
    raw, report = load(raw_name), load(name + "-report.json")
    if raw["protocol"] != meta:
        raise ValueError("invalid protocol")
    recomputed = score(qs, raw)
    recomputed["raw_sha256"] = sha(RESULT / raw_name)
    if report != recomputed:
        raise ValueError("invalid report or stale raw receipt")
    for n in SIZES:
        items = fixture(n)["cards"]
        cards = {c["id"]: SimpleNamespace(**c, kind="procedure") for c in items}
        batch = raw["sizes"][str(n)]
        rec = batch["receipt"]
        if rec["card_sha256"] != hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest():
            raise ValueError("card ordering changed")
        if rec["leaks"] or rec["other_tenant"] != "denied":
            raise ValueError("scope mismatch")
        checks = rec["checks"]
        scans = checks["approved_scans"]
        if checks["compared_card_digests"] != scans * n or checks["rejected_canaries"] != scans * 5:
            raise ValueError("incorrect scan size")
        if any(checks.get(f"{role}/{fault}") != 1 for role in ROLES for fault in ("offline","timeout","503")):
            raise ValueError("missing fallback probe")
        seen_cold = False
        citations = {a: 0 for a in ARMS}
        for q in qs:
            row = batch["runs"][q["case_id"]]
            order = row["lexical_top50"]
            hits = row["dense_top50"]
            if len(order) > 50 or len(set(order)) != len(order) or not set(order) <= cards.keys():
                raise ValueError("invalid lexical results")
            if hits:
                indices = [k for k, s in hits if k in cards and -1.001 <= s <= 1.001]
                if len(hits) != 50 or len(set(indices)) != 50:
                    raise ValueError("invalid dense results")
                if any(a[1] < b[1] for a,b in zip(hits,hits[1:])):
                    raise ValueError("unordered dense results")
                hybrid = rrf(order, [i for i in indices if not blocked(q["query"], cards[i])])
                if not seen_cold:
                    if row["predictions"]["hybrid"]["extra_ms"] < rec["model"]["cold_ms"]:
                        raise ValueError("cold cost excluded")
                    seen_cold = True
            else:
                hybrid = order
            for arm, prediction in row["predictions"].items():
                first = prediction["first"]
                choice = prediction["action"]
                if first is not None:
                    if first not in cards or choice != "apply" or not row["quote_ms"][arm]:
                        raise ValueError("missing citation")
                    citations[arm] += 1
                if arm in ("local","hybrid"):
                    ranked = order if arm == "local" else hybrid
                    if first != (ranked[0] if ranked else None):
                        raise ValueError("top-1 drift")
                if arm == "supplement" and row["status"][arm] != "matched":
                    if first != (order[0] if order else None):
                        raise ValueError("unavailable arm did not retain local result")
                if arm == "without" and first is not None:
                    raise ValueError("experience in control")
                total = row["policy_actor_ms"] + row["quote_ms"][arm]
                if arm != "without":
                    total += row["authorized_read_ms"] + row["lexical_ms"] + prediction["extra_ms"]
                if not math.isclose(total, prediction["ms"], abs_tol=0.002):
                    raise ValueError("timing mismatch")
        if not seen_cold or any(checks.get(a+"_citations",0) != citations[a] for a in ARMS):
            raise ValueError("incomplete receipt")
    return report


if __name__ == "__main__":
    for name in ("first", "second"):
        report = check(name)
        print(name, len(report["sizes"]), report["raw_sha256"])
