"""Offline render -> contest -> targeted repair -> independent re-render.

Run with the backend on PYTHONPATH. The draft and all media belong in a
private local work area. Never train from the outcome of this program.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
from copy import deepcopy
from pathlib import Path
from statistics import median

from .catalog import save
from .decision import Scope, fit, recall, vector
from .trials import _batch, _read, _write, audit, protected


def _arrange(page, layout, focus=False):
    draft = {**page, "layout": layout}
    draft.pop("treatment", None)
    if focus:
        draft["treatment"] = "focus"
    return draft


def routes(page):
    """Allow visual alternatives. Reserve semantic repair for the second pass."""
    from app.services import commercial_slides_dispatch as dispatch
    from app.services import commercial_slides_scene as scene

    if protected(page) or len(page["body"]) < 2:
        return [page], None
    rows = [v.strip() for v in page["body"] if v.strip()]
    target = dispatch.structure(rows)
    if not target:
        for name in ("journey", "layers", "evidence"):
            _, profile = scene.fields(_arrange(page, name), 1, 1)
            if profile and profile[0] in {
                "retrieval",
                "retrievalUp",
                "gate",
                "cycle",
                "timeline",
                "dates",
                "peers",
                "blueprint",
            }:
                target = name
                break
    # A sequence/layout must not turn a known architecture, exception or
    # unordered set of dates into a different relationship.
    _, kind = scene.fields(_arrange(page, target), 1, 1) if target else ({}, None)
    options = [page]
    if kind and kind[0] in {"exceptionRow", "returnBranch"}:
        alt = _arrange(page, "journey", not bool(page.get("treatment")))
        if alt not in options:
            options.append(alt)
    for candidate in (
        _arrange(page, "evidence", True),
        _arrange(page, "brief"),
        _arrange(page, "evidence"),
    ):
        if candidate not in options:
            options.append(candidate)
        if len(options) == 3:
            break
    return options, target


def _pixels(proof):
    return base64.b64decode(proof.preview.split(",", 1)[1], validate=True)


def _risk(page, proof, target):
    from app.services import commercial_slides_scene as scene

    stats = proof.stats
    reasons = []
    if (
        stats["blocked"]
        or stats["collisions"]
        or stats["effectiveLayout"] != page["layout"]
    ):
        reasons.append("office")
    if not protected(page) and target:
        _, key = scene.fields(_arrange(page, target), 1, 1)
        strict = key and key[0] in (
            "returnBranch",
            "exceptionRow",
            "timeline",
            "datePairs",
            "dates",
            "planes",
            "peers",
        )
        if (
            strict
            and (
                target != page["layout"]
                or (target == "evidence" and page.get("treatment"))
            )
        ) or (target != page["layout"] and page["layout"] in ("journey", "layers")):
            reasons.append("relation")
    return reasons


def _grade(page, proof, target, model):
    visual = audit(proof)
    issues = _risk(page, proof, target)
    if "empty" in visual["issues"]:
        issues.append("empty")
    score = 0.55 * proof.stats["score"] + 0.45 * visual["score"]
    # Let personal preferences break a near tie only. Do not override hard gates.
    preference = 0 if model is None else float(model @ vector(_pixels(proof))) * 4
    return {
        "layout": page["layout"],
        "treatment": page.get("treatment", "auto"),
        "office": proof.stats["score"],
        "optical": visual["score"],
        "heavy": visual.get("metrics", {}).get("occupied_fraction", 0) > 0.36,
        "flags": sorted(proof.flags),
        "visual": visual["issues"],
        "rejected": issues,
        "preference": round(preference, 5),
        "quality": round(score, 3),
    }


def rank(grades, compare=None):
    valid = [i for i, g in enumerate(grades) if not g["rejected"]]
    if not valid:
        raise ValueError("no safe alternative; manual review required")
    anchor = max(grades[i]["quality"] for i in valid)
    valid = [i for i in valid if grades[i]["quality"] >= anchor - 4]
    reference = median(grades[i]["preference"] for i in valid)
    for i in valid:
        g = grades[i]
        g["score"] = g["quality"] + 2 * math.tanh(g["preference"] - reference)
    valid.sort(key=lambda i: -grades[i]["score"])
    opinion = None
    if compare and len(valid) > 1:
        a, b = valid[:2]
        r = compare(a, b)
        opinion = {k: r.get(k) for k in ("choice", "status", "issues", "axes")}
        opinion.update(left=a, right=b)
        if r.get("status") == "ok" and r.get("choice") in ("left", "right"):
            index = a if r["choice"] == "left" else b
            grades[index]["score"] += 0.65
            valid.sort(key=lambda i: -grades[i]["score"])
    # Do not disturb an already safe authored design for a rounding-level
    # score difference. This is deliberately independent of candidate order.
    for i in valid:
        if (
            grades[i].get("round") == "draft"
            and grades[valid[0]]["score"] - grades[i]["score"] < 0.35
        ):
            return i, opinion
    return valid[0], opinion


def interrupt_repetition(trace):
    from .rhythm import apply

    yield from apply(trace)


def run(
    source,
    out,
    *,
    root=None,
    scope=None,
    transfer=False,
    cues=None,
    judge=None,
    review_pages=(),
    panel_key=None,
):
    from app.api.commercial_slides import Deck
    from app.services import commercial_slides_scene as scene

    if bool(root) != bool(scope):
        raise ValueError("explicit private root and scope required")
    deck = Deck.model_validate(source).model_dump()
    slides = deck["slides"]
    if cues is None:
        cues = ["general"] * len(slides)
    if len(cues) != len(slides):
        raise ValueError("one cue per page")
    history = recall(root, scope, transfer=transfer) if root else []
    calibrated = None
    panel_count = 0
    if panel_key is not None:
        from .panel_eval import calibration

        if not root or not scope or transfer:
            raise ValueError("explicit private calibration scope, no transfer")
        calibrated, panel_count = calibration(
            _read(panel_key, 4 * 1024**2), root, owner=scope.owner, space=scope.space
        )
    options, targets = zip(*(routes(p) for p in slides), strict=True)
    out = Path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / "proofs").mkdir(mode=0o700)
    reports = [[] for _ in slides]
    grades = [[] for _ in slides]
    models = [
        fit(history, cue=cue) if history and cue is not None else None for cue in cues
    ]

    if calibrated is not None:
        # Existing project feedback takes precedence. Keep the contribution
        # bounded by rank() and preserve per-page opt-outs.
        models = [
            (calibrated / 4 if model is None and cue is not None else model)
            for cue, model in zip(cues, models, strict=True)
        ]

    def render_round(indices, tag):
        current = {
            **deck,
            "slides": [
                options[i][n if n is not None else 0] for i, n in enumerate(indices)
            ],
        }
        proofs = _batch(current, lossless=True)
        for i, (n, proof) in enumerate(zip(indices, proofs, strict=True)):
            if n is None:
                continue
            page = options[i][n]
            grade = _grade(page, proof, targets[i], models[i])
            _, route = (
                scene.fields(page, i + 1, len(slides))
                if page["layout"] in scene.LAYOUTS
                else ({}, None)
            )
            grade["scene"] = route[0] if route else page["layout"]
            grade["round"] = tag
            grade["proof"] = f"proofs/{i + 1}-{n}.png"
            (out / grade["proof"]).write_bytes(_pixels(proof))
            reports[i].append(proof)
            grades[i].append(grade)

    n = max(map(len, options))
    for j in range(n):
        render_round(
            [j if j < len(o) else None for o in options],
            "draft" if j == 0 else "alternative",
        )
    repair = []
    for i, group in enumerate(options):
        target = targets[i]
        proposal = None
        if target:
            proposal = _arrange(slides[i], target)
        elif not protected(slides[i]) and (
            grades[i][0]["rejected"] or grades[i][0]["visual"] or grades[i][0]["flags"]
        ):
            proposal = _arrange(slides[i], "evidence")
        if proposal and proposal not in group:
            repair.append(len(group))
            group.append(proposal)
        else:
            repair.append(None)
    if any(v is not None for v in repair):
        render_round(repair, "repair")
    result = deepcopy(deck)
    trace = []
    for i, group in enumerate(options):
        target = targets[i]

        def compare(a, b, index=i):
            return judge(*(_pixels(reports[index][j]) for j in (a, b)))

        for g in grades[i]:
            if g["layout"] == target and g["treatment"] == "auto":
                g["quality"] += 0.25
        choice, opinion = rank(
            grades[i], compare if judge and i + 1 in review_pages else None
        )
        winner = group[choice]
        result["slides"][i] = winner
        _, key = (
            scene.fields(winner, i + 1, len(slides))
            if winner["layout"] in scene.LAYOUTS
            else ({}, None)
        )
        trace.append(
            {
                "page": i + 1,
                "target": target,
                "scene": key[0] if key else winner["layout"],
                "selected": choice,
                "alternatives": grades[i],
                "judge": opinion,
                "protected": bool(protected(slides[i])),
            }
        )
    for i in interrupt_repetition(trace):
        result["slides"][i] = options[i][trace[i]["selected"]]
    # No silently changed page content, order, notes, or brand. No partial
    # delivery if the assembled result falls back or fails independent proof.
    final = _batch(result, lossless=True)
    for i, (p, r, t) in enumerate(zip(result["slides"], final, trace, strict=True)):
        if any(
            p.get(k) != slides[i].get(k)
            for k in p.keys() | slides[i].keys()
            if k not in ("layout", "treatment")
        ):
            raise ValueError("content drift")
        if t["protected"] and p != slides[i]:
            raise ValueError("protected slide changed")
        grade = _grade(p, r, targets[i], None)
        expected = t["alternatives"][t["selected"]]
        if (
            grade["rejected"]
            or grade["office"] < expected["office"]
            or grade["optical"] + 2 < expected["optical"]
        ):
            raise ValueError("final proof differs")
        (out / f"page-{i + 1}.png").write_bytes(_pixels(r))
    save(
        out / "trace.json",
        {
            "personal_pairs": len(history),
            "panel_training": panel_count if not history else 0,
            "pages": trace,
            "accepted_by_user": False,
        },
    )
    _write(out, "candidate", result)
    save(out / "candidate.json", result)
    from .choiceboard import board

    board(out)
    return result, trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--private", type=Path)
    p.add_argument("--context", type=Path)
    p.add_argument(
        "--panel-key",
        type=Path,
        help="Opt-in synthetic-panel calibration for near ties",
    )
    p.add_argument("--cross-project", action="store_true")
    p.add_argument("--local-llama-port", type=int)
    p.add_argument("--model", default="qwen4")
    p.add_argument("--review-page", type=int, action="append", default=[])
    a = p.parse_args()
    cfg = _read(a.context, 8192) if a.context else {}
    judge = None
    if a.local_llama_port:
        from functools import partial

        from .judge import judge_pair

        judge = partial(
            judge_pair,
            port=a.local_llama_port,
            backend="llamacpp",
            model=a.model,
            timeout=120,
        )
    _, trace = run(
        _read(a.source, 70000000),
        a.output,
        root=a.private,
        scope=Scope(**cfg["scope"]) if cfg else None,
        transfer=a.cross_project,
        cues=cfg.get("cues"),
        judge=judge,
        review_pages=a.review_page,
        panel_key=a.panel_key,
    )
    print(
        json.dumps(
            {
                "pages": len(trace),
                "variants": sum(len(t["alternatives"]) for t in trace),
            }
        )
    )


if __name__ == "__main__":
    main()
