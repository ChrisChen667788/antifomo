#!/usr/bin/env python3
"""Offline diagnostic for explicit Chinese stage questions. No business action or amount inference.

Usage from the repository root:
  backend/.venv311/bin/python -B scripts/next_wave/enterprise_stage_model.py \
      --input examples.json --output scores.json
Requires a local HF snapshot of BAAI/bge-large-zh, torch and transformers.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from collections import Counter
from pathlib import Path

MODEL = "BAAI/bge-large-zh"
# Independent, balanced retrieval index. Both methods see exactly the same questions.
REFERENCES = {
    "receipt": (
        "实际回款有多少",
        "财务确认到账金额",
        "银行入账了多少钱",
        "客户付款已收多少",
        "实收款项是多少",
    ),
    "stock": (
        "仓库库存有多少",
        "盘点实存数量",
        "库房里还剩多少件",
        "在库现货有几台",
        "盘库实物结余是多少",
    ),
    "shipped": (
        "发货有多少件",
        "从仓库发出了多少",
        "已出库数量",
        "交给承运商发运的有多少",
        "已经寄出几台",
    ),
    "delivered": (
        "送达现场的有多少",
        "运抵目的地数量",
        "送到客户那边的有几台",
        "实际到货多少件",
        "已配送到指定地点的数量",
    ),
    "signed": (
        "客户签收了多少件",
        "收货人签字确认了几台",
        "有签收回单的数量",
        "客户已签领多少",
        "签字收货的有多少",
    ),
    "accepted": (
        "验收通过多少件",
        "客户验收合格数量",
        "通过终验的有几台",
        "完成验收的数量",
        "验收单确认了多少",
    ),
    "service": (
        "实际服务量是多少",
        "完成了多少次上门服务",
        "处理了多少张工单",
        "售后维修次数",
        "实际服务了多少人次",
    ),
}
STAGES = tuple(REFERENCES)
INDEX = [(stage, ref) for stage, examples in REFERENCES.items() for ref in examples]
ASK = re.compile(
    r"只(?:想|要|需)?(?:问|查|看|核对|统计|确认|知道|算)|请问|想知道|要查的是|我问的是"
)
QUANTITY = re.compile(
    r"多少|几[件台次单套箱家笔]|哪个数|哪一?笔|数量|金额|总量|几何|几成"
)


def focus_question(text: str) -> str:
    """Use the explicit request where possible. No stage-specific matching here."""
    parts = [
        part.strip() for part in re.split(r"[，,。！？!?；;\n]+", text) if part.strip()
    ]
    if not parts:
        raise ValueError("Question contains only punctuation")
    for i in reversed(range(len(parts))):
        part = parts[i]
        marker = ASK.search(part)
        if marker or QUANTITY.search(part):
            focus = part[marker.end() :].strip(" ：:") if marker else part
            if not focus and i + 1 < len(parts):
                return parts[i + 1]
            # A bare "多少" can follow the target on the other side of a comma.
            if i and re.fullmatch(r"(?:一共|合计|总共)?(?:是|有|为)?多少.{0,2}", focus):
                return parts[i - 1] + focus
            if focus:
                return focus
    return parts[-1]


def ngrams(text: str) -> Counter:
    chars = "".join(c for c in text.lower() if c.isalnum())
    return Counter(chars[i : i + n] for n in (1, 2) for i in range(len(chars) - n + 1))


def lexical_scores(questions: list[str]) -> list[list[float]]:
    """Term-frequency cosine over character unigrams and bigrams."""

    def normalized(text):
        counts = ngrams(text)
        norm = math.sqrt(sum(value * value for value in counts.values()))
        return {term: value / norm for term, value in counts.items()}

    refs = [normalized(ref) for _, ref in INDEX]
    return [
        [sum(weight * ref.get(term, 0) for term, weight in q.items()) for ref in refs]
        for q in map(normalized, questions)
    ]


def bge_features(questions: list[str]):
    # Set offline mode before importing either HF library, even in a fresh shell.
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false",
    )
    start = time.perf_counter()
    import torch
    import transformers
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL, local_files_only=True, trust_remote_code=False
    )
    model = (
        AutoModel.from_pretrained(
            MODEL, local_files_only=True, trust_remote_code=False, use_safetensors=True
        )
        .to("cpu")
        .eval()
    )
    loaded = time.perf_counter()

    @torch.inference_mode()
    def encode(texts):
        batches = []
        for i in range(0, len(texts), 8):
            batch = tokenizer(texts[i : i + 8], padding=True, return_tensors="pt")
            if batch["input_ids"].size(1) > model.config.max_position_embeddings:
                raise ValueError("Question exceeds model context")
            cls = model(**batch).last_hidden_state[:, 0]
            batches.append(torch.nn.functional.normalize(cls, dim=1))
        return torch.cat(batches)

    # Symmetric question-to-question matching with the snapshot's CLS pooling.
    references = encode([ref for _, ref in INDEX])
    indexed = time.perf_counter()
    features = encode(questions)
    end = time.perf_counter()
    return (
        features,
        references,
        {
            "name": MODEL,
            "revision": getattr(model.config, "_commit_hash", None),
            "torch": str(torch.__version__),
            "transformers": transformers.__version__,
            "device": "cpu",
            "threads": torch.get_num_threads(),
            "pooling": "normalized_cls",
            "load_s": loaded - start,
            "index_s": indexed - loaded,
            "query_s": end - indexed,
        },
    )


def bge_scores(questions: list[str]):
    features, references, metadata = bge_features(questions)
    return (features @ references.T).tolist(), metadata


def predict(similarities):
    scores = dict.fromkeys(STAGES, -math.inf)
    for (stage, _), value in zip(INDEX, similarities, strict=True):
        if not math.isfinite(value):
            raise ValueError("Non-finite similarity")
        scores[stage] = max(scores[stage], value)
    ranking = sorted(STAGES, key=scores.get, reverse=True)
    best, second = ranking[:2]
    margin = scores[best] - scores[second]
    # Avoid assigning an arbitrary stage for ties or zero lexical overlap.
    return {
        "prediction": best if margin > 1e-10 else None,
        "score": scores[best],
        "margin": margin,
        "scores": scores,
    }


def input_questions(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a non-empty JSON array")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("Expected an object per sample")
        key, text = row.get("id"), row.get("text")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("IDs must be unique non-empty strings")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Missing question for " + key)
        seen.add(key)
        yield key, focus_question(text)


def evaluate(rows):
    start = time.perf_counter()
    ids, questions = zip(*input_questions(rows))
    questions = list(questions)
    # Inference receives only question strings. The ID is retained for reporting.
    lexical_start = time.perf_counter()
    lexical = [predict(values) for values in lexical_scores(questions)]
    bge_start = time.perf_counter()
    similarities, metadata = bge_scores(questions)
    semantic = [predict(values) for values in similarities]
    scored = time.perf_counter()

    # Label access begins only after BOTH sets of predictions have been finalized.
    results = []
    for key, row, left, right in zip(ids, rows, lexical, semantic, strict=True):
        stage = row.get("stage")
        if stage not in STAGES:
            raise ValueError("Invalid stage for " + key)
        for model in (left, right):
            model["hit"] = model["prediction"] == stage
        results.append({"id": key, "stage": stage, "ngram": left, "bge": right})

    def metrics(items, name):
        hits = sum(item[name]["hit"] for item in items)
        return {
            "n": len(items),
            "hits": hits,
            "accuracy": hits / len(items) if items else None,
        }

    summary = {}
    for name, elapsed in (
        ("ngram", bge_start - lexical_start),
        ("bge", scored - bge_start),
    ):
        summary[name] = {
            **metrics(results, name),
            "elapsed_s": elapsed,
            "by_stage": {
                s: metrics([r for r in results if r["stage"] == s], name)
                for s in STAGES
            },
        }
    return {
        "diagnostic_only": True,
        "offline": True,
        "n": len(results),
        "retrieval": "max_cosine_over_shared_question_examples",
        "model": metadata,
        "elapsed_s": time.perf_counter() - start,
        "summary": summary,
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() and args.input.samefile(args.output):
        parser.error("Input and output must be different files")
    data = json.loads(args.input.read_text(encoding="utf-8"))
    report = evaluate(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
