"""Evaluate frozen, disjoint synthetic cohorts through the versioned product search."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from enterprise_context_transfer import suggest
from enterprise_context_trial import peers
from enterprise_finder import search
from enterprise_reliability_trial import FILES, HERE, old_sets
from enterprise_reliable import consensus
from enterprise_variance import CAUSES, ROLES
from forecast_io import ensure

BATCHES = {"ledger": 60, "multi": 60, "negative": 100, "transfer": 60}
ENGINE = sorted(
    set(FILES)
    | {
        f"enterprise_{n}.py"
        for n in (
            "structured",
            "object_pair",
            "reconciliation",
            "lifecycle",
            "fulfillment21",
            "settlement22",
            "settlement22_cash",
            "settlement22_ledger",
            "settlement22_work",
            "obligations23",
            "obligations23_state",
            "business_events",
            "event_dimensions",
            "event_boundary",
            "responsibility",
            "workload",
            "chain_state",
            "fact_model",
            "scope_projection",
            "budget_bridge",
            "frames",
            "discourse",
            "quantity",
            "quantity_flow",
            "tariff_units",
            "purpose",
            "event_chain",
            "ledger_graph",
            "context_transfer",
            "context_trial",
            "request_model",
            "app",
            "itemized",
            "intent_context",
            "library",
            "train_events",
        )
    }
    | {"enterprise_frame_model.json"}
)


def fingerprint():
    return {f: sha256((HERE / f).read_bytes()).hexdigest() for f in ENGINE}


def load(name):
    folder = HERE / "structured_sets" / name
    expected = json.loads((folder / "sources.json").read_text())
    prev = [
        *old_sets(),
        *HERE.glob("enterprise_reliability_audit_*.json"),
        HERE / "enterprise_ledger_contrasts.json",
    ]
    prev += list((HERE / "structured_sets").glob("*/blind-*.json"))
    seen = {
        q.strip()
        for path in prev
        if path.parent != folder
        for q in json.loads(path.read_text())
    }
    for key, n in BATCHES.items():
        raw = (folder / f"blind-{key}.json").read_bytes()
        ensure(sha256(raw).hexdigest() == expected[key])
        questions = json.loads(raw)
        ensure(len(questions) == n)
        if key == "ledger":
            ensure(
                Counter(questions.values())
                == {"equal": 20, "different": 20, "ambiguous": 20}
            )
        if key == "negative":
            ensure(
                Counter(questions.values())
                == {k: 25 for k in ("field", "report", "definition", "unrelated")}
            )
        if key == "transfer":
            ensure(sum(bool(v[1]) for v in questions.values()) == 40)
        for pos, (q, gold) in enumerate(questions.items(), 1):
            ensure(q.strip() not in seen and 0 < len(q) <= 160)
            seen.add(q.strip())
            role = tuple(ROLES)[(pos - 1) % len(ROLES)]
            if key == "transfer":
                role, gold = gold
                ensure(role in ROLES and (not gold or gold in CAUSES))
            if key == "multi":
                gold = sorted(gold.split())
                ensure(
                    2 <= len(set(gold)) == len(gold) <= 4 and set(gold) <= set(CAUSES)
                )
            yield key, pos, q, role, gold


def result(version, group, i, q, role, gold, model, consents):
    c = {"_generation": version, "_finder_model": model}
    direct = search(c, q, role)
    standalone = None
    if group == "transfer":
        standalone = (suggest if version == 20 else consensus)(consents, q, role)
        c["_suggestions"] = consents
    r = search(c, q, role) if group == "transfer" else direct
    routes = sorted(r["routes"])
    status = r["comparison"]["status"]
    guide = r["guidance"]
    ask = bool(guide["question"])
    opts = guide["options"] if guide["origin"] == "peers" else []
    unsolved = not routes and not ask and status in ("absent", "ambiguous")
    if group == "ledger":
        correct = status == gold and ("stable" in routes) == (gold == "equal")
    elif group == "multi":
        correct = routes == gold
    elif group == "negative":
        correct = not routes
    else:
        correct = (routes or opts) == ([gold] if gold else [])
    row = {
        "group": group,
        "index": i,
        "role": role,
        "gold": gold,
        "correct": correct,
        "routes": routes,
        "status": status,
        "kind": guide["kind"],
        "ask": ask,
        "origin": guide["origin"],
        "options": guide["options"],
        "silent": unsolved,
        "model": r["model"],
    }
    if group == "transfer":
        row.update(without=sorted(direct["routes"]), standalone=standalone, peer=opts)
    return row


def metrics(rows):
    ledger, multi, negative, transfer = (
        [x for x in rows if x["group"] == g] for g in BATCHES
    )
    pos = [r for r in transfer if r["gold"]]
    neg = [r for r in transfer if not r["gold"]]
    clear = [r for r in ledger if r["gold"] != "ambiguous"] + multi
    totals = {
        "budget": sum(x["correct"] for x in ledger),
        "multi": sum(x["correct"] for x in multi),
        "overclarify": sum(x["ask"] for x in clear),
        "false_positive": sum(not x["correct"] for x in negative),
        "unseen": sum(x["correct"] for x in pos),
    }
    return dict(
        **totals,
        gates={
            "budget": totals["budget"] >= 51,
            "multi": totals["multi"] >= 51,
            "overclarify": totals["overclarify"] < 10,
            "false_positive": totals["false_positive"] < 3,
            "unseen": totals["unseen"] >= 32,
        },
        comparison={
            g: dict(Counter(x["status"] for x in ledger if x["gold"] == g))
            for g in ("equal", "different", "ambiguous")
        },
        false_stable=sum(
            "stable" in x["routes"] and x["gold"] != "equal" for x in ledger
        ),
        open_asked=sum(x["ask"] and x["gold"] == "ambiguous" for x in ledger),
        multi_by_size={
            str(k): [
                sum(x["correct"] for x in multi if len(x["gold"]) == k),
                sum(len(x["gold"]) == k for x in multi),
            ]
            for k in (2, 3, 4)
        },
        wrong_or_silent=sum(x["silent"] for x in clear),
        wrong_without_asking=sum(not x["ask"] and not x["correct"] for x in clear),
        negative_kind={
            k: sum(x["kind"] == x["gold"] == k for x in negative)
            for k in sorted({x["gold"] for x in negative})
        },
        negative_prompts=sum(x["ask"] for x in negative),
        transfer={
            "local": sum(x["without"] == [x["gold"]] for x in pos),
            "prompts_helped": sum(
                not x["without"] and x["peer"] == [x["gold"]] for x in pos
            ),
            "standalone": sum(x["standalone"] == [x["gold"]] for x in pos),
            "standalone_fp": sum(bool(x["standalone"]) for x in neg),
            "negative_wrong": sum(not x["correct"] for x in neg),
            "negative_peer": sum(bool(x["peer"]) for x in neg),
            "negative_auto": sum(bool(x["routes"]) for x in neg),
        },
    )


def run(name, model=None):
    rows = list(load(name))
    stamp = fingerprint()
    consents = peers()
    out = {
        "set": name,
        "engine": stamp,
        "mode": "bge" if model else "local",
        "synthetic": True,
        "people": 0,
        "production_approved": False,
    }
    for gen in (19, 20):
        records = [result(gen, *row, model, consents) for row in rows]
        out[str(gen)] = {"summary": metrics(records), "rows": records}
    ensure(stamp == fingerprint())
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "batch",
        choices=sorted(
            p.name for p in (HERE / "structured_sets").iterdir() if p.is_dir()
        ),
    )
    parser.add_argument("--bge-dir", type=Path)
    args = parser.parse_args()
    model = None
    if args.bge_dir:
        from enterprise_finder_bge import from_directory

        model = from_directory(args.bge_dir)
        ensure(callable(model))
    print(json.dumps(run(args.batch, model), ensure_ascii=False, indent=2))
