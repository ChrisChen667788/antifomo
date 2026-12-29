"""Generate and proof native PPTX candidates without uploading prompts or source assets."""

from __future__ import annotations

import base64
import json
import math
import re
import sys
import time
from copy import deepcopy
from pathlib import Path

from pptx.util import Pt

from .badges import illustrate
from .catalog import save
from .model import LAYOUTS, bucket, contrast, type_target
from .review import review, valid_profile


def brand(accent):
    if not re.fullmatch("[0-9A-F]{6}", accent) or contrast(accent) < 4.5:
        raise ValueError("invalid accent")
    return {
        "paper": "FFFFFF",
        "ink": "132C43",
        "accent": accent,
        "heading": "Noto Sans CJK SC",
        "body": "Noto Sans CJK SC",
        "headingLatin": "Liberation Sans",
        "bodyLatin": "Liberation Sans",
        "logo": None,
    }


def protected(page):
    return (
        page["locked"]
        or page["image"]
        or page.get("chart")
        or page["layout"] not in LAYOUTS
    )


def bin_for(page):
    return bucket(sum(len(v.strip()) for v in page["body"]))


def _sizes(page, models):
    total = sum(len(v.strip()) for v in [page["title"], *page["body"]])
    return {
        key: type_target(model, total, page["layout"]) for key, model in models.items()
    }


def _ragged_columns(slide):
    """Recover unused space only in our known native scenes with short labels."""
    labels = [s for s in slide.shapes if s.name == "af:item-label"]
    copies = [s for s in slide.shapes if s.name == "af:item-copy"]
    if len(labels) != len(copies):
        return
    if len(labels) == 3 and all(
        abs(a.left.pt - 407) < 0.1
        and abs(b.left.pt - 590) < 0.1
        and 0 < len(a.text.strip()) <= 4
        for a, b in zip(labels, copies, strict=True)
    ):
        for a, b in zip(labels, copies, strict=True):
            a.width = Pt(84)
            b.left, b.width = Pt(504), Pt(420)
    if (
        len(copies) == 4
        and any(s.name == "af:event-date" for s in slide.shapes)
        and abs(copies[-1].left.pt - 250) < 0.1
    ):
        copies[-1].left, copies[-1].width = Pt(269), Pt(638)


def typesetter(models, exclude=(), *, optical=None, accent=None):
    """Bound shifts to 2 pt. No extrapolation to tiny text, standalone labels or complex objects."""

    def adjust(book, pages):
        for n, (slide, page) in enumerate(zip(book.slides, pages, strict=True)):
            if n in exclude or protected(page):
                continue
            if optical and accent:
                illustrate(slide, page, optical, accent)
            targets = _sizes(page, models)
            if targets.get("body_pt") is not None:
                _ragged_columns(slide)
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                if shape.name == "af:body" and page["layout"] in (
                    "evidence",
                    "compare",
                    "layers",
                    "journey",
                ):
                    # A decision strip and lead are not regular body copy.
                    continue
                is_title = shape.name == "af:title"
                if not is_title and shape.name not in (
                    "af:item-copy",
                    "af:item-tail",
                    "af:body",
                ):
                    continue
                target = targets["title_pt" if is_title else "body_pt"]
                if target is None:
                    continue
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        if not run.font.size or not run.text.strip():
                            continue
                        current = run.font.size.pt
                        low, high = (26, 36) if is_title else (15, 21)
                        # Do not shrink notes or already small body text.
                        if not low - 2 <= current <= high + 2:
                            continue
                        goal = max(low, min(high, target))
                        # Projected copy under a label should never be made
                        # smaller just to imitate a denser printed template.
                        if shape.name in ("af:item-copy", "af:item-tail"):
                            goal = max(goal, current)
                        new = max(current - 2, min(current + 2, goal))
                        run.font.size = Pt(round(new * 2) / 2)

    return adjust


