"""Offline fitting of bounded layout corrections, type targets and visual palettes.

The classifier estimates template frequencies, NOT taste. Validation picks the candidate. The final acceptance split gates deployment
against a baseline and is never used for fitting.
"""

from __future__ import annotations

import colorsys
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from statistics import median

import numpy as np

from .badges import measure_assets

LAYOUTS = ("brief", "compare", "evidence", "journey", "layers")
GROUPS = ("pages", "icon", "image", "psd", "3d")


def token(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def bucket(chars):
    return int(chars > 100) + int(chars > 200)


def family_split(records, pilot=None):
    """Connect near-duplicate decks by shared, non-empty page geometry fingerprints."""
    parent = list(range(len(records)))
    links = defaultdict(list)
    sets = []

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, record in enumerate(records):
        keys = {
            token(
                [
                    p["blocks"],
                    p["pictures"],
                    p["shapes"],
                    p["charts"],
                    round(p["margin"], 2),
                    round(p["ink"], 2),
                    round(p["title_pt"]),
                    round(p["body_pt"]),
                ]
            )
            for p in record["data"]
            if p["blocks"] >= 2 or p["pictures"] >= 2
        }
        sets.append(keys)
        overlap = Counter()
        for key in keys:
            overlap.update(links[key])
            links[key].append(i)
        for j, num in overlap.items():
            if num >= 0.65 * max(len(keys), len(sets[j])) and (
                num >= 3 or keys == sets[j]
            ):
                parent[root(i)] = root(j)
    groups = defaultdict(list)
    for i, r in enumerate(records):
        groups[root(i)].append(r)
    ordered = sorted(groups.values(), key=lambda g: min(x["id"] for x in g))
    if len(ordered) < 6:
        raise ValueError("need six distinct template families")
    chunks = [[], [], []]
    if pilot:
        # A group touched in a feasibility run is never a final test case.
        old = [g for g in ordered if any(d["id"] in pilot for d in g)]
        unseen = [g for g in ordered if all(d["id"] not in pilot for d in g)]
        if len(unseen) < 2 or len(old) < 4:
            raise ValueError("need fresh groups")
        for i, g in enumerate(old):
            chunks[int(i % 4 == 1)].extend(g)
        for g in unseen:
            chunks[2].extend(g)
    else:
        for i, g in enumerate(ordered):
            chunks[(1 if i % 5 == 1 else 2 if i % 5 == 2 else 0)].extend(g)
    return chunks, len(ordered)


def _observations(records):
    # Limit each presentation's total influence regardless of its length.
    counts = np.zeros((3, 5))
    pages = []
    for rec in records:
        items = [
            p
            for p in rec["data"]
            if p["kind"] in LAYOUTS
            and 12 <= p["chars"] <= 1200
            and 2 <= p["blocks"] <= 70
        ]
        for p in items:
            counts[bucket(p["chars"]), LAYOUTS.index(p["kind"])] += 1 / math.sqrt(
                len(items)
            )
        pages.extend(items)
    if not pages:
        raise ValueError("not enough labelled pages per split")
    return counts, pages


def _loss(freq, probs):
    return float(-(freq * np.log(probs)).sum() / freq.sum())


def _prob(base, points):
    scores = base * np.exp(np.asarray(points) / 6.0)
    return scores / scores.sum(axis=1, keepdims=True)


def table_loop(fit, tune, hold, limit=8):
    """Fit a smoothed conditional categorical model, validate *after* quantization."""
    base = (fit.sum(axis=0) + 1) / (fit.sum() + 5)
    zero = np.zeros((3, 5), dtype=int)
    best = zero
    best_loss = _loss(tune, _prob(base, zero))
    history = [{"round": 0, "validation_loss": round(best_loss, 6), "accepted": True}]
    for step, smooth in enumerate((128, 64, 32, 16, 8, 4, 2, 1)[:limit], 1):
        posterior = (fit + smooth * base) / (fit.sum(axis=1, keepdims=True) + smooth)
        points = np.rint(6 * np.log(posterior / base)).clip(-8, 8).astype(int)
        loss = _loss(tune, _prob(base, points))
        accept = bool(loss + 1e-5 < best_loss)
        if accept:
            best_loss, best = loss, points
        history.append(
            {
                "round": step,
                "prior_strength": smooth,
                "validation_loss": round(loss, 6),
                "accepted": accept,
            }
        )

    def report(weights):
        estimate = _prob(base, weights)
        return {
            "weighted_log_loss": round(_loss(hold, estimate), 6),
            "weighted_top1": round(
                float(
                    hold[np.arange(3), np.argmax(estimate, axis=1)].sum() / hold.sum()
                ),
                5,
            ),
        }

    return best.tolist(), {
        "history": history,
        "baseline": report(zero),
        "candidate": report(best),
        "prior": base.round(6).tolist(),
    }


def _rgb(value):
    return np.array([int(value[j : j + 2], 16) for j in (0, 2, 4)]) / 255


def _hex(c):
    return "".join(f"{x:02X}" for x in np.rint(np.clip(c, 0, 1) * 255).astype(int))


def contrast(c):
    v = _rgb(c)
    return float(
        1.05
        / (
            0.05
            + np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
            @ np.array([0.2126, 0.7152, 0.0722])
        )
    )


def _colour_rows(records, assets):
    for deck in records:
        colors = [p["accent"] for p in deck["data"] if p["accent"]]
        for c, _ in Counter(colors).most_common(2):
            yield "pages", c
    for rec in assets:
        a = rec["data"]
        if a["detail"] != "header" and a["accent"]:
            yield a["family"], a["accent"]


def fit_colors(records, assets):
    """Weighted spherical k-means on hue, with one vote per material family."""
    observations = []
    for kind, color in _colour_rows(records, assets):
        if kind not in GROUPS or not re.fullmatch("[0-9A-Fa-f]{6}", color):
            continue
        h, s, v = colorsys.rgb_to_hsv(*_rgb(color))
        if v >= 0.22 and s >= 0.16:
            observations.append((kind, h, s, v))
    counts = Counter(k for k, *_ in observations)
    if len(observations) < 8:
        return ["185AB0"], dict(counts), []
    theta = np.array([o[1] for o in observations]) * math.tau
    x = np.stack([np.cos(theta), np.sin(theta)], axis=1)
    wt = np.array([1 / counts[o[0]] for o in observations])
    wt /= wt.sum()
    centers = np.array([[math.cos(a), math.sin(a)] for a in np.arange(4) * math.pi / 2])
    history = []
    for _ in range(24):
        labels = (x @ centers.T).argmax(axis=1)
        for i in range(len(centers)):
            use = labels == i
            v = (x[use] * wt[use, None]).sum(axis=0)
            if np.linalg.norm(v) > 1e-9:
                centers[i] = v / np.linalg.norm(v)
        loss = float(((1 - (x @ centers.T).max(axis=1)) * wt).sum())
        history.append(round(loss, 7))
        if len(history) > 1 and abs(history[-1] - history[-2]) < 1e-6:
            break
    labels = (x @ centers.T).argmax(axis=1)
    palette = []
    for i in sorted(range(len(centers)), key=lambda k: -wt[labels == k].sum()):
        # A cluster represented by only one file is never a brand recommendation.
        members = [o for o, l in zip(observations, labels, strict=True) if l == i]
        if len(members) < 5:
            continue
        hue = math.atan2(centers[i, 1], centers[i, 0]) / math.tau % 1
        sat = min(0.92, max(0.62, median(o[2] for o in members)))
        val = min(0.84, max(0.49, median(o[3] for o in members)))
        rgb = colorsys.hsv_to_rgb(hue, sat, val)
        while contrast(_hex(rgb)) < 4.6:
            rgb = np.array(rgb) * 0.97
        palette.append(_hex(rgb))
    return palette or ["185AB0"], dict(counts), history


def _targets(rows):
    def typ(key, lo, hi):
        values = [p[key] for p in rows if lo <= p[key] <= hi]
        return round(float(median(values)), 3) if len(values) >= 5 else None

    return {
        "examples": len(rows),
        "title": typ("title_pt", 16, 60),
        "body": typ("body_pt", 9, 35),
        "margin": typ("margin", 0.01, 0.18),
        "occupancy": typ("ink", 0.08, 0.96),
    }


def preference(points, feedback):
    """Only explicitly chosen alternatives count. No title, client, or text fields."""
    data = np.array(points, dtype=int)
    wins = np.zeros_like(data)
    for v in feedback:
        if (
            not isinstance(v, dict)
            or set(v) != {"bin", "winner", "loser"}
            or type(v["bin"]) is not int
            or v["bin"] not in (0, 1, 2)
            or v["winner"] not in LAYOUTS
            or v["loser"] not in LAYOUTS
            or v["winner"] == v["loser"]
        ):
            raise ValueError("invalid local feedback")
        wins[v["bin"], LAYOUTS.index(v["winner"])] += 1
        wins[v["bin"], LAYOUTS.index(v["loser"])] -= 1
    return (data + wins.clip(-3, 3)).clip(-8, 8).tolist()


def train(decks, assets, limit=8, feedback=None, pilot=None):
    if not 1 <= limit <= 8:
        raise ValueError("rounds must be 1..8")
    if (feedback is not None and not isinstance(feedback, list)) or len(
        feedback or []
    ) > 1000:
        raise ValueError("feedback")
    (train_set, dev, test), n = family_split(decks, pilot)
    fit, rows = _observations(train_set)
    tune, devrows = _observations(dev)
    hold, testrows = _observations(test)
    points, scores = table_loop(fit, tune, hold, limit)
    palette, families, color_history = fit_colors(train_set, assets)
    assigned = [p for r in train_set for p in r["data"]]
    by_kind = {k: _targets([p for p in assigned if p["kind"] == k]) for k in LAYOUTS}
    scores["enabled"] = (
        scores["candidate"]["weighted_log_loss"] + 1e-4
        < scores["baseline"]["weighted_log_loss"]
        and scores["candidate"]["weighted_top1"] >= scores["baseline"]["weighted_top1"]
    )
    deployed = points if scores["enabled"] else [[0] * 5 for _ in range(3)]
    profile = {
        "format": "af-style-1",
        "pages": len(assigned),
        "decks": len(train_set),
        "assets": sum(v for k, v in families.items() if k != "pages"),
        "accent": palette[0],
        "points": preference(deployed, feedback or []),
    }
    metrics = {
        "version": 1,
        "layout_order": list(LAYOUTS),
        "distinct_families": n,
        "splits": {
            key: {
                "decks": len(ds),
                "pages": sum(len(q["data"]) for q in ds),
                "labelled": len(ps),
            }
            for key, ds, ps in (
                ("train", train_set, rows),
                ("validation", dev, devrows),
                ("test", test, testrows),
            )
        },
        "holdout_labels": dict(Counter(p["kind"] for p in testrows)),
        "fit": scores,
        "typography": {
            name: type_loop([train_set, dev, test], name, limit)
            for name in ("title_pt", "body_pt")
        },
        "points_before_feedback": points,
        "feedback_count": len(feedback or []),
        "targets": by_kind,
        "palette": palette,
        "color_observations": families,
        "color_loss": color_history,
        "optical": measure_assets(assets),
        "asset_detail": dict(
            Counter(a["data"]["family"] + "-" + a["data"]["detail"] for a in assets)
        ),
    }
    return profile, metrics


def _features(chars, kind):
    # Intentionally omit file, theme, font name, title tokens and target sizes.
    length = math.log1p(min(1200, chars)) / 7
    return [1.0, length, length * length, *[float(kind == k) for k in LAYOUTS]]


def _type_data(records, field):
    x, y, weights = [], [], []
    lo, hi = (16, 52) if field == "title_pt" else (10, 28)
    for deck in records:
        valid = [
            p
            for p in deck["data"]
            if p["kind"] in LAYOUTS
            and lo <= p[field] <= hi
            and 12 <= p["chars"] <= 1200
            and p["blocks"] >= 2
        ]
        for p in valid:
            x.append(_features(p["chars"], p["kind"]))
            y.append(p[field])
            weights.append(1 / math.sqrt(len(valid)))
    return np.asarray(x), np.asarray(y), np.asarray(weights)


def type_loop(groups, field, limit):
    """Robust iteratively reweighted ridge regression on explicit font sizes only."""
    fit, dev, test = (_type_data(r, field) for r in groups)
    if min(len(g[1]) for g in (fit, dev, test)) < 20:
        return {"available": False}
    x, y, w = fit
    factor = w.copy()

    def error(group, coef):
        inputs, actual, weights = group
        return float(np.average(abs(inputs @ coef - actual), weights=weights))

    const = np.zeros(x.shape[1])
    const[0] = np.median(y)
    best = const
    best_error = error(dev, const)
    history = []
    for i in range(limit):
        penalty = np.eye(x.shape[1]) * (1.0 if i == 0 else 0.25)
        penalty[0, 0] = 0
        work = x.T * factor
        coef = np.linalg.solve(work @ x + penalty, work @ y)
        val = error(dev, coef)
        accepted = val + 1e-4 < best_error
        if accepted:
            best_error, best = val, coef
        history.append(
            {"round": i + 1, "validation_mae": round(val, 5), "accepted": accepted}
        )
        factor = w * np.minimum(1, 2 / np.maximum(abs(x @ coef - y), 1e-5))
    before, after = error(test, const), error(test, best)
    return {
        "available": True,
        "train": len(y),
        "dev": len(dev[1]),
        "test": len(test[1]),
        "coefficients": best.round(8).tolist(),
        "history": history,
        "baseline_mae": round(before, 4),
        "candidate_mae": round(after, 4),
        "enabled": bool(after + 0.01 < before),
    }


def type_target(model, chars, kind):
    if not model.get("enabled"):
        return None
    weights = np.asarray(model["coefficients"], dtype=float)
    if weights.shape != (8,) or not np.isfinite(weights).all():
        raise ValueError("model weights")
    return float(weights @ np.array(_features(chars, kind)))
