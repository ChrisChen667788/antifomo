"""Optional CPU-only encoder. No downloads, user text cache or project index."""

import os
from threading import Lock

from forecast_io import ensure


def centroids(samples, labels):
    """Blend similarity to nearest examples with the class direction."""
    import numpy as np

    x = np.array(samples, dtype=float)
    ensure(
        x.ndim == 2
        and x.shape[0] == len(labels)
        and x.shape[1] > 1
        and np.isfinite(x).all()
    )
    ensure(np.allclose(np.linalg.norm(x, axis=1), 1, atol=1e-4))
    center = x.mean(0)

    def normalized(a):
        n = np.linalg.norm(a, axis=-1, keepdims=True)
        ensure(np.isfinite(n).all() and (n > 1e-9).all())
        return a / n

    base = normalized(x - center)
    keys = sorted(set(labels))
    chunks = [base[np.array(labels) == k] for k in keys]
    directions = normalized(np.array([z.mean(0) for z in chunks]))

    def score(v):
        q = np.array(v, dtype=float)
        ensure(q.shape == center.shape and np.isclose(np.linalg.norm(q), 1, atol=1e-4))
        q = normalized(q - center)
        similarities = directions @ q
        return {
            k: float(0.5 * similarities[i] + 0.5 * np.sort(group @ q)[-3:].mean())
            for i, (k, group) in enumerate(zip(keys, chunks, strict=True))
        }

    return score


def from_directory(directory):
    from app.services import commercial_v4_bge as runtime
    from enterprise_finder_language import SEEDS

    info = runtime.manifest(directory)
    if not info:
        return None
    keys = [key for key, group in SEEDS.items() for _ in group]
    samples = [q for group in SEEDS.values() for q in group]
    vectors = []
    for offset in range(0, len(samples), 8):
        batch = runtime.encode(info, samples[offset : offset + 8])
        if not batch:
            return None
        vectors.extend(batch)
    predict = centroids(vectors, keys)
    gate = Lock()

    def model(text):
        if not gate.acquire(blocking=False):
            return None
        try:
            query = runtime.encode(info, [text])
            return predict(query[0]) if query else None
        finally:
            gate.release()

    return model


def local_model():
    path = os.environ.get("AF_FINDER_BGE_DIR")
    if not path:
        return None
    try:
        model = from_directory(path)
        if model:
            return model
    except (ImportError, RuntimeError, ValueError, TypeError, OSError, AttributeError):
        pass
    # Never silently report a model result after a failed startup.
    return lambda _: None
