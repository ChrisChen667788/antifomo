"""Report raw rankings and guarded decisions separately. Input is synthetic only."""
import hashlib
import json
from statistics import median


def score(folder, path, raw, roles):
    from r17_transfer import PIN, hybrid, local, write

    source = folder / "cycle.json"
    data = json.loads((folder / "plugin.json").read_bytes())
    if (json.loads(source.read_bytes()) != json.loads(json.dumps(raw))
            or hashlib.sha256(source.read_bytes()).hexdigest() != data["input_sha256"]):
        raise ValueError("Wrong batch or fixture")
    baseline_file = folder / "baseline.json"
    if hashlib.sha256(baseline_file.read_bytes()).hexdigest() != "e28418f79dc57a1bdc3578d9bf437d0fa187d2cfed1e7c9804a5bf3a220d6b97":
        raise ValueError("Use frozen R17 baseline.json for the pre-fix arm")
    old = json.loads(baseline_file.read_bytes())
    now = local(raw, roles)
    cycle = data["cycle"]
    if any(not pair.get("reranked") for pair in cycle["pairs"]):
        raise ValueError("Missing local model arm. Rerun the synthetic probe with --gguf")
    rows = []
    arm_names = ["original", "native", "hybrid", "skill", "tiers", "model", "feedback"]
    for i, (role, expected, baseline, current, result, trial) in enumerate(zip(
            roles, raw["cycle"]["expected"], old, now, data["results"], cycle["pairs"], strict=True)):
        if raw["queries"][i] != result["query"]:
            raise ValueError("Reordered")
        dense = [v[0] for v in result["cosine"]]
        orders = [baseline[1], current[1], hybrid(current[1], dense), result["ranked"],
                  trial["before"]["refs"], trial["reranked"]["refs"], trial["after"]["refs"]]
        top = {key: (order or [None])[0] for key, order in zip(arm_names, orders, strict=True)}
        # Post-filter replay only. Production must apply the guard BEFORE dispatch.
        rows.append(dict(n=i+1, role=role, expected=expected, top=top, guard=current[2],
                         gated={key: None if current[2] else top[key] for key in arm_names[1:]}))

    def summarize(selected, arm):
        positives = [r for r in selected if r["expected"]]
        negatives = [r for r in selected if not r["expected"]]
        better, worse = [], []
        for r in positives:
            if (r["top"]["native"] == r["expected"]) != (r["top"][arm] == r["expected"]):
                (better if r["top"][arm] == r["expected"] else worse).append(r["n"])
        return dict(methods=len(positives), correct=sum(r["top"][arm] == r["expected"] for r in positives),
                    no_answer=len(negatives), false_candidates=sum(bool(r["top"][arm]) for r in negatives),
                    improved=better, regressed=worse)

    summary = {name: {arm: summarize([r for r in rows if name in ("all", r["role"])], arm)
                      for arm in arm_names} for name in ["all", *sorted(set(roles))]}
    guarded = {arm: summarize([dict(r, top=r["gated"]) for r in rows], arm) for arm in arm_names[1:]}
    print([(a, s["correct"], s["false_candidates"]) for a, s in guarded.items()])
    write(path, dict(synthetic=True, production_authorization=False, question_sha256=PIN,
                     plugin=data["plugin"], source=data["source"], input_sha256=data["input_sha256"],
                     gguf_sha256=data["gguf_sha256"], changes=cycle["changes"],
                     model_calls=cycle["llm_calls"], valid_model_responses=cycle["llm_valid"],
                     median_ms={k: round(median(t[k]["ms"] for t in cycle["pairs"]), 2)
                                for k in ("before", "reranked", "after")},
                     summary=summary, guarded=guarded, rows=rows))
