"""Offline prototype matching and visible-ink checks for the four field icons.

Image, assigned mark and Chinese text are independent inputs. No logging, OCR,
downloads, fitting on feedback or changes to production routing.
"""

from __future__ import annotations

import re
import zlib
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .judge_dino import SlideEncoder

# The language prototypes describe business roles. The visual prototypes come
# from a separately supplied, trusted gallery. Never use the target as a prior.
_ANCHORS = {
    "chip": (
        "芯片算力与模型推理",
        "GPU 加速计算，提升吞吐量",
        "模型部署所需的显存和处理器",
    ),
    "headset": (
        "客服耳麦与电话接听",
        "坐席回访，交接班处理客户来电",
        "服务人员接手咨询并跟进",
    ),
    "gate": ("访问权限与身份认证", "授权哪些人员查看和修改", "核实身份，控制可见范围"),
    "vault": (
        "档案归档及历史资料检索",
        "查找原始文档和证据出处",
        "查询历史工单和原始记录",
    ),
}
_TERMS = {
    "chip": r"芯片|算力|推理|显存|处理器|\b(?:gpu|cpu|npu)\b",
    "headset": r"客服|耳麦|坐席|来电|回访|接听|接线|交接班",
    "gate": r"授权|鉴权|钥匙|权限|身份认证|访问控制|门禁",
    "vault": r"档案|归档|原始记录|证据|历史工单|知识库|凭证|文档检索",
}
_NAMES = tuple(_ANCHORS)
_LIMIT = 16 * 1024**2


