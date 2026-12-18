"""Recount anonymized observations offline. No source text, network or application dependencies."""
from collections import Counter
import json
from pathlib import Path
import sys


def evaluate(rows, attr):
    approved = [row for row in rows if row["verdict"] in {"valid", "invalid"}]
    tp = sum(r["verdict"] == "valid" and r[attr] for r in approved)
    fp = sum(r["verdict"] == "invalid" and r[attr] for r in approved)
    fn = sum(r["verdict"] == "valid" and not r[attr] for r in approved)
    tn = len(approved) - tp - fp - fn
    selected = sum(r[attr] for r in rows)

    def rate(a, b):
        return round(a * 100 / b, 2) if b else None

    return dict(read=selected, tp=tp, fp=fp, fn=fn, tn=tn, precision=rate(tp, tp + fp),
                false_positive_rate=rate(fp, fp + tn), miss_rate=rate(fn, fn + tp),
                modeled_people_minutes=selected * 4)


def recount(data):
    rows = data["rows"]
    assert len(rows) == len({r["sha256"] for r in rows}) == len({r["url"] for r in rows})
    assert all(not r["rescue"] or not r["vocabulary"] for r in rows)
    assert all(r["first_and_rescue"] == (r["first"] or r["rescue"]) for r in rows)
    results = {}
    for group in ("known", "new", "held_out"):
        sub = [r for r in rows if r["group"] == group]
        fields = ["vocabulary", "first", "first_and_rescue"]
        if group == "known":
            fields.insert(0, "recorded")
        results[group] = dict(counts=dict(Counter(r["verdict"] for r in sub)),
                              **{k: evaluate(sub, k) for k in fields})
    return results


if __name__ == "__main__":
    file = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("public.json")
    print(json.dumps(recount(json.loads(file.read_bytes())), ensure_ascii=False, indent=2))
