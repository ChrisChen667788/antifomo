"""Cross-master held-out preference comparison. This CLI never trains."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from .catalog import atomic, save
from .field_deck_proof import render
from .field_source import ROLES
from .field_trial import FORMAT, _model_frames, _predict, merge
from .panel import _identity, _png, images
from .panel_render import digest
from .studio_cases import cases
from .studio_masters import HOUSES, build, choose
from .trials import _read


def _screen(rows, batch):
    obj = {
        "batch": batch,
        "items": [
            {
                "q": r["q"],
                "domain": HOUSES[r["house"]].name,
                "role": ROLES[r["role"]],
                "context": "同文案两稿，请按汇报对象选用",
            }
            for r in rows
        ],
    }
    template = Path(__file__).with_name("panel.html").read_text()
    if template.count("__PANEL__") != 1 or "全部为虚构演练" not in template:
        raise ValueError("review template first")
    return (
        template.replace("演示稿盲选", "跨母版选稿")
        .replace(
            "全部为虚构演练，部分题目预留给独立检验。",
            "品牌与情境均为虚构。全批仅用于独立检验。",
        )
        .replace("af-panel-v1", FORMAT)
        .replace("af-panel-", "af-masters-")
        .replace(
            "__PANEL__", json.dumps(obj, ensure_ascii=True).replace("<", "\\u003c")
        )
    )


def _plan(rng):
    # Balance left/right exactly within each job and axis, and within each master.
    result = []
    names = list(HOUSES)
    for page in range(3):
        rng.shuffle(names)
        for n, name in enumerate(names):
            result.extend([(name, page, n % 2), (name, page + 3, 1 - n % 2)])
    rng.shuffle(result)
    return result


def _collect(folder, plan, checkpoint, *, write=False):
    rows = []
    seen = set()
    for i, (name, n, left) in enumerate(plan, 1):
        q = f"Q{i:03d}"
        row = cases(name)[n]
        faces = [folder / name / str(v) for v in (left, 1 - left)]
        hi = [_png(p / f"page-{n + 1}.png") for p in faces]
        lo = [_png(p / f"model-{n + 1}.png") for p in faces]
        for label, png in zip("AB", hi, strict=True):
            if digest(png) in seen:
                raise ValueError("duplicate page")
            seen.add(digest(png))
            if write:
                (folder / "blind" / "assets" / f"{q}-{label}.png").write_bytes(png)
        axis = row["axis"]
        fixed = choose(axis, "FFFFFF")
        adaptive = choose(axis, HOUSES[name].background)
        rows.append(
            {
                "q": q,
                "axis": axis,
                "house": name,
                "index": n,
                "role": row["role"],
                "left": left,
                "images": list(map(digest, hi)),
                "model_images": list(map(digest, lo)),
                "body": _identity(row),
                "baseline": _predict(lo, checkpoint["weights"]),
                "fixed": "AB"[fixed ^ left],
                "adaptive": "AB"[adaptive ^ left],
            }
        )
    return rows


def _check_sources(folder):
    for name in HOUSES:
        for variant in (0, 1):
            sub = folder / name / str(variant)
            report = _read(sub / "proof.json", 100000)
            if not report["passed"] or len(report["pages"]) != len(cases(name)):
                raise ValueError("unverified deck")
            for ext in ("pdf", "pptx"):
                if report[f"{ext}_sha256"] != digest(
                    (sub / f"test.{ext}").read_bytes()
                ):
                    raise ValueError("changed office source")


def seal(folder, weights):
    if any((folder / x).exists() for x in ("blind", "session.json", "frozen.json")):
        raise ValueError("new trial folder required")
    _check_sources(folder)
    (folder / "blind" / "assets").mkdir(parents=True)
    checkpoint = {"weights": weights}
    save(folder / "frozen.json", checkpoint)
    rows = _collect(folder, _plan(random.SystemRandom()), checkpoint, write=True)
    session = {
        "rows": rows,
        "checkpoint": _identity(checkpoint),
        "experiment": "studio-masters-v1",
    }
    batch = _identity(session)
    save(folder / "session.json", dict(**session, batch=batch))
    atomic(folder / "blind" / "index.html", _screen(rows, batch))
    return batch


def verify(folder):
    _check_sources(folder)
    obj = _read(folder / "session.json", 100000)
    batch = obj.pop("batch")
    if batch != _identity(obj) or obj["experiment"] != "studio-masters-v1":
        raise ValueError("batch mismatch")
    rows = obj["rows"]
    if (folder / "blind" / "index.html").read_text() != _screen(rows, batch):
        raise ValueError("screen mismatch")
    frozen = _read(folder / "frozen.json", 4096)
    plan = [(r["house"], r["index"], r["left"]) for r in rows]
    expected = {(house, i) for house in HOUSES for i in range(len(cases(house)))}
    if (
        len(plan) != len(expected)
        or {(h, i) for h, i, _ in plan} != expected
        or any(type(side) is not int or side not in (0, 1) for _, _, side in plan)
    ):
        raise ValueError("invalid plan")
    if _identity(frozen) != obj["checkpoint"] or rows != _collect(folder, plan, frozen):
        raise ValueError("prediction mismatch")
    for row in rows:
        images(folder / "blind", row)
    return dict(**obj, batch=batch)


def score(session, receipts):
    merged = merge(session, receipts)
    votes = {v["q"]: v["choice"] for v in merged["votes"]}

    def tally(group):
        decided = [(r, votes[r["q"]]) for r in group if votes.get(r["q"]) in ("A", "B")]
        return {
            "n": len(decided),
            **{
                k: sum(r[k] == c for r, c in decided)
                for k in ("baseline", "fixed", "adaptive")
            },
            "differences": sum(r["fixed"] != r["adaptive"] for r, _ in decided),
            "variant_one": sum(r["left"] ^ "AB".index(c) for r, c in decided),
        }

    rows = session["rows"]
    return dict(
        batch=session["batch"],
        counts=dict(Counter(votes.values())),
        unanswered=len(rows) - len(votes),
        overall=tally(rows),
        **{
            field: {
                v: tally([r for r in rows if r[field] == v])
                for v in sorted({r[field] for r in rows})
            }
            for field in ("axis", "role", "house")
        },
    )


def prepare(folder, icons, weights, fonts):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in HOUSES:
        rows = cases(name)
        for i in (0, 1):
            path = folder / name / str(i)
            path.mkdir(parents=True)
            data = build(name, rows, [i] * len(rows), icons)
            (path / "test.pptx").write_bytes(data)
            render(data, path, stem="test", fonts=fonts)
            _model_frames(path)
    return seal(folder, weights)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    create = commands.add_parser("new")
    for key in ("folder", "icons", "weights", "fonts"):
        create.add_argument("--" + key, type=Path, required=True)
    test = commands.add_parser("score")
    test.add_argument("--folder", type=Path, required=True)
    test.add_argument("receipt", nargs="+", type=Path)
    args = parser.parse_args()
    if args.cmd == "new":
        print(
            prepare(
                args.folder,
                args.icons,
                _read(args.weights, 4096)["weights"],
                args.fonts,
            )
        )
    else:
        print(
            json.dumps(
                score(verify(args.folder), [_read(f, 512000) for f in args.receipt]),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
