"""Post-hoc offline replay. Never changes user-visible ranking or releases a card."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_memory_policy import requires_current_evidence

HERE = ROOT / "docs/r15/holdout"


def replay(n):
    result = json.loads((HERE / f"rank-{n}.json").read_text())
    raw = json.loads((HERE / f"raw-{n}.json").read_text())
    if raw["input_sha256"] != result["input_sha256"] or len(result["rows"]) != 52:
        raise ValueError("Mismatched retrieval files")
    cases = []
    for item, origin in zip(result["rows"],raw["results"],strict=True):
        assert item["query"] == origin["query"]
        blocked = requires_current_evidence(item["query"])
        local = item["local"][:1]
        dense = [key for key, _ in origin["cosine"][:1]]
        upstream = item["raw_plugin"][:1]
        # Do not read a target, role label or expected answer to select a recommendation.
        proposed = dict(local=local, hybrid=item["hybrid"][:1], plugin=upstream,
                        local_then_dense=local or dense,
                        local_then_agreement=local or (dense if upstream == dense else []))
        cases.append(dict(kind=item["kind"],target=item["target"],blocked=blocked,
                          selected={k: [] if blocked else value for k,value in proposed.items()}))
    metrics = {}
    for arm in cases[0]["selected"]:
        correct = [c for c in cases if c["target"] != "-" and c["selected"][arm] == [c["target"]]]
        metrics[arm] = dict(top1=len(correct), oral=sum(c["kind"] == "口语" for c in correct),
            risk=sum(c["kind"]=="高风险" and bool(c["selected"][arm]) for c in cases),
            no_answer_left_blank=sum(c["target"]=="-" and not c["selected"][arm] for c in cases))
    return dict(size=n, metrics=metrics, intercepted=sum(c["blocked"] for c in cases), cases=cases)


if __name__ == "__main__":
    print(json.dumps({"use":"post_hoc_diagnostic_only","results":[replay(n) for n in (100,1000,10000)]},
                     ensure_ascii=False,indent=2))
