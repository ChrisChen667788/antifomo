from io import BytesIO

import pytest
from PIL import Image

from .catalog import save
from .choiceboard import accept, board, manifest
from .decision import Scope, recall


def test_review_is_bound_to_render_scope_and_hard_gates(tmp_path):
    scope = Scope("me", "s", "p", "c", "retail", "review")
    folder = tmp_path / "proofs"
    folder.mkdir()
    options = []
    for i, color in enumerate(["#0033aa", "#fafafa", "#116677"]):
        path = folder / f"1-{i}.png"
        image = Image.new("RGB", (320, 180), color)
        data = BytesIO()
        image.save(data, "PNG")
        path.write_bytes(data.getvalue())
        options.append(
            {"proof": f"proofs/1-{i}.png", "rejected": ["relation"] if i == 2 else []}
        )
    save(
        tmp_path / "trace.json",
        {
            "pages": [
                {"page": 1, "selected": 0, "alternatives": options, "protected": False}
            ]
        },
    )
    board(tmp_path)
    assert "__MANIFEST__" not in (tmp_path / "review.html").read_text()
    receipt = {
        "page": 1,
        "batch": manifest(tmp_path)["batch"],
        "selected": 1,
        "rejected": 0,
        "reasons": ["tone"],
        "change": "palette",
        "confirmed": True,
    }

    def apply(item, confirm=True):
        return accept(
            tmp_path,
            item,
            tmp_path,
            scope,
            family="s01",
            cue="decision",
            confirmed=confirm,
        )

    for invalid in [
        {"page": 0},
        {"page": True},
        {"batch": "tampered"},
        {"selected": 2},
        {"rejected": 2},
        {"confirmed": False},
        {"selected": 0},
    ]:
        with pytest.raises(ValueError):
            apply({**receipt, **invalid})
    with pytest.raises(ValueError):
        apply(receipt, False)
    assert not recall(tmp_path, scope)
    apply(receipt)
    assert recall(tmp_path, scope)[0]["reason"] == ["tone"]
    with pytest.raises(ValueError):
        apply(receipt)
    (folder / "1-0.png").write_bytes(b"different")
    with pytest.raises(ValueError, match="invalid confirmation"):
        apply(receipt)
