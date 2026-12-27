"""Post-freeze, local-only regression. No tuning, wall time, PG or model claims."""
import json
from pathlib import Path
from types import SimpleNamespace

from r16_experience import (ROOT, RESULT, SIZES, checked_questions, failures, fixture, metrics, prediction,
                            sha, write_new)
from r16_retrieval_revision import local_revised, revised
from app.services.commercial_experience_terms import current_plan
from app.services.commercial_authority_guard import hold_for_review


def assess(questions, size):
    records = [SimpleNamespace(**r, kind="procedure") for r in fixture(size)["cards"]]
    held, predictions = [], {}
    for q in questions:
        route, lexical = current_plan(q["query"])
        if not route and (message := hold_for_review(q["query"])):
            held.append(q["case_id"])
            route = ("clarify", "evidence", message)
        if route:
            output = prediction([], route[0], 0)
        else:
            raw = local_revised(records, dict(query=q["query"], role=q["role"], lexical_query=lexical))
            output = prediction(raw["rank"], raw["choice"], 0)
        predictions[q["case_id"]] = output
    summary = metrics(questions, predictions)
    summary.pop("p95_ms")
    summary.pop("extra_p95_ms")
    for p in predictions.values():
        p.pop("ms")
        p.pop("extra_ms")
    return {"metrics": summary, "prevented_retrieval": held, "errors": failures(questions, predictions),
            "predictions": predictions}


if __name__ == "__main__":
    import sys
    src = ROOT / "backend/app/services"
    terms = sha(src / "commercial_experience_terms.py")
    guard = sha(src / "commercial_authority_guard.py")
    bank = RESULT / "unseen-final.json"
    if (terms != "2ae8da0b1b36b7d287356fa81a79a3202c3328d76ee26d6ab6f62fa54e6be33a"
            or guard != "2eaff72031f6fb7c6cca67953a44dcb8da10f582ab97230706897daf69549da0"
            or sha(bank) != "7954c70cd92a3c5ed7d3a41addfa53bada20f9d15e08e28d59ccc99fa03eac11"):
        raise ValueError("reviewed terms, guard or bank changed")
    result = dict(regression_only=True, terms_sha256=terms, authority_sha256=guard, banks={})
    banks = {"A": revised("regression")[0], "B": revised("second")[0],
             "C": checked_questions(json.loads(bank.read_bytes())["cases"])}
    for label, questions in banks.items():
        result["banks"][label] = {str(n): assess(questions, n) for n in SIZES}
        print(label, "regression complete", flush=True)
    write_new(Path(sys.argv[1]), result)
