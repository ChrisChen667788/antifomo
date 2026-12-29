"""Match real renders to a local reference gallery using CLIP. No aesthetic auto-approval."""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from .catalog import save
from .model import LAYOUTS
from .vision import inspect_image


def embed(blobs, weights):
    """Encode the entire canvas, including margins, without CLIP's default center crop."""
    import torch
    from transformers import CLIPModel, CLIPProcessor

    path = Path(weights).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("missing local weights")
    torch.set_num_threads(min(4, torch.get_num_threads()))
    model = CLIPModel.from_pretrained(
        path, local_files_only=True, weights_only=True
    ).eval()
    processor = CLIPProcessor.from_pretrained(path, local_files_only=True)
    size = int(model.config.vision_config.image_size)
    output = []
    with torch.inference_mode():
        for start in range(0, len(blobs), 8):
            batch = []
            for data in blobs[start : start + 8]:
                with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as frame:
                    if (
                        frame.width * frame.height > 12_000_000
                        or max(frame.size) > 6000
                    ):
                        raise ValueError("image size")
                    batch.append(frame.convert("RGB"))
            inputs = processor(
                images=batch,
                return_tensors="pt",
                do_center_crop=False,
                size={"height": size, "width": size},
            )
            features = model.get_image_features(pixel_values=inputs["pixel_values"])
            v = getattr(features, "pooler_output", features)
            output.append(torch.nn.functional.normalize(v, dim=-1).cpu().numpy())
    return np.vstack(output)


def neighbours(refs, labels, probe):
    if (
        len(refs) != len(labels)
        or not len(labels)
        or not len(probe)
        or any(v not in LAYOUTS for v in labels)
        or not np.isfinite(refs).all()
        or not np.isfinite(probe).all()
    ):
        raise ValueError("gallery")
    result = []
    for scores in probe @ refs.T:
        candidates = {}
        for i in np.argsort(-scores, kind="stable"):
            candidates.setdefault(
                labels[i],
                {
                    "ref": int(i) + 1,
                    "layout": labels[i],
                    "cosine": round(float(scores[i]), 5),
                },
            )
        top = list(candidates.values())[:2]
        gap = top[0]["cosine"] - top[-1]["cosine"]
        result.append(
            {"nearest": top, "gap": round(gap, 5), "ambiguous": bool(gap < 0.02)}
        )
    return result


def compare_images(reference, probes, weights):
    """Work on freshly rendered files. Emit only aggregate features and row indices."""
    if not 1 <= len(reference) <= 128 or not 1 <= len(probes) <= 128:
        raise ValueError("reference count")
    raw = []
    measured = []
    for f in [p for p, _ in reference] + list(probes):
        if (
            f.is_symlink()
            or not f.is_file()
            or not 0 < f.stat().st_size <= 12 * 1024**2
        ):
            raise ValueError("image file")
        data = f.read_bytes()
        measured.append(inspect_image(data))
        raw.append(data)
    vectors = embed(raw, weights)
    n = len(reference)
    hits = neighbours(vectors[:n], [v for _, v in reference], vectors[n:])
    return {
        "mode": "visual_reference_only",
        "reference_count": n,
        "rows": [
            {"page": i + 1, "technical": m, **h}
            for i, (m, h) in enumerate(zip(measured[n:], hits, strict=True))
        ],
    }


def rendered(folder):
    # A duel render directory includes binding of the PNG number to its actual Office layout.
    path = folder / "checks.json"
    if path.is_symlink() or path.stat().st_size > 1_000_000:
        raise ValueError("checks")
    rows = json.loads(path.read_text())
    if not 1 <= len(rows) <= 128:
        raise ValueError("checks")
    return [
        (folder / f"page-{i}.png", r["effectiveLayout"])
        for i, r in enumerate(rows, 1)
        if not r["blocked"] and r["effectiveLayout"] in LAYOUTS
    ]


def run(gallery, trial, weights, out):
    if out.exists():
        raise FileExistsError
    refs = rendered(gallery)
    probes = rendered(trial)
    if not refs or not probes:
        raise ValueError("empty")
    report = compare_images(refs, [p for p, _ in probes], weights)
    report["gallery_layouts"] = [v for _, v in refs]
    for row, (p, kind) in zip(report["rows"], probes, strict=True):
        row["page"] = int(p.stem.split("-")[-1])
        row["expected_layout"] = kind
        row["match"] = row["nearest"][0]["layout"] == kind
    report["hits"] = sum(r["match"] for r in report["rows"])
    save(out, report)
    print(report["hits"], len(probes))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("gallery", "trial", "weights", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    run(**vars(parser.parse_args()))
