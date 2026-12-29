"""Local replay of a completed contest. Requires PYTHONPATH=backend and Office.

python -m tools.slide_lab.contest_render ANSWERS NEW_FOLDER
Only the blind-*.html files are intended for reviewers. Match their exported
votes to private/NN/key.json with tools.slide_lab.duel. No votes are inferred.
"""

from __future__ import annotations

import argparse
import base64
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from . import duel, trials
from .catalog import atomic, digest, save
from .contest import batches, cases, collect, contract, score

# Labels are only for explicitly confirmed future blind reviews, not today's scores.
_CUES = {
    "inference": "architecture",
    "isolation": "architecture",
    "retrieval": "architecture",
    "upstream": "architecture",
    "incident": "service",
    "exception": "service",
    "approval": "acceptance",
    "tradeoff": "decision",
    "hosting": "decision",
    "choice": "decision",
    "target": "decision",
    "metrics": "decision",
}


def _brief(rows, ids):
    return {
        "pages": [
            {
                "page": i,
                "question": rows[k]["title"],
                "body": rows[k]["body"],
                "audience": rows[k]["audience"],
            }
            for i, k in enumerate(ids, 1)
        ]
    }


def _deck(rows, ids, choices):
    answers = [
        {"page": i, "title": rows[k]["title"], "layout": choices[k]}
        for i, k in enumerate(ids, 1)
    ]
    return duel.prepare(_brief(rows, ids), answers)


def _inspect(deck, where, name):
    from app.api.commercial_slides import Deck
    from app.services import commercial_slides_scene as scene

    deck = Deck.model_validate(deck).model_dump()
    trials._write(where, name, deck)
    checks = trials._batch(deck, lossless=True)
    for i, (page, check) in enumerate(zip(deck["slides"], checks, strict=True), 1):
        layout = page["layout"]
        key = scene.fields(page, i, len(checks))[1]
        office = check.stats
        fallback = layout != office["effectiveLayout"]
        recipe = office["effectiveLayout"] if fallback or not key else key[0]
        yield {
            "office": office,
            "layout": layout,
            "recipe": recipe,
            "optical": trials.audit(check),
            "fail": bool(office["blocked"] or office["collisions"] or fallback),
            "png": check.preview,
        }


def _save_ballots(rows, choices, checks, images, out):
    """Only differing, non-blocked layouts. No author information in the portable file."""
    template = Path(duel.__file__).with_suffix(".html").read_text(encoding="utf8")
    # All candidates have identical wording. Start in layout-only mode.
    template = template.replace(
        "const axes=cards.map(()=>'overall')", "const axes=cards.map(()=>'layout')"
    )
    n = 0
    pairs = []
    for first, second in (("basic", "guided"), ("guided", "reference")):
        arms = (first, second)
        ids = [
            k
            for k in rows
            if choices[first][k] != choices[second][k]
            and not any(checks[a][k]["fail"] for a in arms)
            and images[first][k] != images[second][k]
        ]
        for _, items in batches({k: None for k in ids}):
            n += 1
            decks = [_deck(rows, items, choices[a]) for a in arms]
            previews = [[images[a][k] for k in items] for a in arms]
            data, key = duel.pair(_brief(rows, items), decks, previews, previews)
            encoded = json.dumps(data, ensure_ascii=True, allow_nan=False).replace(
                "<", "\\u003c"
            )
            path = f"blind-{n:02}.html"
            private = out / "private" / f"{n:02}"
            save(private / "key.json", key)
            save(
                private / "cues.json",
                [_CUES.get(rows[k]["topic"], "general") for k in items],
            )
            pairs.append(
                {"file": path, "first": first, "second": second, "items": items}
            )
            atomic(out / path, template.replace("__DATA__", encoded))
    return pairs