def _png(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= _LIMIT:
        raise ValueError("expected bounded PNG bytes")
    try:
        with Image.open(BytesIO(data), formats=("PNG",)) as im:
            if (
                min(im.size) < 32
                or max(im.size) > 8192
                or im.width * im.height > 16_777_216
                or im.is_animated
            ):
                raise ValueError("PNG geometry")
            return im.convert("RGBA")
    except (
        OSError,
        EOFError,
        SyntaxError,
        zlib.error,
        Image.DecompressionBombError,
    ) as e:
        raise ValueError("invalid PNG") from e


def _bytes(image):
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _subject(image):
    """Use source alpha. For flattened crops approximate a smooth background
    by interpolating the four corners. Photos and textured backgrounds need review.
    """
    image.thumbnail((256, 256), Image.Resampling.LANCZOS)
    image = Image.frombytes("RGBA", image.size, image.tobytes())
    if image.getchannel("A").getextrema()[0] < 16:
        return image, "alpha"
    rgb = np.asarray(image.convert("RGB"), dtype=float)
    corners = np.array(
        [
            [
                np.median(row[sl], axis=(0, 1))
                for sl in (slice(None, 3), slice(-3, None))
            ]
            for row in (rgb[:3], rgb[-3:])
        ]
    )
    x = np.linspace(0, 1, image.width)[None, :, None]
    y = np.linspace(0, 1, image.height)[:, None, None]
    left = corners[0, 0] * (1 - y) + corners[1, 0] * y
    right = corners[0, 1] * (1 - y) + corners[1, 1] * y
    background = left * (1 - x) + right * x
    mask = np.max(np.abs(rgb - background), axis=2) > 17
    image.putalpha(Image.fromarray(mask.astype(np.uint8) * 255))
    return image, "corners"


def _profile(image):
    """Foreground-only cues, deliberately independent of classifier confidence."""
    core = np.asarray(image.getchannel("A").filter(ImageFilter.MinFilter(3))) >= 192
    if core.sum() < 48:
        return None
    rgb = np.asarray(image.convert("RGB"), dtype=np.int32)[core]
    bins = (rgb // 4) @ np.array([4096, 64, 1])
    counts = np.bincount(bins)
    flat = np.partition(counts, -min(6, counts.size))[-6:].sum() / len(rgb)
    low, high = np.quantile(rgb @ np.array([0.2126, 0.7152, 0.0722]), [0.05, 0.95])
    return {
        "top_six_fraction": round(float(flat), 4),
        "blue_minus_red": round(float((rgb[:, 2] - rgb[:, 0]).mean()), 2),
        "luma_span": round(float(high - low), 2),
    }


def compare_finish(before: bytes, after: bytes):
    """Paired light/material study only. Require matching silhouettes and view."""
    a, b = (_png(x) for x in (before, after))
    if a.size != b.size or any(
        x.getchannel("A").getextrema() != (0, 255) for x in (a, b)
    ):
        raise ValueError("matching transparent renders required")
    a, b = (_subject(x)[0] for x in (a, b))
    p, q = (np.asarray(x.getchannel("A")) >= 192 for x in (a, b))
    union = int((p | q).sum())
    iou = float((p & q).sum()) / max(union, 1)
    if iou < 0.985 or union < 64:
        return {"comparable": False, "mask_iou": round(iou, 5)}
    values = [np.asarray(x.convert("L"), dtype=float)[p & q] for x in (a, b)]
    delta = np.abs(values[0] - values[1])
    return {
        "comparable": True,
        "mask_iou": round(iou, 5),
        "median_abs_luma": round(float(np.median(delta)), 2),
        "p90_abs_luma": round(float(np.quantile(delta, 0.9)), 2),
        "changed_fraction": round(float((delta >= 12).mean()), 4),
    }


def _geometry(canvas, box, others, caption):
    def valid(values, n):
        return (
            isinstance(values, (tuple, list))
            and len(values) == n
            and all(
                isinstance(v, (float, int))
                and not isinstance(v, bool)
                and -1e9 <= v <= 1e9
                for v in values
            )
            and min(values[-2:]) >= 1e-6
        )

    if (
        not valid(canvas, 2)
        or not isinstance(others, (list, tuple))
        or len(others) > 128
        or not all(valid(v, 4) for v in others)
    ):
        raise ValueError("expected positive canvas and bounded XYWH boxes")
    if (box is None and others) or (box is not None and not valid(box, 4)):
        raise ValueError("expected icon XYWH")
    if caption is not None and (
        type(caption) is not int or not 0 <= caption < len(others)
    ):
        raise ValueError("caption index")


def _spatial(image, box, others, canvas, caption, issues):
    if box is None:
        return None
    x, y, w, h = box
    cw, ch = canvas
    iy, ix = np.nonzero(np.asarray(image.getchannel("A")) >= 128)
    if not len(ix):
        return {"visible": False}
    u = x + w * (ix + 0.5) / image.width
    v = y + h * (iy + 0.5) / image.height
    outside = (u < 0) | (u >= cw) | (v < 0) | (v >= ch)
    occupied = np.zeros_like(outside)
    distances = []
    for a, b, width, height in others:
        dx = np.maximum(np.maximum(a - u, u - (a + width)), 0)
        dy = np.maximum(np.maximum(b - v, v - (b + height)), 0)
        occupied |= (dx == 0) & (dy == 0)
        distances.append(float(np.hypot(dx, dy).min()))
    nearest = int(np.argmin(distances)) if distances else None
    if outside.any():
        issues.append("clipped")
    if occupied.any():
        issues.append("text_overlap")
    if caption is not None and distances[caption] > distances[nearest] + ch * 0.025:
        issues.append("caption_detached")
    if max(np.ptp(u), np.ptp(v)) < ch * 0.065:
        issues.append("tiny")
    ratio = (w / h) / (image.width / image.height)
    if not 0.83 <= ratio <= 1.2:
        issues.append("distorted")
    return {
        "visible": True,
        "outside_fraction": round(float(outside.mean()), 5),
        "text_overlap_fraction": round(float(occupied.mean()), 5),
        "nearest_text": nearest,
        "nearest_distance": round(distances[nearest], 3)
        if nearest is not None
        else None,
        "center": [round(float(u.mean()), 3), round(float(v.mean()), 3)],
    }


def _rank(scores, minimum, gap):
    if scores.shape != (len(_NAMES),) or not np.isfinite(scores).all():
        raise ValueError("invalid model output")
    a, b = np.argsort(-scores)[:2]
    score = float(min(1, scores[a]))
    margin = float(scores[a] - scores[b])
    name = _NAMES[a] if score >= minimum and margin >= gap else None
    return name, round(score, 5), round(margin, 5)


class _BusinessIntent:
    def __init__(self, folder):
        self.backend = None
        if folder is not None:
            from app.services import commercial_slides_intent as intent

            model = Path(folder).resolve(strict=True)
            self.backend = intent._encoder(
                str(model), intent._parameters()["bge"]["sha256"]
            )
            if self.backend is None:
                raise ValueError("unverified local BGE model")
            features = self._embed(
                [phrase for group in _ANCHORS.values() for phrase in group]
            )
            centers = features.reshape(len(_NAMES), 3, -1).mean(axis=1)
            self.centers = centers / np.linalg.norm(centers, axis=1, keepdims=True)

    def _embed(self, texts):
        tok, model, torch = self.backend
        with torch.inference_mode():
            batch = tok(
                texts,
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            z = model(**batch).last_hidden_state[:, 0, :]
            return torch.nn.functional.normalize(z, dim=1).cpu().numpy()

    def __call__(self, text):
        if not isinstance(text, str) or len(text) > 1024:
            raise ValueError("expected short intent text")
        text = text.strip()
        if not text:
            return {"label": None, "method": "absent"}
        hits = [
            name
            for name, pattern in _TERMS.items()
            if re.search(pattern, text, re.IGNORECASE)
        ]
        if len(hits) > 1 or re.search(
            r"不要用|不讨论|不是|无需|不涉及|别用|不使用|不需要|禁止使用", text
        ):
            return {"label": None, "method": "ambiguous"}
        if self.backend is None:
            return {"label": hits[0] if hits else None, "method": "phrases"}
        if len(text) > 254:
            return {"label": None, "method": "too_long"}
        scores = self.centers @ self._embed([text])[0]
        model_label, score, margin = _rank(scores, 0.84, 0.035)
        name, method = model_label, "bge"
        if hits and model_label and model_label != hits[0]:
            name, method = None, "disagreement"
        # Keep a single explicit short-title cue on abstention unless the model
        # prefers another class by a clear margin.
        elif (
            hits
            and model_label is None
            and len(text) <= 64
            and (_NAMES[int(scores.argmax())] == hits[0] or margin < 0.035)
        ):
            name, method = hits[0], "phrases_on_abstention"
        return {
            "label": name,
            "method": method,
            "model_label": model_label,
            "similarity": score,
            "margin": margin,
        }


class SceneVision:
    """Construct once per batch. Only trusted local gallery and weight folders."""

    def __init__(self, model_dir, icons_dir, *, bge_dir=None):
        self.encoder = SlideEncoder(model_dir)
        self.language = _BusinessIntent(bge_dir)
        self.styles = {}
        refs = []
        for name in _NAMES:
            path = Path(icons_dir) / f"{name}.png"
            if path.is_symlink() or not path.is_file() or path.stat().st_size > _LIMIT:
                raise ValueError("invalid gallery image")
            image, _ = _subject(_png(path.read_bytes()))
            profile = _profile(image)
            if not profile:
                raise ValueError("empty gallery image")
            self.styles[name] = profile
            refs.append(self.encoder.encode(_bytes(image)))
        self.refs = np.stack(refs)
        if not np.isfinite(self.refs).all() or np.any(
            np.triu(self.refs @ self.refs.T, 1) > 0.995
        ):
            raise ValueError("indistinguishable or invalid gallery entries")

    def inspect_page(self, page_png_bytes, *, icon_box, canvas=(960, 540), **kwargs):
        """Crop from the actual rendered page. Reject a mismatched coordinate space."""
        _geometry(canvas, icon_box, (), None)
        if icon_box is None:
            raise ValueError("icon_box is required")
        im = _png(page_png_bytes)
        sx, sy = im.width / canvas[0], im.height / canvas[1]
        if abs(sx / sy - 1) > 0.025:
            raise ValueError("canvas and image aspect ratio differ")
        x, y, w, h = icon_box
        if x < 0 or y < 0 or x + w > canvas[0] or y + h > canvas[1]:
            raise ValueError("use inspect with original icon for off-page boxes")
        rect = (round(x * sx), round(y * sy), round((x + w) * sx), round((y + h) * sy))
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            raise ValueError("empty icon crop")
        return self._inspect(im.crop(rect), icon_box=icon_box, canvas=canvas, **kwargs)

    def inspect(self, png_bytes, **kwargs):
        """Inspect source PNG or isolated crop. Coordinates are in slide units."""
        return self._inspect(_png(png_bytes), **kwargs)

    def _inspect(
        self,
        image,
        *,
        expected=None,
        text="",
        icon_box=None,
        text_boxes=(),
        canvas=(960, 540),
        caption_index=None,
    ):
        if expected is not None and expected not in _NAMES:
            raise ValueError("unknown assigned mark")
        _geometry(canvas, icon_box, text_boxes, caption_index)
        issues = []
        observed = None
        similarity = margin = None
        image, mask = _subject(image)
        if min(image.size) < 32:
            issues.append("low_resolution")
        style = _profile(image)
        if style and not issues:
            probe = self.encoder.encode(_bytes(image))
            observed, similarity, margin = _rank(self.refs @ probe, 0.75, 0.10)
        if not observed:
            issues.append("unrecognized")
        elif expected and observed != expected:
            issues.append("wrong_icon")
        if style:
            if style["top_six_fraction"] > 0.44 or style["luma_span"] < 42:
                issues.append("flat_shading")
            if (
                observed
                and abs(
                    style["blue_minus_red"] - self.styles[observed]["blue_minus_red"]
                )
                > 68
            ):
                issues.append("palette_shift")
        intent = self.language(text)
        if intent["label"] and observed and intent["label"] != observed:
            issues.append("text_icon_mismatch")
        elif text.strip() and intent["label"] is None:
            issues.append("unclear_intent")
        spatial = _spatial(image, icon_box, text_boxes, canvas, caption_index, issues)
        conflict = any(
            x in issues
            for x in ("wrong_icon", "text_icon_mismatch", "text_overlap", "clipped")
        )
        return {
            "status": "conflict" if conflict else "review" if issues else "pass",
            "expected": expected,
            "observed": observed,
            "similarity": similarity,
            "margin": margin,
            "issues": issues,
            "intent": intent,
            "material": style,
            "spatial": spatial,
            "mask": mask,
        }
