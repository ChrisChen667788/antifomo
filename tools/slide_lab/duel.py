"""Same-brief comparisons. Author proposals separately. Share ONLY duel.html."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from .catalog import atomic, save
from .model import LAYOUTS
from .trials import _batch, _read, _write, bin_for


def check(ok):
    if not ok:
        raise ValueError("invalid duel input")


def phrase(value, maximum):
    return (
        type(value) is str
        and 0 < len(value) <= maximum
        and value.strip() == value
        and value.isprintable()
    )


def prepare(brief, answers, *, neutral=False):
    """No author-provided copy except title, to make a controlled comparison possible."""
    check(isinstance(brief, dict) and isinstance(brief.get("pages"), list))
    pages = brief["pages"]
    check(isinstance(answers, list) and 1 <= len(answers) == len(pages) <= 16)
    slides = []
    for i, (req, row) in enumerate(zip(pages, answers, strict=True), 1):
        check(
            isinstance(req, dict)
            and set(req) == {"page", "audience", "question", "body"}
            and type(req["page"]) is int
            and req["page"] == i
            and phrase(req["audience"], 60)
            and phrase(req["question"], 64)
            and isinstance(req["body"], list)
            and 2 <= len(req["body"]) <= 6
            and all(phrase(t, 140) for t in req["body"])
        )
        check(
            isinstance(row, dict)
            and set(row) == {"page", "title", "layout"}
            and type(row["page"]) is int
            and row["page"] == i
            and row["layout"] in LAYOUTS
            and phrase(row["title"], 64)
        )
        slides.append(
            {
                "title": req["question"] if neutral else row["title"],
                "body": req["body"],
                "layout": row["layout"],
                "source": req["audience"],
                "image": "",
                "notes": "",
                "locked": False,
            }
        )
    return {"title": "同题评审", "slides": slides, "theme": "azure", "warnings": []}


def render(deck, dest, *, full=True):
    from app.api.commercial_slides import Deck
    from app.services import commercial_slides_proof as proof

    deck = Deck.model_validate(deck).model_dump()
    proofs = _batch(deck)
    for page, report in zip(deck["slides"], proofs, strict=True):
        stats = report.stats
        if (
            stats["blocked"]
            or stats["collisions"]
            or stats["effectiveLayout"] != page["layout"]
        ):
            raise ValueError("fix blocked or substituted page before comparing")
    if not full:
        return [r.preview for r in proofs]
    dest.mkdir(mode=0o700)
    _write(dest, "draft", deck)
    save(dest / "checks.json", [r.stats for r in proofs])
    tools = proof._tools()
    end = time.monotonic() + 80
    with tempfile.TemporaryDirectory(dir=dest) as profile:
        proof._run(
            [
                tools.office,
                "-env:UserInstallation=" + Path(profile).as_uri(),
                "--headless",
                "--norestore",
                "--nodefault",
                "--nofirststartwizard",
                "--convert-to",
                "pdf",
                "--outdir",
                str(dest),
                "draft.pptx",
            ],
            dest,
            end,
        )
        proof._run(
            [tools.bitmap, "-scale-to", "1440", "-png", "draft.pdf", "page"], dest, end
        )
    frames = sorted(dest.glob("page-*.png"), key=lambda f: int(f.stem.split("-")[-1]))
    check(len(frames) == len(proofs))
    return [
        "data:image/png;base64,"
        + base64.b64encode(proof._read(f, 3_000_000)).decode("ascii")
        for f in frames
    ]


def pair(brief, decks, images, controlled):
    """Randomize per task, never put arm identities in the portable file."""
    batch = secrets.token_hex(12)
    cards, key = [], []
    for i, req in enumerate(brief["pages"]):
        arms = [0, 1]
        if secrets.randbelow(2):
            arms.reverse()
        pages = [decks[a]["slides"][i] for a in arms]
        ids = [p["layout"] for p in pages]
        check(pages[0]["body"] == pages[1]["body"] == req["body"])
        check(ids[0] != ids[1] or pages[0]["title"] != pages[1]["title"])
        item = {"page": i + 1, "bin": bin_for(pages[0]), "layouts": ids}
        cards.append(
            {
                **item,
                "question": req["question"],
                "audience": req["audience"],
                "overall": [images[a][i] for a in arms],
                "layout": [controlled[a][i] for a in arms]
                if ids[0] != ids[1]
                else None,
            }
        )
        key.append({**item, "arms": [("first", "second")[a] for a in arms]})
    return {"batch": batch, "cards": cards}, {
        "format": "af-duel-key-1",
        "batch": batch,
        "pages": key,
    }


def tally(key, receipt):
    """Reject cross-run, duplicated, altered or out-of-scope votes."""
    check(isinstance(key, dict) and key.get("format") == "af-duel-key-1")
    check(
        isinstance(receipt, dict)
        and set(receipt) == {"format", "batch", "votes"}
        and receipt["format"] == "af-duel-1"
        and receipt["batch"] == key["batch"]
        and isinstance(receipt["votes"], list)
        and len(receipt["votes"]) == len(key["pages"])
    )
    counts = Counter()
    feedback = []
    for page, vote in zip(key["pages"], receipt["votes"], strict=True):
        check(
            isinstance(vote, dict)
            and set(vote) == {"page", "bin", "choice", "winner", "loser", "axis"}
            and type(vote["page"]) is int
            and type(vote["bin"]) is int
            and vote["page"] == page["page"]
            and vote["bin"] == page["bin"]
            and vote["choice"] in ("A", "B", "tie", "skip")
            and vote["axis"] in ("layout", "overall")
        )
        axis = vote["axis"]
        if axis == "layout":
            check(page["layouts"][0] != page["layouts"][1])
        choice = vote["choice"]
        if choice in ("tie", "skip"):
            check(vote["winner"] is None and vote["loser"] is None)
            counts[axis + "_" + choice] += 1
            continue
        k = int(choice == "B")
        check(
            vote["winner"] == page["layouts"][k]
            and vote["loser"] == page["layouts"][1 - k]
        )
        counts[axis + "_" + page["arms"][k]] += 1
        if axis == "layout":
            feedback.append({k: vote[k] for k in ("bin", "winner", "loser")})
    return {"counts": dict(counts), "feedback": feedback}


def build(brief, first, second, folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    decks = [prepare(brief, x) for x in (first, second)]
    folder.mkdir(mode=0o700)
    private = folder / "private"
    private.mkdir(mode=0o700)
    images = [
        render(d, private / arm)
        for arm, d in zip(("first", "second"), decks, strict=True)
    ]
    controlled = [
        render(prepare(brief, x, neutral=True), private, full=False)
        for x in (first, second)
    ]
    data, key = pair(brief, decks, images, controlled)
    key["brief_sha256"] = hashlib.sha256(
        json.dumps(brief, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    save(private / "key.json", key)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=True, allow_nan=False).replace(
        "<", "\\u003c"
    )
    atomic(folder / "duel.html", template.replace("__DATA__", encoded))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for cmd, fields in (
        ("build", ("brief", "first", "second", "out")),
        ("tally", ("key", "votes", "out")),
    ):
        sub = commands.add_parser(cmd)
        for name in fields:
            sub.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    os.umask(0o077)
    if (
        a.out.exists()
        or a.out.is_symlink()
        or not a.out.parent.is_dir()
        or a.out.parent.is_symlink()
    ):
        parser.error("Choose a fresh destination on an existing work drive")
    try:
        if a.action == "build":
            with tempfile.TemporaryDirectory(dir=a.out.parent.resolve()) as tmp:
                tempfile.tempdir = tmp
                build(
                    _read(a.brief, 200000),
                    _read(a.first, 60000),
                    _read(a.second, 60000),
                    a.out.resolve(),
                )
        else:
            save(a.out, tally(_read(a.key, 60000), _read(a.votes, 60000)))
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        parser.error("Check inputs and native rendering. No result accepted.")


if __name__ == "__main__":
    main()
