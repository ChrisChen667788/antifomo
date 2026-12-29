"""Opt-in offline analysis of one fictional panel; never train across real clients."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from .catalog import save
from .decision import vector
from .judge_dino import fit_deltas, fit_pair_ranker
from .panel import FORMAT, _current, counts, images, scope_for, validated, verify
from .panel_render import briefs
from .personal import library
from .trials import _read


def _features(public, row, cache, encoder=None):
    result = []
    for data, key in zip(images(public, row), row["images"], strict=True):
        if cache is None:
            result.append(np.asarray(vector(data)))
            continue
        # Cache is selected by an operator, not by an uploaded ballot.
        path = cache / (key + ".npy")
        if path.is_symlink():
            raise ValueError("feature path")
        if not path.exists() and encoder is not None:
            np.save(path, encoder.encode(data), allow_pickle=False)
        if not path.is_file() or path.stat().st_size > 100_000:
            raise ValueError("missing feature")
        feature = np.load(path, allow_pickle=False)
        if (
            feature.shape != (2304,)
            or not np.isfinite(feature).all()
            or not np.isclose(np.linalg.norm(feature), 1, atol=1e-4)
        ):
            raise ValueError("invalid DINOv2 base feature")
        result.append(feature)
    return result


def _register(session, root, owner, space):
    rows = verify(session)
    # Only these specific synthetic briefs are allowed to enter the pooled test.
    authored = {r["id"]: r for r in briefs()}
    if len({r["id"] for r in rows}) != len(rows) or any(
        r["id"] not in authored or any(r[k] != v for k, v in authored[r["id"]].items())
        for r in rows
    ):
        raise ValueError("expected authored fictional panel")
    with library(root, owner, space, "review") as folder:
        path = folder / ("panel-" + session["batch"] + ".json")
        if path.with_suffix(".pending").exists():
            raise ValueError("resume pending import before evaluation")
        register = _read(path, 1024**2) if path.exists() else {}
    return rows, register


def calibration(session, root, *, owner, space):
    """Rebuild on demand from this operator's still-authorized training events.

    Neither test choices nor real client documents are model inputs. A stale or
    revoked event disables calibration rather than reusing a checkpoint.
    """
    rows, register = _register(session, root, owner, space)
    deltas = []
    topics = set()
    for r in rows:
        if r["partition"] != "train" or r["q"] not in register:
            continue
        record = register[r["q"]]
        v = record["vote"]
        if v["choice"] not in ("A", "B"):
            continue
        pair = [key[:32] for key in r["images"]]
        event = _current(root, scope_for(owner, space, r), r["family"], pair)
        if (
            v["q"] != r["q"]
            or not event
            or event["withdraw"]
            or event["final"]
            or event["id"] != record["event"]
            or event["selected"] != pair[int(v["choice"] == "B")]
        ):
            raise ValueError("stale calibration")
        topics.add(r["family"])
        deltas.append(event["delta"])
    if len(topics) < 2:
        raise ValueError("insufficient confirmed training choices")
    return fit_deltas(deltas), len(deltas)


def _examples(session, public, root, owner, space, cache, encoder):
    from .panel import separate

    separate(public, root)
    rows, register = _register(session, root, owner, space)
    examples = []
    if register:
        validated(
            session,
            {
                "format": FORMAT,
                "batch": session["batch"],
                "confirmed": True,
                "votes": [v["vote"] for v in register.values()],
            },
        )
    seen = set()
    for row in rows:
        q = row["q"]
        if q not in register:
            continue
        record = register[q]
        v = record["vote"]
        if q != v["q"]:
            raise ValueError("invalid register")
        if v["choice"] not in ("A", "B"):
            continue
        n = int(v["choice"] == "B")
        if row["partition"] == "train":
            scope = scope_for(owner, space, row)
            pair = [key[:32] for key in row["images"]]
            current = _current(root, scope, row["family"], pair)
            if (
                not current
                or current["withdraw"]
                or current["id"] != record["event"]
                or current["selected"] != pair[n]
                or current["reason"] != sorted(v["reasons"])
            ):
                raise ValueError("stale journal; recheck consent")
        elif record["event"]:
            raise ValueError("holdout must stay out of the journal")
        if seen.intersection(row["images"]):
            raise ValueError("overlapping render")
        seen.update(row["images"])
        pair = _features(public, row, cache, encoder)
        examples.append((row, n, pair[n], pair[1 - n]))
    if len(examples) != counts(session, register)["decisive"]:
        raise ValueError("unmatched record")
    return register, examples


def score(examples):
    """Prediction is antisymmetric. Never fit a position or outcome intercept."""
    train = [item for item in examples if item[0]["partition"] == "train"]
    test = [item for item in examples if item[0]["partition"] != "train"]
    result = {"training": len(train), "test": len(test), "enabled_in_production": False}
    if len(train) < 2 or len({r["family"] for r, *_ in train}) < 2 or not test:
        return {**result, "status": "insufficient_choices"}
    # Aggregate predictor and a shrinkage alternative. No per-client identifiers
    # in features. An unseen context backs off to the shared visual effect.
    groups = ("audience", "industry")
    levels = [(k, v) for k in groups for v in sorted({r[k] for r, *_ in train})]

    def interaction(row, x):
        return np.concatenate(
            [x, *[0.65 * x if row[k] == v else np.zeros_like(x) for k, v in levels]]
        )

    pooled = fit_pair_ranker([(a, b) for _, _, a, b in train])
    adapted = fit_pair_ranker(
        [(interaction(r, a), interaction(r, b)) for r, _, a, b in train]
    )

    def tally(rows):
        outcomes = Counter()
        for r, n, a, b in rows:
            outcomes["first_position"] += int(n == 0)
            outcomes["first_recipe"] += int(n == r["left"])
            for key, value in (
                ("shared", pooled(a, b)),
                ("context", adapted(interaction(r, a), interaction(r, b))),
            ):
                outcomes[key + "_hit"] += int(value > 1e-8)
                outcomes[key + "_abstain"] += int(abs(value) <= 1e-8)
        return {"n": len(rows), **outcomes}

    return {
        **result,
        "status": "descriptive_only",
        "scores": tally(test),
        "splits": {
            k: tally([item for item in test if item[0]["partition"] == k])
            for k in ("both", "client", "topic")
        },
        "axes": {
            k: tally([item for item in test if item[0]["axis"] == k])
            for k in sorted({r["axis"] for r, *_ in test})
        },
        "position": {
            letter: tally([item for item in test if item[1] == i])
            for i, letter in enumerate("AB")
        },
        "audiences": {
            k: tally([item for item in test if item[0]["audience"] == k])
            for k in sorted({r["audience"] for r, *_ in test})
        },
    }


def evaluate(session, public, root, *, owner, space, cache=None, encoder=None):
    register, examples = _examples(session, public, root, owner, space, cache, encoder)
    return {
        "synthetic_briefs": True,
        "encoder": "dinov2-base" if cache else "visual17",
        "coverage": counts(session, register),
        **score(examples),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key", type=Path)
    p.add_argument("public", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--owner", required=True)
    p.add_argument("--space", required=True)
    p.add_argument("--cache", type=Path)
    p.add_argument("--weights", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    from .panel import separate

    separate(
        args.public, *[x for x in (args.key, args.cache, args.out, args.root) if x]
    )
    encoder = None
    if args.weights:
        from .judge_dino import SlideEncoder

        if not args.cache:
            p.error("local weights require a private cache directory")
        encoder = SlideEncoder(args.weights)
        args.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    output = evaluate(
        _read(args.key, 4 * 1024**2),
        args.public,
        args.root,
        owner=args.owner,
        space=args.space,
        cache=args.cache,
        encoder=encoder,
    )
    if args.out:
        save(args.out, output)
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
