"""Local retrieval of approved design cues. No service credentials or automatic downloads."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np


def memos(docs, queries, scratch):
    source = os.environ.get("AF_TRIAL_MEMOS_SRC")
    if not source or not Path(source).is_dir():
        raise RuntimeError("missing pinned MemOS source")
    deps = os.environ.get("AF_SLIDE_MEMOS_DEPS", "")
    if deps:
        deps = str(Path(deps).resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix="recall-", dir=scratch) as tmp:
        env = {
            "HOME": tmp,
            "TMPDIR": tmp,
            "PATH": "/usr/bin:/bin",
            "XDG_CACHE_HOME": tmp,
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "OMP_NUM_THREADS": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "WECHAT_AGENT_AUTO_START": "false",
        }
        start = time.perf_counter()
        proc = subprocess.run(
            [
                sys.executable,
                "-IB",
                str(Path(__file__).with_name("memos_worker.py").resolve()),
                str(Path(source).resolve()),
                deps,
            ],
            cwd=tmp,
            env=env,
            input=json.dumps({"docs": docs, "queries": queries}).encode(),
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            timeout=180,
            check=False,
        )
        if proc.returncode:
            raise RuntimeError("open-source component failed")
        report = json.loads((Path(tmp) / "response.json").read_text())
        report["wall_ms"] = round((time.perf_counter() - start) * 1000, 2)
        if (
            report["after_purge"] != 0
            or report["readback"] != len(docs)
            or len(report["ranks"]) != len(queries)
            or any(
                len(x) != len(set(x))
                or any(type(i) is not int or not 0 <= i < len(docs) for i in x)
                for x in report["ranks"]
            )
        ):
            raise RuntimeError("invalid component response")
        return report


def tokens(text):
    t = "".join(re.findall(r"[\w]", text.casefold()))
    return Counter([*t, *(t[i : i + 2] for i in range(len(t) - 1))])


def lexical(docs, queries):
    rows = [tokens(s) for s in (*docs, *queries)]
    df = Counter(t for r in rows[: len(docs)] for t in r)
    weights = {t: math.log((len(docs) + 1) / (n + 1)) + 1 for t, n in df.items()}

    def row(bag):
        v = {t: n * weights.get(t, 1) for t, n in bag.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        return {t: x / norm for t, x in v.items()}

    vectors = [row(x) for x in rows]
    return [
        [sum(q.get(t, 0) * x for t, x in r.items()) for r in vectors[: len(docs)]]
        for q in vectors[len(docs) :]
    ]


def dense(docs, queries, model_dir):
    """BGE CLS-normalized semantic baseline. Only an existing local directory is allowed."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    path = Path(model_dir).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("local model")
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    tokenizer = AutoTokenizer.from_pretrained(
        path, local_files_only=True, trust_remote_code=False
    )
    model = AutoModel.from_pretrained(
        path, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()
    text = list(docs) + ["为这个句子生成表示以用于检索相关文章：" + q for q in queries]
    features = []
    with torch.inference_mode():
        for i in range(0, len(text), 12):
            inputs = tokenizer(
                text[i : i + 12],
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=128,
            )
            vectors = model(**inputs).last_hidden_state[:, 0]
            features.append(torch.nn.functional.normalize(vectors, dim=1))
        f = torch.cat(features)
        return (f[len(docs) :] @ f[: len(docs)].T).tolist()


def ranks(matrix):
    return [
        [int(i) for i in np.argsort(-np.asarray(row), kind="stable")[:8] if row[i] > 0]
        for row in matrix
    ]


def fuse(*sets):
    def rrf(lists):
        s = Counter()
        for ranking in lists:
            for i, v in enumerate(ranking):
                s[v] += 1 / (10 + i)
        return [v for v, _ in s.most_common(8)]

    return [rrf(seq) for seq in zip(*sets, strict=True)]


def retrieve(docs, queries, work, *, bge=None, use_memos=False, strict=False):
    if (
        not 0 < len(docs) <= 2048
        or not 0 < len(queries) <= 256
        or any(
            not isinstance(t, str) or not 1 <= len(t) <= 384 for t in (*docs, *queries)
        )
    ):
        raise ValueError("cue bounds")
    t = time.perf_counter()
    scores = lexical(docs, queries)
    result = {"local": ranks(scores)}
    meta = {"local_ms": round((time.perf_counter() - t) * 1000, 3)}
    if bge:
        t = time.perf_counter()
        matrix = dense(docs, queries, bge)
        result["dense"] = ranks(matrix)
        result["hybrid"] = fuse(result["local"], result["dense"])
        meta["dense_ms"] = round((time.perf_counter() - t) * 1000, 3)
    if use_memos:
        try:
            evidence = memos(docs, queries, work)
        except (
            ValueError,
            KeyError,
            OSError,
            RuntimeError,
            subprocess.TimeoutExpired,
        ) as exc:
            if strict:
                raise
            meta["fallback"] = type(exc).__name__
        else:
            result["memos"] = evidence.pop("ranks")
            result["combined"] = fuse(
                result["local"], *([result["dense"]] if bge else []), result["memos"]
            )
            meta["memos"] = evidence
    return result, meta
