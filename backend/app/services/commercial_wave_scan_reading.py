"""Review copy layout, manually labelled notes, CER and independent decisions."""

import json
import unicodedata
from hashlib import sha256

from PIL import ImageStat


def distance(text, truth):
    # Bounded by per-block and batch limits in scan.py. Count insertions too.
    line = list(range(len(text) + 1))
    for i, a in enumerate(truth, 1):
        prev, line = line, [i]
        for j, b in enumerate(text, 1):
            line.append(min(prev[j] + 1, line[-1] + 1, prev[j - 1] + (a != b)))
    return line[-1]


def candidates(code):
    # One substitution per suggestion. No replacement of the source, no
    # combinatorial guesses when a code contains more than one ambiguous glyph.
    alternatives = {
        "O": "0",
        "0": "O",
        "1": "Il",
        "I": "1",
        "l": "1",
        "S": "5",
        "5": "S",
        "8": "B",
        "B": "8",
    }
    versions = []
    for i, c in enumerate(code):
        norm = unicodedata.normalize("NFKC", c)
        glyphs = list(alternatives.get(norm, ""))
        if norm != c and len(norm) == 1:
            glyphs.append(norm)
        for glyph in glyphs:
            versions.append(
                {
                    "offset": i,
                    "from": c,
                    "to": glyph,
                    "candidate": code[:i] + glyph + code[i + 1 :],
                }
            )
    return versions


def target(page, block):
    return sha256(
        json.dumps(
            [
                page.sha256,
                page.order,
                page.clockwise,
                page.gutter,
                block.rect,
                block.kind,
                block.raw,
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def consensus(votes, digest):
    if any(v.target_sha256 != digest for v in votes):
        raise ValueError("stale_vote")
    actors = {
        unicodedata.normalize("NFKC", v.reviewer).strip().casefold() for v in votes
    }
    if "" in actors or len(actors) != len(votes):
        raise ValueError("duplicate_reviewer")
    if len(votes) < 2:
        return "awaiting_pair", None
    if votes[0].choice == votes[1].choice:
        if len(votes) == 3:
            raise ValueError("unnecessary_adjudication")
        return "agreed", votes[0].choice
    if len(votes) == 2:
        return "needs_third", None
    return "adjudicated", votes[2].choice


def layout(page, image):
    if page.gutter is not None and not 0 < page.gutter < image.width:
        raise ValueError("gutter_outside")
    std = None
    if page.background is not None:
        crop = image.crop(page.background.checked(image.size))
        if min(crop.size) < 8:
            raise ValueError("small_noise_sample")
        std = ImageStat.Stat(crop.convert("L")).stddev[0]
    blocks = []
    seen = set()
    for index, block in enumerate(page.blocks, 1):
        rect = block.checked(image.size)
        if rect in seen:
            raise ValueError("duplicate_block")
        seen.add(rect)
        col = 1
        if page.gutter is not None:
            if rect[0] < page.gutter < rect[2] and block.kind != "note":
                raise ValueError("ambiguous_column")
            if rect[0] >= page.gutter:
                col = 2
        digest = target(page, block)
        state, choice = consensus(block.votes, digest)
        candidate = candidates(block.raw) if block.kind == "code" else []
        blocks.append(
            {
                "block": index,
                "column": col,
                "rect": rect,
                "kind": block.kind,
                "raw": block.raw,
                "candidates": candidate,
                "target_sha256": digest,
                "votes": [v.model_dump() for v in block.votes],
                "decision": state,
                "choice": choice,
                "truth_chars": len(block.truth or ""),
                "errors": distance(block.raw, block.truth)
                if block.truth is not None
                else None,
            }
        )
    blocks.sort(key=lambda b: (b["column"], b["rect"][1], b["rect"][0]))
    body = [b for b in blocks if b["kind"] != "note"]
    return {
        "dpi": page.dpi,
        "background_stddev": std,
        "gutter": page.gutter,
        "reading": body,
        "margin_notes": [b for b in blocks if b["kind"] == "note"],
        "source_text": "\n".join(b["raw"] for b in body),
    }


def assessment(pages):
    groups = {}
    pending = []
    conflicts = pairs = 0
    for page in pages:
        view = page["layout"]
        dpi, std = view["dpi"], view["background_stddev"]
        resolution = (
            "unknown"
            if dpi is None
            else "<200"
            if dpi < 200
            else "200-299"
            if dpi < 300
            else "300+"
        )
        noise = (
            "unknown"
            if std is None
            else "<5"
            if std < 5
            else "5-14"
            if std < 15
            else "15+"
        )
        group = groups.setdefault(
            (resolution, noise),
            {
                "dpi": resolution,
                "noise": noise,
                "pages": 0,
                "truth_chars": 0,
                "errors": 0,
                "unlabelled": 0,
            },
        )
        group["pages"] += 1
        for entry in [*view["reading"], *view["margin_notes"]]:
            if entry["kind"] != "note":
                if entry["errors"] is not None:
                    group["truth_chars"] += entry["truth_chars"]
                    group["errors"] += entry["errors"]
                else:
                    group["unlabelled"] += 1
            if entry["decision"] != "awaiting_pair":
                pairs += 1
                conflicts += entry["decision"] != "agreed"
            if entry["decision"] == "needs_third":
                pending.append(
                    {
                        "page": page["order"],
                        "block": entry["block"],
                        "target_sha256": entry["target_sha256"],
                    }
                )
    for group in groups.values():
        group["cer"] = (
            group["errors"] / group["truth_chars"] if group["truth_chars"] else None
        )
    return {
        "quality": list(groups.values()),
        "pairs": pairs,
        "disagreements": conflicts,
        "agreement": (pairs - conflicts) / pairs if pairs else None,
        "needs_third": pending,
    }
