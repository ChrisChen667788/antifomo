"""Synthetic-only trial, receipts, and downloadable fixtures."""

import hashlib
import json
import random
import re

import pytest
from PIL import Image

from . import field_review as review
from . import field_trial as trial
from .catalog import digest, save


def _sample(tmp_path, *, sibling=False, policy=False):
    root = tmp_path / "run"
    root.mkdir()
    dest = (tmp_path if sibling else root) / "chosen"
    dest.mkdir()
    checkpoint = {"weights": [1.0] * 17}
    if policy:
        checkpoint["comparison"] = {
            "excluded_batch": "prior",
            "policy": {"layout": 1, "focus": 0, "contrast": 1},
        }
    save(root / "frozen.json", checkpoint)
    frames = []
    for side in range(2):
        folder = root / str(side)
        folder.mkdir()
        files = []
        for i in range(4):
            png = folder / f"model-{i + 1}.png"
            Image.new("RGB", (256, 144), (70 + side * 100, 20 + i * 55, 24)).save(png)
            files.append(png)
        frames.append(files)
    rows = [
        {
            "project": f"P{i:02}",
            "source": f"not-in-markup-{i}",
            "page": i + 3,
            "role": ("service", "presales")[i % 2],
            "axis": ("layout", "focus", "contrast")[i % 3],
            "body": "hidden-body",
            "title": "不得出现在网页的标题",
        }
        for i in range(4)
    ]
    trial._seal(root, rows, checkpoint, frames, frames, rng=random.Random(8))
    session = trial.verify(root)
    receipt = {
        "batch": session["batch"],
        "format": trial.FORMAT,
        "confirmed": True,
        "votes": [
            {
                "q": r["q"],
                "choice": v,
                "reasons": ["tone"] if v == "A" else [],
                "revision": 1,
            }
            for r, v in zip(session["rows"], ("B", "A", "skip", "tie"), strict=True)
        ],
    }
    items = []
    for i, row in enumerate(sorted(session["rows"][:2], key=lambda r: r["project"]), 1):
        alias = f"{row['project']}-{i:02}"
        folder = dest / alias
        folder.mkdir()
        proof = {"pages": [{"page": 1}], "passed": True}
        for ext in ("pdf", "pptx"):
            path = folder / ("selected." + ext)
            path.write_bytes((alias + ext).encode())
            proof[ext + "_sha256"] = digest(path)
        save(folder / "proof.json", proof)
        items.append(
            {
                "q": row["q"],
                "file": alias,
                "source_page": row["page"],
                "original_render": row["images"][int(row["q"] == "Q001")],
            }
        )
    save(
        dest / "manifest.json",
        {"status": "personal_drafts_only", "batch": session["batch"], "pages": items},
    )
    return root, [receipt], dest


@pytest.mark.parametrize("sibling", [True, False])
def test_review_keeps_bindings_and_hashes(tmp_path, sibling):
    root, receipts, dest = _sample(tmp_path, sibling=sibling, policy=sibling)
    summary = review.build(root, receipts, dest)
    assert summary["selected"] == summary["source_decks"] == 2
    doc = (dest / "index.html").read_text()
    base = "../run/blind/assets" if sibling else "../blind/assets"
    assert doc.index(base + "/Q001-B.png") < doc.index(base + "/Q001-A.png")
    assert doc.index(base + "/Q002-A.png") < doc.index(base + "/Q002-B.png")
    assert doc.count("<article ") == 2 and doc.count('href="') == 4
    assert "Q003" not in doc and "Q004" not in doc
    assert "未知" in doc and "色调" in doc and ("预注册规则" in doc) == sibling
    assert "default-src 'none'" in doc and "unsafe-inline" not in doc
    for element in ("script", "style"):
        value = re.search(f"<{element}>(.*?)</{element}>", doc, re.DOTALL)[1]
        assert review._hash(value) in doc
    for secret in (
        "hidden-body",
        "不得出现在网页",
        "not-in-markup-",
        str(tmp_path),
        receipts[0]["batch"],
    ):
        assert secret not in doc
    for path in re.findall('(?:src|href)="([^"]+)"', doc):
        assert (dest / path).is_file()


@pytest.mark.parametrize(
    "field,new",
    [
        ("file", "../outside"),
        ("file", "P99-01"),
        ("q", "Q999"),
        ("source_page", False),
        ("source_page", 789),
        ("original_render", "changed"),
        ("batch", "wrong"),
    ],
)
def test_wrong_selection_rejected(tmp_path, field, new):
    root, receipts, dest = _sample(tmp_path)
    path = dest / "manifest.json"
    meta = json.loads(path.read_text())
    target = meta if field == "batch" else meta["pages"][0]
    target[field] = new
    save(path, meta)
    with pytest.raises(ValueError):
        review.build(root, receipts, dest)
    assert not (dest / "index.html").exists()


@pytest.mark.parametrize(
    "fault",
    [
        "choice",
        "withdraw",
        "alias_link",
        "proof",
        "asset",
        "index_link",
        "nested",
        "download_link",
    ],
)
def test_stale_or_unsafe_data_is_rejected(tmp_path, fault):
    root, receipts, dest = _sample(tmp_path)
    folder = (
        dest / json.loads((dest / "manifest.json").read_bytes())["pages"][0]["file"]
    )
    slide = folder / "selected.pdf"
    if fault in ("choice", "withdraw"):
        receipts[0]["votes"][0]["choice"] = "A" if fault == "choice" else "withdraw"
    elif fault == "alias_link":
        folder.rename(tmp_path / "moved")
        folder.symlink_to(tmp_path / "moved", target_is_directory=True)
    elif fault == "download_link":
        slide.rename(tmp_path / "moved")
        slide.symlink_to(tmp_path / "moved")
    elif fault == "asset":
        (root / "blind/assets/Q001-B.png").write_bytes(b"invalid png")
    elif fault == "nested":
        dest = folder
    elif fault == "index_link":
        (dest / "index.html").symlink_to(slide)
    elif fault == "proof":
        slide.write_bytes(hashlib.sha256(b"modified").digest())
    with pytest.raises(ValueError):
        review.build(root, receipts, dest)
