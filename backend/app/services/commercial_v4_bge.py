"""Opt-in, pinned BGE-zh sentence encoder. No network, remote code or pickle weights."""

import base64
import binascii
import math
import os
import re
from array import array
from functools import lru_cache
from hashlib import file_digest, sha256
from pathlib import Path
from threading import BoundedSemaphore, Lock

from app.services.commercial_runtime import digest

FILES = {
    "config.json": "0b7c7a0eaec16a8ee9c94ae25dbc6b5bd3aff370cab9b6019a79e78b3cba4ea4",
    "tokenizer.json": "7dfbf1966ebf99d471c3796e9b457329d2b2182b817e144f1e904b957745c839",
    "model.safetensors": "48c662dd25fbfe6784dc4a5b553bc9de4731644eb6fa2e54e57f6857bbce35a3",
}
PREFIX = "为这个句子生成表示以用于检索相关文章："
TOKENIZER = "bge-large-zh-cls-512-v1"
DIMENSION = 1024
FORMAT = "signed-int8-max-abs/1"
IDENTITY = digest([FILES, PREFIX, TOKENIZER, DIMENSION, FORMAT])
_LOCK = Lock()
_WAITERS = BoundedSemaphore(3)


def queue_ms():
    value = os.getenv("AF_DOCUMENT_BGE_QUEUE_MS", "")
    return (
        int(value)
        if re.fullmatch(r"(?:[1-9][0-9]{0,2}|[1-4][0-9]{3}|5000)", value)
        else 0
    )


def _acquire():
    # One encoder, three waiting slots per process. Never wait for queue
    # admission. Timeout covers waiting for the encoder, not inference.
    if _LOCK.acquire(blocking=False):
        return True
    limit = queue_ms()
    if not limit or not _WAITERS.acquire(blocking=False):
        return False
    try:
        return _LOCK.acquire(timeout=limit / 1000)
    finally:
        _WAITERS.release()


def _stamp(path):
    stats = [(path / name).stat() for name in FILES]
    return tuple(
        (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for s in stats
    )


@lru_cache(maxsize=1)
def _verified(path, stamp):
    for name, expected in FILES.items():
        if not (path / name).is_file():
            return False
        with (path / name).open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != expected:
                return False
    return _stamp(path) == stamp


def manifest(directory):
    path = Path(directory)
    if not path.is_absolute():
        return None
    try:
        stamp = _stamp(path)
        if any(item[2] > 1_500_000_000 for item in stamp) or not _verified(path, stamp):
            return None
    except OSError:
        return None
    return {
        "id": IDENTITY,
        "dimension": DIMENSION,
        "tokenizer": TOKENIZER,
        "_path": path,
        "_stamp": stamp,
    }


@lru_cache(maxsize=1)
def _load(path, stamp):
    from tokenizers import Tokenizer
    from transformers import BertConfig, BertModel

    if not _verified(path, stamp) or _stamp(path) != stamp:
        raise ValueError("identity")
    tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=512)
    config = BertConfig.from_json_file(str(path / "config.json"))
    model = (
        BertModel.from_pretrained(
            str(path), config=config, local_files_only=True, use_safetensors=True
        )
        .eval()
        .to("cpu")
    )
    return tokenizer, model


def encode(model, texts, *, query=False):
    """Return all normalized vectors or none. Never persist source strings here."""
    if model["id"] != IDENTITY or not 1 <= len(texts) <= 8 or not _acquire():
        return None
    try:
        import torch

        path = model["_path"]
        stamp = model["_stamp"]
        if _stamp(path) != stamp:
            return None
        tokenizer, encoder = _load(path, stamp)
        values = [(PREFIX if query else "") + text for text in texts]
        ids = tokenizer.encode_batch(values)
        with torch.inference_mode():
            cls = encoder(
                input_ids=torch.tensor([x.ids for x in ids]),
                attention_mask=torch.tensor([x.attention_mask for x in ids]),
            ).last_hidden_state[:, 0]
            vectors = torch.nn.functional.normalize(cls, p=2, dim=1).tolist()
        if (
            _stamp(path) != stamp
            or len(vectors) != len(texts)
            or any(
                len(row) != DIMENSION
                or not math.isclose(sum(x * x for x in row), 1, abs_tol=0.00005)
                for row in vectors
            )
        ):
            return None
        return [[round(x, 7) for x in row] for row in vectors]
    except (
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
    ):
        return None
    finally:
        _LOCK.release()


def pack(vector):
    # Per-row max-abs scaling preserves direction. Cosine does not require
    # the original magnitude. Three full float JSON indices exceed 6 MB.
    peak = max(abs(x) for x in vector)
    if len(vector) != DIMENSION or not 0 < peak <= 1:
        raise ValueError("invalid BGE vector")
    payload = array("b", (round(127 * x / peak) for x in vector)).tobytes()
    return sha256(payload).hexdigest() + ":" + base64.b64encode(payload).decode("ascii")


def unpack(value):
    if (
        not isinstance(value, str)
        or len(value) != 65 + 4 * ((DIMENSION + 2) // 3)
        or value[64] != ":"
    ):
        return None
    try:
        payload = base64.b64decode(value[65:], validate=True)
    except (ValueError, binascii.Error):
        return None
    if (
        len(payload) != DIMENSION
        or sha256(payload).hexdigest() != value[:64]
        or 128 in payload
        or (127 not in payload and 129 not in payload)
    ):
        return None
    return array("b", payload)


def cosine(query, value):
    values = unpack(value)
    if values is None:
        return None
    return sum(x * y for x, y in zip(query, values, strict=True)) / math.sqrt(
        sum(x * x for x in values)
    )
