"""Offline blind regression via the migrated app and signed-in API. No external providers."""
import hashlib
import json
import os
from pathlib import Path

from test_commercial_r15_search import DATA, setup
from test_r5_commercial_journey import team  # noqa: F401


def test_independent_questions(team):
    path = Path(os.environ["R16_QUESTIONS"])
    rows = json.loads(path.read_bytes())
    assert len({q["query"] for q in rows}) == len(rows) == len({q["id"] for q in rows})
    add, lookup, notice, _, _ = setup(team)
    labels = {add(*card): card[0] for card in json.loads(DATA.read_bytes())["cards"]}
    answers = []
    for q in rows:
        assert q["kind"] in ("method", "risk", "unanswerable")
        assert (q["target"] in labels.values()) == (q["kind"] == "method")
        answer = lookup(q["query"])
        choices = [labels[t["id"]] for t in answer["items"]]
        if choices:
            assert answer["source_ref"]["resource_id"] == notice["revision_id"]
        answers.append(dict(id=q["id"], choice=answer["choice"], returned=choices))
    checks = list(zip(rows, answers, strict=True))
    stats = {}
    for key in ("all", "oral", "benign_hard", "销售", "售前", "交付", "服务", "risk", "unanswerable"):
        subset = [(q, a) for q, a in checks if (
            q["kind"] == key if key in ("risk", "unanswerable") else
            q["kind"] == "method" and (key == "all" or q.get(key) or q["role"] == key)
        )]
        stats[key] = dict(n=len(subset),
                          correct=sum((a["returned"] or [None])[0] == q["target"] for q, a in subset),
                          withheld=sum(not a["returned"] for _, a in subset))
    result = dict(questions=hashlib.sha256(path.read_bytes()).hexdigest(), stats=stats, answers=answers)
    with Path(os.environ["R16_RESULTS"]).open("x") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
