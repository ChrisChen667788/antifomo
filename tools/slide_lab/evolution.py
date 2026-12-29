"""Reproducible, synthetic-only longitudinal design memory experiment.

    python -m tools.slide_lab.evolution --output <private-new-directory>
    python -m tools.slide_lab.evolution --output <private-new-directory> \
        --memos --bge <offline-bge-large-zh-directory> --ollama-models <local-model-store>

The second form also requires AF_TRIAL_MEMOS_SRC and optional AF_SLIDE_MEMOS_DEPS.
Rerun it with --structured and another output path for paired JSON schema controls.
Only scores, synthetic tags and operation classes are retained. The child runs
the single-turn MemOS method, not the document parser or a hosted memory service.
MemOS and local generation are opt-ins. No personal-decision import path exists here.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from .evolution_cases import (
    PHASES,
    SCOPE,
    TOPICS,
    active,
    ids_for_day,
    projection,
    stream,
    visible,
)
from .evolution_runtime import isolated_worker
from .recall import fuse, lexical, ranks


def _vectors(docs, queries, model_dir):
    """Same BGE recipe as recall.dense, exposing the vectors to both rankers."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    model_dir = Path(model_dir).resolve(strict=True)
    if not model_dir.is_dir():
        raise ValueError("offline BGE directory required")
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    tokenizer = AutoTokenizer.from_pretrained(
        model_dir, local_files_only=True, trust_remote_code=False
    )
    model = AutoModel.from_pretrained(
        model_dir, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()
    texts = [*docs, *["为这个句子生成表示以用于检索相关文章：" + q for q in queries]]
    rows = []
    with torch.inference_mode():
        for i in range(0, len(texts), 12):
            inputs = tokenizer(
                texts[i : i + 12],
                padding=True,
                truncation=True,
                max_length=128,
                return_tensors="pt",
            )
            features = model(**inputs).last_hidden_state[:, 0]
            rows.append(torch.nn.functional.normalize(features, dim=1))
        vectors = torch.cat(rows)
        matrix = (vectors[len(docs) :] @ vectors[: len(docs)].T).tolist()
    return matrix, dict(zip([*docs, *queries], vectors.tolist(), strict=True))


def _metrics(results):
    hits = [r["position"] for r in results]
    return {
        "n": len(hits),
        "first": hits.count(1),
        "top3": sum(0 < n <= 3 for n in hits),
        "absent_at_8": hits.count(0),
        "mrr_at_8": round(sum(1 / n for n in hits if n) / len(hits), 4),
    }


def _paired(left, right):
    a = {(r["day"], r["cue"], r["prompt"]): r["position"] == 1 for r in left}
    b = {(r["day"], r["cue"], r["prompt"]): r["position"] == 1 for r in right}
    if a.keys() != b.keys() or len(a) != len(left) or len(b) != len(right):
        raise RuntimeError("misaligned observations")
    return {
        "gained": sum(b[k] and not a[k] for k in a),
        "lost": sum(a[k] and not b[k] for k in a),
    }


def evaluate(work, *, memos=False, bge=None, models=None, structured=False):
    if structured and not models:
        raise ValueError("schema requires inference")
    if models and not memos:
        raise ValueError("automatic extraction requires the opt-in memory trial")
    start = perf_counter()
    vectors = None
    time_ms = {}
    events = list(stream())
    task = dict(SCOPE, project="unseen-project", transfer=True)
    by_day = {}
    for day in PHASES:
        result = visible(active(events, day), task)
        by_day[day] = {r["id"]: r for r in result}
        expected = ids_for_day(day)
        if (
            len(expected) != len(result)
            or {r["cue"]: r["id"] for r in result} != expected
        ):
            raise RuntimeError(
                "local projection contains wrong, stale or missing records"
            )
    # Embed each distinct synthetic sentence once. Rank only within the authorised
    # as-of snapshot. No IDF, labels, feedback or ranking statistics cross time.
    docs = list(
        dict.fromkeys(projection(r) for rows in by_day.values() for r in rows.values())
    )
    queries = [q for t in TOPICS for q in t.prompts]
    if bge:
        tick = perf_counter()
        matrix, vectors = _vectors(docs, queries, bge)
        time_ms["bge_offline_batch_with_load"] = round(
            1000 * (perf_counter() - tick), 2
        )
    payload = (
        isolated_worker(work, models=models, vectors=vectors, structured=structured)
        if memos
        else None
    )
    observations = defaultdict(list)
    snapshots = []
    for day, rows in by_day.items():
        expected = ids_for_day(day)
        keys = list(expected.values())
        texts = [projection(rows[k]) for k in keys]
        questions = [(t.cue, q) for t in TOPICS if t.cue in expected for q in t.prompts]
        prompts = [q for _, q in questions]
        tick = perf_counter()
        rankings = {"local": ranks(lexical(texts, prompts))}
        time_ms[f"local_d{day}"] = round(1000 * (perf_counter() - tick), 2)
        if bge:
            rankings["bge"] = ranks(
                [
                    [matrix[queries.index(q)][docs.index(t)] for t in texts]
                    for q in prompts
                ]
            )
            rankings["hybrid"] = fuse(rankings["local"], rankings["bge"])
        if payload:
            snap = payload["snapshots"][str(day)]
            if snap["ids"] != keys or not payload["purged"]:
                raise RuntimeError("different MemOS and local document pools")
            time_ms[f"bm25_d{day}"] = snap["search_ms"]
            rankings["memos_bm25"] = [
                [keys.index(k) for k in hit] for hit in snap["bm25"]
            ]
            if bge:
                for key in ("cosine", "bm25_cosine"):
                    rankings["memos_" + key] = [
                        [keys.index(k) for k in hit] for hit in snap[key]
                    ]
            base = [rankings["local"]] + ([rankings["bge"]] if bge else [])
            rankings["combined"] = fuse(*base, rankings["memos_bm25"])
        for engine, ranked in rankings.items():
            for (cue, q), hits in zip(questions, ranked, strict=True):
                if (
                    len(hits) > 8
                    or len(set(hits)) != len(hits)
                    or any(h < 0 or h >= len(keys) for h in hits)
                ):
                    raise RuntimeError("invalid rank")
                target = keys.index(expected[cue])
                observations[engine].append(
                    {
                        "day": day,
                        "cue": cue,
                        "prompt": q,
                        "position": hits.index(target) + 1 if target in hits else 0,
                        "selected": rows[keys[hits[0]]]["selected"] if hits else None,
                        "expected": rows[expected[cue]]["selected"],
                    }
                )
        snapshots.append(
            {
                "day": day,
                "active": len(keys),
                "questions": len(prompts),
                "withheld_absent": len(TOPICS) - len(keys),
                "top1": {
                    k: sum(r["position"] == 1 for r in o if r["day"] == day)
                    for k, o in observations.items()
                },
            }
        )
    baseline = "hybrid" if bge else "local"
    summary = {
        "schema": "af-slide-evolution-1",
        "synthetic_only": True,
        "days_simulated": list(PHASES),
        "distinct_prompts": len(queries),
        "facts": {
            "events": len(events),
            "foreign": len(events) - len(visible(events, task)),
            "identity_fence": "Anti-FOMO before projection",
            "supersession": "application event IDs mapped to stable storage UUIDs",
        },
        "summary": {k: _metrics(v) for k, v in observations.items()},
        "snapshots": snapshots,
        "times_ms": time_ms,
        "notes": [
            "Same 24 prompts replayed on changing fixtures. Withdrawn topics are checked for absence, excluded from ranking.",
            "BGE is external. MemOS CosineLocalReranker uses the same vectors on full snapshots or BM25 shortlists.",
            "Combined uses RRF with local, BM25 and (if supplied) BGE. Semantic ranks count once.",
            "Judgement probes never write. Event replay and access isolation are enforced by the application.",
            "Offline fixtures measure neither user taste nor production improvement.",
        ],
    }
    if payload:
        summary["memos"] = {k: v for k, v in payload.items() if k != "snapshots"}
        summary["combined_vs_" + baseline] = _paired(
            observations[baseline], observations["combined"]
        )
    summary["wall_s"] = round(perf_counter() - start, 2)
    return summary, observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--structured",
        action="store_true",
        help="Constrain local LLM JSON field types for a second trial",
    )
    parser.add_argument("--memos", action="store_true")
    parser.add_argument("--bge", type=Path)
    parser.add_argument("--ollama-models", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    summary, details = evaluate(
        args.output,
        memos=args.memos,
        bge=args.bge,
        models=args.ollama_models,
        structured=args.structured,
    )
    for name, data in (("observations", details), ("report", summary)):
        (args.output / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(summary["summary"]))


if __name__ == "__main__":
    main()