def alternatives(page, scene):
    if protected(page):
        return [page["layout"]], None
    rows = [v.strip() for v in page["body"] if v.strip()]
    if len(rows) < 2:
        return [page["layout"]], None
    # Only propose a process/architecture if the text has an explicit relationship.
    specific = None
    for name in ("layers", "journey", "evidence"):
        _, kind = scene.fields({**page, "layout": name}, 1, 1)
        if kind and kind[0] in {
            "retrieval",
            "retrievalUp",
            "cycle",
            "returnBranch",
            "gate",
            "timeline",
        }:
            specific = name
            break
    picks = [page["layout"]]
    if specific:
        picks.append(specific)
    if re.search(r"对比|比较|差异|versus|\bvs\b", page["title"], re.IGNORECASE):
        picks.append("compare")
    picks += ["evidence", "brief"]
    # No manufactured comparison or invented causality just to make three options.
    return list(dict.fromkeys(picks))[:3], specific


def choose(page, candidates, specific, style, reports):
    if protected(page):
        return 0
    corrections = style["points"][bin_for(page)]
    merits = []
    for i, (layout, r) in enumerate(zip(candidates, reports, strict=True)):
        m = r.stats
        if m["blocked"] or m["effectiveLayout"] != layout or m["collisions"]:
            merits.append(-math.inf)
            continue
        bonus = 22 if layout == specific else 0
        if layout == page["layout"]:
            bonus += 5
        if layout == "evidence" and any("｜" in t for t in page["body"]):
            bonus += 6
        if (
            specific is None
            and layout == "compare"
            and re.search(r"对比|比较|差异|versus", page["title"], re.IGNORECASE)
        ):
            bonus += 12
        merits.append(m["score"] + bonus + corrections[LAYOUTS.index(layout)])
    return max(range(len(merits)), key=merits.__getitem__)


def _read(path, max_bytes):
    if path.stat().st_size > max_bytes or not path.is_file() or path.is_symlink():
        raise ValueError("input size or file")
    return json.loads(path.read_text(encoding="utf-8"))


def _batch(deck, adjust=None, *, lossless=False):
    from app.services import commercial_slides_proof as proof

    return proof._render(
        deck,
        proof._tools(),
        time.monotonic() + 65,
        False,
        format_trial=adjust,
        lossless=lossless,
    )


def _write(out, name, deck, adjust=None):
    from app.services import commercial_slides_pptx as office

    data = office.export_pptx(deck, _format_trial=adjust)
    rebuilt = office.import_pptx(data)
    if rebuilt["slides"] != deck["slides"] or rebuilt.get("brand") != deck.get("brand"):
        raise ValueError("round-trip differs")
    (out / (name + ".pptx")).write_bytes(data)


def audit(render):
    from .vision import inspect_image

    prefix, _, payload = render.preview.partition(",")
    if prefix not in ("data:image/jpeg;base64", "data:image/png;base64"):
        raise ValueError("invalid local preview")
    return inspect_image(base64.b64decode(payload, validate=True))


def deteriorated(prior, proposal):
    if prior is None:
        return False
    return (
        bool(set(proposal["issues"]) - set(prior["issues"]))
        or proposal["score"] + 2 < prior["score"]
    )


