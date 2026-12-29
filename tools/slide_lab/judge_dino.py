"""Optional local DINOv2 features for personal pair ranking and controlled tests.

This is a frozen visual encoder, not a quality model. Do not train on generated
labels as a proxy for a person's preferences. The encoder reads only local,
trusted weights. No network, model download or automatic change to defaults.
"""

from __future__ import annotations

import json
from pathlib import Path

from .judge import _render_rgb


class SlideEncoder:
    """Supply a local Hugging Face DINOv2 folder with safetensors weights."""

    def __init__(self, folder: str | Path):
        path = Path(folder).resolve(strict=True)
        config = json.loads((path / "config.json").read_text())
        if (
            config.get("model_type") != "dinov2"
            or config.get("patch_size") != 14
            or not (path / "model.safetensors").is_file()
        ):
            raise ValueError("expected local DINOv2 /14 safetensors")
        from transformers import Dinov2Model

        self.model = Dinov2Model.from_pretrained(
            str(path), local_files_only=True, use_safetensors=True
        ).eval()

    def encode(self, png: bytes):
        """Return a unit vector of CLS and spatial patch summary statistics."""
        import numpy as np
        import torch
        from PIL import Image, ImageOps

        with _render_rgb(png) as source:
            image = ImageOps.pad(
                source, (392, 224), method=Image.Resampling.BICUBIC, color="white"
            )
            pixels = np.asarray(image, dtype=np.float32) / 255.0
        pixels -= np.array([0.485, 0.456, 0.406], dtype=np.float32)
        pixels /= np.array([0.229, 0.224, 0.225], dtype=np.float32)
        with torch.inference_mode():
            hidden = self.model(
                pixel_values=torch.from_numpy(pixels).permute(2, 0, 1)[None]
            ).last_hidden_state[0]
            patches = hidden[1:]
            embedding = torch.cat((hidden[0], patches.mean(dim=0), patches.std(dim=0)))
            return torch.nn.functional.normalize(embedding, dim=0).cpu().numpy()


def fit_pair_ranker(pairs):
    """Fit a local, no-intercept SVM from explicitly preferred/rejected embeddings.

    One independent outcome per item. Hold out entire projects before calling.
    For diagnostic tests, keep synthetic fault labels out of the personal model.
    Returns a signed margin function, not a calibrated probability.
    """
    import numpy as np

    def diff(left, right):
        a, b = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
        if (
            a.shape != b.shape
            or a.ndim != 1
            or not a.size
            or not np.isfinite([a, b]).all()
        ):
            raise ValueError("Expected matching finite visual vectors")
        return a - b

    x = np.asarray([diff(a, b) for a, b in pairs])
    weights = fit_deltas(x)

    def margin(left, right):
        return float(weights @ diff(left, right))

    return margin


def fit_deltas(values):
    """Fit from private journal deltas without requiring any original slides."""
    import numpy as np
    from sklearn.svm import LinearSVC

    x = np.asarray(values, dtype=float)
    if x.ndim != 2 or not np.isfinite(x).all():
        raise ValueError("Expected a matrix of finite visual differences")
    if not x.size or not np.any(x, axis=1).all():
        raise ValueError("No distinct preferred/rejected signal")
    y = np.ones(len(x))
    classifier = LinearSVC(fit_intercept=False, C=1.0, random_state=1)
    classifier.fit(np.vstack((x, -x)), np.concatenate((y, -y)))

    return classifier.coef_[0].copy()


def holdout_margins(records):
    """Evaluate preference pairs without sharing a source or exact render.

    Each record is (groups, preferred_vector, rejected_vector). Supply a
    nonempty tuple of independent grouping keys, e.g. (project,) for personal
    feedback or (source_slide, damage_type) for strict diagnostic testing.
    Any shared key in the same position excludes an example. A positive margin
    favors the chosen page. None means no independent training data.
    """
    import numpy as np

    samples = []
    for groups, chosen, other in records:
        if (
            not isinstance(groups, tuple)
            or not groups
            or (samples and len(groups) != len(samples[0][0]))
        ):
            raise ValueError("Each pair needs consistent holdout groups")
        a, b = np.asarray(chosen, dtype=float), np.asarray(other, dtype=float)
        if (
            a.shape != b.shape
            or a.ndim != 1
            or not a.size
            or not np.isfinite([a, b]).all()
            or np.array_equal(a, b)
        ):
            raise ValueError("Expected two distinct valid vectors")
        samples.append((groups, a, b, {a.tobytes(), b.tobytes()}))
    result = []
    for groups, chosen, other, views in samples:
        training = [
            (a, b)
            for keys, a, b, seen in samples
            if views.isdisjoint(seen)
            and all(x != y for x, y in zip(groups, keys, strict=True))
        ]
        result.append(fit_pair_ranker(training)(chosen, other) if training else None)
    return result
