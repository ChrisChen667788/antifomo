"""Fresh synthetic cases for a fixed eight-card grant. No provider state or tenant writes."""
import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from r16_local_regression import evaluate

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "docs/r17/memory/questions.tsv"
PIN = "cf453e9d97ef8d175676f60a40ac73348c4aff135cbf9fcbd7df452bb523f3dc"
ROLES = dict(S="销售", P="售前", D="交付", C="服务")


def cohort():
    if hashlib.sha256(BANK.read_bytes()).hexdigest() != PIN:
        raise ValueError("Changed questions")
    raw = json.loads((ROOT / "docs/r15/memos/cycle.json").read_bytes())
    labels, queries = zip(*(r.split("\t") for r in BANK.read_text().splitlines()), strict=True)
    if len(set(queries)) != 72 or set(raw["queries"]).intersection(queries):
        raise ValueError("Duplicated question")
    raw["queries"] = queries
    raw["cycle"].update(paired=True, expected=[None if "-" in x else x for x in labels])
    return raw, [ROLES[x[0]] for x in labels]


def local(raw, roles):
    cards = [SimpleNamespace(**card, kind="procedure") for card in raw["cards"]]
    return [evaluate(cards, dict(query=q, role=role)) for q, role in zip(raw["queries"], roles, strict=True)]


def hybrid(first, dense):
    scores = {}
    for seq in (first, dense):
        for index, label in enumerate(seq, 1):
            scores[label] = scores.get(label, 0) + 1 / (60 + index)
    return sorted(scores, key=lambda key: (-scores[key], key))


def write(path, data):
    with path.open("x") as fp:
        fp.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    raw, roles = cohort()
    if args.report:
        from r17_transfer_report import score
        score(args.out, args.report, raw, roles)
    else:
        write(args.out / "cycle.json", raw)
        with (args.out / "baseline.json").open("xb") as fp:
            fp.write(BANK.with_name("baseline.json").read_bytes())