def compete(source, fit, out, apply_style=False, *, inspect=False, material=None):
    """Local command, not a network endpoint. Caller must opt in to a palette change."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.api.commercial_slides import Deck
    from app.services import commercial_slides_scene as scene

    deck = Deck.model_validate(_read(source, 14_100_000)).model_dump()
    data = _read(fit / "metrics.json", 262144)
    style = _read(fit / "style.json", 16384)
    models = data["typography"]
    if not valid_profile(style):
        raise ValueError("invalid style")
    if out.exists():
        raise ValueError("select a new output directory")
    out.mkdir(mode=0o700, parents=True)
    optics = data.get("optical")
    if material is not None:
        if (
            not apply_style
            or not optics
            or deck.get("brand")
            or any(p["locked"] for p in deck["slides"])
        ):
            raise ValueError("material requires unbranded, unlocked optical palette")
        profile = _read(material, 16384)
        from .material import valid_material

        if not valid_material(profile):
            raise ValueError("invalid material")
        optics = {**optics, "material": profile}
    original = _batch(deck, lossless=inspect)
    visual_before = [audit(p) if inspect else None for p in original]
    working = deepcopy(deck)
    if (
        apply_style
        and not deck.get("brand")
        and not any(p["locked"] for p in deck["slides"])
    ):
        working["brand"] = brand(style["accent"])
    options = [alternatives(p, scene) for p in working["slides"]]
    # Render each proposal at its true page number. Do not use single-slide proxies.
    variants = []
    adjustable = not deck.get("brand")

    def format_for(exclude=()):
        if not adjustable:
            return None
        return typesetter(
            models,
            exclude,
            optical=optics,
            accent=(working.get("brand") or {}).get("accent"),
        )

    for k in range(max(len(t[0]) for t in options)):
        slides = [
            {**p, "layout": choices[min(k, len(choices) - 1)]}
            for p, (choices, _) in zip(working["slides"], options, strict=True)
        ]
        variants.append(
            _batch(
                {**working, "slides": slides},
                format_for(),
                lossless=inspect,
            )
        )
    result = deepcopy(working)
    trace = []
    pairs = []
    rejected = set()
    for i, ((choices, specific), p) in enumerate(
        zip(options, working["slides"], strict=True)
    ):
        trials = [render[i] for render in variants[: len(choices)]]
        visual = [audit(r) if inspect else None for r in trials]
        allowed = [
            j
            for j, r in enumerate(trials)
            if (
                not r.stats["blocked"]
                and not r.stats["collisions"]
                and r.stats["effectiveLayout"] == choices[j]
                and r.flags <= original[i].flags
                and r.stats["score"] >= original[i].stats["score"]
                and not deteriorated(visual_before[i], visual[j])
            )
        ]
        selected = choose(p, choices, specific, style, trials)
        if inspect and allowed and selected not in allowed:
            slot = choose(
                p,
                [choices[j] for j in allowed],
                specific,
                style,
                [trials[j] for j in allowed],
            )
            selected = allowed[slot]
        choice = trials[selected]
        eligible = [
            j
            for j, r in enumerate(trials)
            if not r.stats["blocked"] and r.stats["effectiveLayout"] == choices[j]
        ]
        if inspect:
            eligible = allowed
        alternate = next((j for j in eligible if j != selected), None)
        pairs.append(
            ((choices[selected], choice), (choices[alternate], trials[alternate]))
            if alternate is not None and selected in eligible
            else None
        )
        if (
            selected not in allowed
            or choice.stats["blocked"]
            or not choice.flags <= original[i].flags
            or choice.stats["score"] < original[i].stats["score"]
        ):
            rejected.add(i)
        else:
            result["slides"][i]["layout"] = choices[selected]
        trace.append(
            {
                "page": i + 1,
                "bin": bin_for(p),
                "before": p["layout"],
                "semantic": specific,
                **(
                    {
                        "visual_original": visual_before[i],
                        "visual_trials": dict(zip(choices, visual, strict=True)),
                    }
                    if inspect
                    else {}
                ),
                "trials": dict(zip(choices, [r.stats for r in trials], strict=True)),
            }
        )
    formatter = format_for(rejected)
    final = _batch(result, formatter, lossless=inspect)
    visual_final = [audit(p) if inspect else None for p in final]
    rollback = any(
        deteriorated(a, b) for a, b in zip(visual_before, visual_final, strict=True)
    ) or any(
        r.stats["blocked"]
        or not r.flags <= old.flags
        or r.stats["score"] < old.stats["score"]
        for r, old in zip(final, original, strict=True)
    )
    if rollback:
        result, final, formatter = deck, original, None
    for i, item in enumerate(trace):
        if inspect:
            item["visual_final"] = visual_before[i] if rollback else visual_final[i]
        item.update(
            selected=result["slides"][i]["layout"],
            original=original[i].stats,
            final=final[i].stats,
            kept_original=i in rejected or rollback,
        )
    _write(out, "before", deck)
    _write(out, "after", result, formatter)
    save(out / "after.json", result)
    report = {
        "visual_check": inspect,
        "material_profile_requested": material is not None,
        "brand_applied": deck.get("brand") != result.get("brand"),
        "fonts": final[0].fonts,
        "rollback": rollback,
        "pages": trace,
    }
    report["review_pairs"] = review(out, style, trace, pairs)
    save(out / "trial.json", report)
    return report
