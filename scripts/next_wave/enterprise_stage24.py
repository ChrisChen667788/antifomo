"""Offline stage ranking on frozen synthetic cohorts. No scores enter authorizations."""

import argparse
import json
import math
import re
import time
import unicodedata
from collections import Counter
from hashlib import sha256
from pathlib import Path

from enterprise_stage_model import (
    STAGES,
    bge_features,
    focus_question,
    lexical_scores,
    predict,
)

DOC = Path(__file__).resolve().parents[2] / "docs/event-wave"
GROUPS = ("amounts", "verify", "fresh", "last", "exam")
PIN = "b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8"
# Published before reading future labels. Optimize a seven-way ranking, not a decision.
MARGIN = 0.08


def mask(text):
    """Remove magnitudes and alphanumeric account IDs but preserve business units."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[A-Za-z]+[-#]?\d+", "项目", text)
    return re.sub(r"\d+(?:[.,]\d+)*", "数", re.sub(r"\s+", "", text))


def tail(text):
    """Preserve a requested checkpoint even when a lexical example dominates the body."""
    parts = [p for p in re.split("[。?!？！;；]", text) if p.strip()]
    if not parts:
        raise ValueError("missing question")
    explicit = re.split(r"(?:仅按|只核对|只看|只问|专看|只对比|就看)", parts[-1])
    if len(explicit) > 1 and explicit[-1].strip():
        return mask(explicit[-1])
    return mask(focus_question(text))


def split(train, test):
    """Detect duplicate scenarios, including numeric reskins and reused identifiers."""
    if not train or not test:
        raise ValueError("empty evaluation")
    seen = set()
    ids = set()
    for row in [*train, *test]:
        text = row["text"]
        if not isinstance(text, str) or not 1 <= len(text) <= 160:
            raise ValueError("text")
        key = re.sub(r"[^\w]+", "", mask(text))
        if not key or key in seen or row["id"] in ids:
            raise ValueError("duplicate")
        seen.add(key)
        ids.add(row["id"])
    if {r["stage"] for r in train} != set(STAGES):
        raise ValueError("missing stage")


def rank(values, threshold=MARGIN):
    if len(values) != len(STAGES) or not all(math.isfinite(v) for v in values):
        raise ValueError("invalid model output")
    first, second = sorted(range(len(STAGES)), key=values.__getitem__, reverse=True)[:2]
    margin = values[first] - values[second]
    return {
        "top": STAGES[first] if margin > 1e-9 else None,
        "alternative": STAGES[second],
        "margin": round(float(margin), 6),
        "admit": margin >= threshold and margin > 1e-9,
    }


def learn(x, y, q):
    """Class-balanced kernel ridge fit using the training rows only."""
    import numpy as np

    a, b = np.asarray(x, dtype=float), np.asarray(q, dtype=float)
    if a.ndim != 2 or b.ndim != 2 or a.shape[1] != b.shape[1] or len(y) != len(a):
        raise ValueError("feature dimensions")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("nonfinite embedding")
    counts = Counter(y)
    if set(counts) != set(STAGES):
        raise ValueError("insufficient coverage")
    classes = np.array([STAGES.index(k) for k in y])
    penalties = np.array([counts[k] * len(STAGES) / len(y) for k in y])
    gram = a @ a.T + 0.12 * np.diag(penalties)
    coef = np.linalg.solve(gram, np.eye(len(STAGES))[classes])
    return (b @ a.T @ coef).tolist()


def summaries(rows):
    summary = {}
    for name in ("char", "bge", "joint"):
        guessed = Counter()
        hits = Counter()
        for row in rows:
            guessed[row["stage"]] += 1
            hits[row["stage"]] += row[name] == row["stage"]
        summary[name] = {
            "hits": sum(hits.values()),
            "n": len(rows),
            "macro_recall": sum(hits[k] / v for k, v in guessed.items()) / len(guessed),
            "by_stage": {k: [hits[k], v] for k, v in guessed.items()},
        }
    eligible = [r for r in rows if r["admit"]]
    summary["selective"] = {
        "hits": sum(r["joint"] == r["stage"] for r in eligible),
        "answered": len(eligible),
        "abstained": len(rows) - len(eligible),
        "threshold": MARGIN,
    }
    summary["regressions"] = [
        r["id"] for r in rows if r["joint"] != r["stage"] == r["bge"]
    ]
    summary["gains"] = [r["id"] for r in rows if r["joint"] == r["stage"] != r["bge"]]
    return summary


def evaluate(groups, names):
    import numpy as np
    from threadpoolctl import threadpool_limits

    for key in names:
        split([r for k in GROUPS if k != key for r in groups[k]], groups[key])
    allrows = [r for rows in groups.values() for r in rows]
    pos = {r["id"]: i for i, r in enumerate(allrows)}
    texts = [r["text"] for r in allrows]
    count = len(texts)
    questions = [focus_question(t) for t in texts]
    vectors, refs, info = bge_features(
        questions + list(map(mask, texts)) + list(map(tail, texts))
    )
    if info["revision"] != PIN:
        raise ValueError("model revision changed")
    ref_predictions = [
        predict(s)["prediction"] for s in (vectors[:count] @ refs.T).tolist()
    ]
    lex = [predict(s)["prediction"] for s in lexical_scores(questions)]
    features = np.concatenate(
        [vectors[count : 2 * count].numpy() * 0.8, vectors[2 * count :].numpy() * 0.6],
        axis=1,
    )
    reports = {}
    for key in names:
        train = [r for k in GROUPS if k != key for r in groups[k]]
        test = groups[key]
        pick = lambda rows: [pos[r["id"]] for r in rows]
        indices = pick(test)
        start = time.perf_counter()
        with threadpool_limits(limits=1):
            outputs = learn(
                features[pick(train)], [r["stage"] for r in train], features[indices]
            )
        ranked = list(map(rank, outputs))
        elapsed = time.perf_counter() - start
        rows = []
        for i, r, j in zip(indices, test, ranked, strict=True):
            if r["stage"] not in STAGES:
                raise ValueError("unknown stage")
            rows.append(
                {
                    "id": r["id"],
                    "stage": r["stage"],
                    "char": lex[i],
                    "bge": ref_predictions[i],
                    "joint": j["top"],
                    "second": j["alternative"],
                    "admit": j["admit"],
                    "margin": j["margin"],
                }
            )
        reports[key] = {
            "train": len(train),
            "train_and_rank_s": elapsed,
            "summary": summaries(rows),
            "rows": rows,
        }
    return {
        "model": info,
        "synthetic": True,
        "production": False,
        "folds": reports,
        "summary": summaries([r for v in reports.values() for r in v["rows"]]),
    }


def reference():
    seals = {
        n: h
        for h, n in (s.split() for s in (DOC / "seal.sha256").read_text().splitlines())
    }
    out = {}
    for key in GROUPS:
        name = key + ".json"
        blob = (DOC / "questions" / name).read_bytes()
        if sha256(blob).hexdigest() != seals[name]:
            raise ValueError("reference drift")
        out[key] = json.loads(blob)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--external", type=Path, help="Frozen synthetic event cohort")
    args = p.parse_args()
    groups = reference()
    folds = GROUPS
    if args.external:
        groups["unseen"] = [
            r for r in json.loads(args.external.read_text()) if r["kind"] == "num"
        ]
        folds = ("unseen",)
    result = evaluate(groups, folds)
    with args.out.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print({k: v["hits"] for k, v in result["summary"].items() if isinstance(v, dict)})
