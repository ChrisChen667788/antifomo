"""Verify 2.23 citation retrieval against real authorized texts and two unseen synthetic contracts.

No credential, private path or full official document is written to the receipt.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from r5_official_quality_replay import LABELS, documents, score, sha, source_location


def spans(body):
    rows, offset = [], 0
    for i, line in enumerate(body.splitlines(keepends=True)):
        value = line.strip()
        start = offset + len(line) - len(line.lstrip())
        if value:
            rows.append(
                {
                    "id": str(i),
                    "revision_id": "frozen",
                    "text": value,
                    "char_start": start,
                    "char_end": start + len(value),
                    "page_no": None,
                }
            )
        offset += len(line)
    return {"spans": rows, "revision_id": "frozen", "raw_text": body}


def compare(manifest, method="ranked"):
    from app.services import commercial_quality as quality

    extra = json.loads((LABELS / "field-check-extended.json").read_text())
    independent = json.loads((LABELS / "field-check-independent.json").read_text())
    rows = []
    for spec, known, body, pages in documents(manifest, "all"):
        original = {j["id"]: j for j in spec["tasks"]}
        cases = [("original35", j) for j in spec["tasks"]]
        for i, item in enumerate(extra):
            if item[0] != spec["slug"]:
                continue
            job = dict(original[item[1]]) if item[1] else {}
            job.update(id="additional-" + str(i + 1), question=item[2])
            if len(item) > 4 and item[4]:
                job["required"] = item[4]
            if len(item) > 5:
                job["absent"] = item[5]
            cases.append(("additional20", job))
        evidence = spans(body)
        refs = quality.candidates(evidence)
        for group, job in cases:
            expected = [known["expected"][job["field"]]] if "field" in job else job.get("required", [])
            gold = [source_location(body, e, pages, job) for e in expected]
            answer, _ = quality.evaluate(job["question"], method, refs, 2)
            measured = score(answer, job, expected, body, evidence, pages, gold)
            rows.append(
                {
                    "group": group,
                    "case": job["id"],
                    "answerable": not bool(job.get("absent")),
                    "outcome": measured["outcome"],
                    "references": measured["references"],
                }
            )
    rows.extend(synthetic_rows(quality, independent, "unseen8", method))
    summary = {}
    for group in ("original35", "additional20", "unseen8"):
        chosen = [r for r in rows if r["group"] == group]
        summary[group] = {}
        for part, sel in (("answerable", True), ("unsupported", False)):
            outcomes = Counter(r["outcome"] for r in chosen if r["answerable"] is sel)
            summary[group][part] = {"n": sum(outcomes.values()), "outcomes": dict(outcomes)}
    return {
        "status": "measured",
        "method": "Unchanged lexical-v3, two citations; 2.23 adds explicit human field review. Neither the labels nor reviewer registrations were given to the retriever." if method == "ranked" else method,
        "scope": {
            "official_assets": 4,
            "official_bodies": 5,
            "independent_synthetic_contracts": 2,
            "human_raters": 0,
            "model_calls": 0,
        },
        "independent_fixture_sha256": sha((LABELS / "field-check-independent.json").read_bytes()),
        "summary": summary,
        "rows": rows,
    }


def synthetic_rows(quality, independent, group, method):
    rows = []
    for doc in independent:
        body = doc["body"]
        evidence = spans(body)
        refs = quality.candidates(evidence)
        for i, job in enumerate(doc["cases"], 1):
            answer, _ = quality.evaluate(job["question"], method, refs, 2)
            selected = answer["references"]
            if job["value"] is None:
                outcome = "unsupported_answer" if selected else "correct_abstention"
            else:
                assert any(
                    job["value"] in s["text"] and job["anchor"] in s["text"] for s in evidence["spans"]
                )
                hit = any(job["anchor"] in r["text"] and job["value"] in r["text"] for r in selected)
                outcome = "grounded_answer" if hit else "incomplete_citation" if selected else "missed_answer"
            assert all(body[r["start"] : r["end"]] == r["text"] for r in selected)
            rows.append(
                {
                    "group": group,
                    "case": doc["doc"] + "-" + str(i),
                    "answerable": job["value"] is not None,
                    "outcome": outcome,
                    "references": [
                        {"start": r["start"], "end": r["end"], "text_sha256": sha(r["text"].encode())}
                        for r in selected
                    ],
                }
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    report = compare(args.manifest)
    args.receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["summary"], ensure_ascii=False))