def _summary(rows, checks):
    failures = [k for k, r in checks.items() if r["fail"]]
    return {
        "n": len(checks),
        "failed": failures,
        "office_blocked": sum(bool(r["office"]["blocked"]) for r in checks.values()),
        "fallback": sum(
            r["layout"] != r["office"]["effectiveLayout"] for r in checks.values()
        ),
        "collisions": sum(bool(r["office"]["collisions"]) for r in checks.values()),
        "office_flags": Counter(
            i for r in checks.values() for i in r["office"]["issues"]
        ),
        "pixel_flags": Counter(
            i for r in checks.values() for i in r["optical"]["issues"]
        ),
        "mean_office": round(mean(r["office"]["score"] for r in checks.values()), 3),
        "mean_pixels": round(mean(r["optical"]["score"] for r in checks.values()), 3),
        "reference_agreement": sum(
            r["layout"] == rows[k]["reference"] for k, r in checks.items()
        ),
        "scene_count": Counter(r["recipe"] for r in checks.values()),
        # Source intentionally gives dates in nonchronological order. Inspect this
        # route manually; do not silently count a flow as a false statement.
        "date_flow_review": [
            k
            for k, r in checks.items()
            if rows[k]["topic"] == "dates" and r["recipe"] == "journey"
        ],
    }


def _snapshot():
    from app.services import commercial_slides_dispatch as dispatch

    base = Path(dispatch.__file__).parent
    files = [
        base / f"commercial_slides_{name}.py"
        for name in ("dispatch", "illustrate", "scene", "pptx", "proof")
    ]
    files.extend(
        Path(__file__).with_name(f"{name}.py")
        for name in (
            "vision",
            "duel",
            "trials",
            "contest",
            "contest_cases",
            "contest_render",
        )
    )
    return {p.name: digest(p) for p in files}


def render(answers, out):
    from app.services import commercial_slides_dispatch as dispatch

    model = json.loads((answers / "contract.json").read_text())["model"]
    result = collect(answers, model)
    source = _snapshot()
    rows = cases()
    # Exploratory ablation: apply the native structure detector before model
    # preference. It never sees the Codex labels and is not a third API run.
    native = {k: dispatch.structure(row["body"]) for k, row in rows.items()}
    routed = {k: v or result["guided"][k] for k, v in native.items()}
    choices = {
        **result,
        "reference": {k: r["reference"] for k, r in rows.items()},
        "routed": routed,
    }
    out.mkdir(parents=True, mode=0o700)
    work = out / "private"
    work.mkdir(mode=0o700)
    checks = {arm: {} for arm in choices}
    images = {arm: {} for arm in choices}
    rendered = 0
    for number, ids in batches(rows):
        cache = {}
        for arm, layouts in choices.items():
            # Never compare different page positions: only reuse within this
            # batch when every page already exists at the identical folio.
            if not all((k, layouts[k]) in cache for k in ids):
                task = _deck(rows, ids, layouts)
                for k, record in zip(
                    ids, _inspect(task, work, f"{number + 1:02}-{arm}"), strict=True
                ):
                    cache[k, layouts[k]] = record
                    rendered += 1
            for k in ids:
                record = cache[k, layouts[k]]
                checks[arm][k] = {j: v for j, v in record.items() if j != "png"}
                images[arm][k] = record["png"]
        print(f"batch {number + 1}, rendered {rendered}", flush=True)
    if source != _snapshot():
        raise ValueError("renderer changed during the experiment")
    for k in rows:
        if len({arm[k] for arm in choices.values()}) > 1:
            for arm in choices:
                png = base64.b64decode(images[arm][k].split(",", 1)[1], validate=True)
                (work / f"{k}-{arm}.png").write_bytes(png)
    pairs = _save_ballots(rows, choices, checks, images, out)
    unique = sum(len({arm[k] for arm in choices.values()}) for k in rows)
    report = {
        "contract": contract(model),
        "source": source,
        "physical_render_count": rendered,
        "unique_task_layouts": unique,
        "agreement": score(result),
        "ballots": pairs,
        "routed_overrides": [k for k, v in routed.items() if v != result["guided"][k]],
        "native_matches": sum(v is not None for v in native.values()),
        "checks": {name: _summary(rows, arm) for name, arm in checks.items()},
    }
    save(work / "pages.json", checks)
    save(work / "cases.json", rows)
    save(out / "results.json", report)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("answers", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    report = render(args.answers, args.out)
    print(json.dumps(report["checks"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
