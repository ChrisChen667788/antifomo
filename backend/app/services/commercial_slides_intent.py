"""Conservative Chinese slide intent hints. No network, no prompt logging."""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from collections import Counter
from functools import lru_cache
from pathlib import Path

_ROUTES = ("layers", "journey", "evidence")
_DATA = Path(__file__).with_name("commercial_slides_intent_data.json")
_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _parameters():
    if _DATA.stat().st_size > 512 * 1024:
        raise ValueError("intent model too large")
    params = json.loads(_DATA.read_text(encoding="utf-8"))
    if (
        not isinstance(params, dict)
        or params.get("version") != 1
        or tuple(params["routes"]) != _ROUTES
    ):
        raise ValueError("unknown intent model")
    return params


def _scores(text, clf):
    text = text.lower()
    freq = Counter(text)
    freq.update(text[i : i + 2] for i in range(len(text) - 1))
    vocab = clf["vocabulary"]
    values = [(vocab[g], n * vocab[g][0]) for g, n in freq.items() if g in vocab]
    size = math.sqrt(sum(v * v for _, v in values))
    if not size:
        return [0.0] * 3
    logits = [
        c + sum(w[i + 1] * v for w, v in values) / size
        for i, c in enumerate(clf["bias"])
    ]
    exps = [math.exp(v - max(logits)) for v in logits]
    return [e / sum(exps) for e in exps]


@lru_cache(maxsize=1)
def _encoder(folder, expected):
    path = Path(folder)
    if not path.is_absolute() or not (path / "model.safetensors").is_file():
        return None
    with (path / "model.safetensors").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            return None
    import torch
    from transformers import BertModel, BertTokenizer

    opts = {"local_files_only": True}
    tok = BertTokenizer.from_pretrained(path, **opts)
    model = (
        BertModel.from_pretrained(path, use_safetensors=True, **opts)
        .eval()
        .requires_grad_(False)
    )
    return tok, model, torch


def _semantic(text, folder, params):
    # Keep one shared, immutable local model and bound simultaneous CPU work.
    with _LOCK:
        cached = _encoder(folder, params["sha256"])
        if cached is None:
            return None
        tok, model, torch = cached
        with torch.inference_mode():
            batch = tok(text, return_tensors="pt", truncation=True, max_length=128)
            z = torch.nn.functional.normalize(model(**batch).last_hidden_state[:, 0, :])
            return (torch.tensor(params["centroids"]) @ z[0]).tolist()


def _decision(scores, thresholds):
    if not all(math.isfinite(v) for v in (*scores, *thresholds)):
        return None
    high, next_best, _ = sorted(scores, reverse=True)
    if high < thresholds[0] or high - next_best < thresholds[1] or high == next_best:
        return None
    return _ROUTES[scores.index(high)]


def _lightweight_hint(text, params):
    clf = params["tfidf"]
    return _decision(_scores(text, clf), clf["thresholds"])


def suggest(text: str) -> str | None:
    """A low-confidence request falls through to the existing planner."""
    if (
        not isinstance(text, str)
        or len(text) > 512
        or not 8 <= len(text.strip()) <= 256
    ):
        return None
    text = text.strip()
    if sum("\u4e00" <= c <= "\u9fff" for c in text) < 6:
        return None
    try:
        params = _parameters()
        folder = os.environ.get("ANTIFOMO_SLIDES_BGE_DIR", "").strip()
        if folder:
            try:
                scores = _semantic(text, folder, params["bge"])
                if scores is not None:
                    return _decision(scores, params["bge"]["thresholds"])
            except (
                ImportError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
                AttributeError,
                KeyError,
            ):
                # Missing optional ML dependencies or unusable local checkpoint.
                return _lightweight_hint(text, params)
        return _lightweight_hint(text, params)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, IndexError):
        return None
