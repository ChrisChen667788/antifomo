"""Exercise the register through migrated databases and authenticated HTTP."""

from copy import deepcopy
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.services import commercial_reference_ledger as ledger
from app.services.commercial_runtime import digest
from test_commercial_reference_preview import get, post
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, ok  # noqa: F401
from test_r22_bids import desk  # noqa: F401


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", True)


def paths(d):
    p = d.url.split("/bidroom")[0]

    def view(actor="admin"):
        return ok(d.req(actor, "GET", p + "/reference-ledger"))

    def update(plan, action, target, actor="admin", **extra):
        return d.req(
            actor,
            "POST",
            p + "/reference-ledger",
            dict(
                action=action,
                target=target,
                expected_revision=plan["revision"],
                snapshot=plan["snapshot"],
                reason="Checked with the source",
                idempotency_key=extra.pop("idempotency_key", str(uuid4())),
                **extra,
            ),
        )

    def open_ref(row, start, end, **extra):
        return d.req(
            "admin",
            "POST",
            p + "/reference-read",
            dict(
                ref=row["ref"],
                start=start,
                end=end,
                expected_text=row["text_digest"],
                **extra,
            ),
        )

    return view, update, open_ref


def test_open_repeated_sentence_rebuild_withdraw_and_retry(desk):  # noqa: F811
    d = desk
    d.edition(text="Training. Training.")
    ok(post(d, get(d)))
    view, update, locate = paths(d)
    state = view()
    row = next(r for r in state["entries"] if r["kind"] == "bid")
    assert ok(locate(row, 0, 8))["selection"] == "Training"
    assert ok(locate(row, 10, 18))["start"] == 10
    assert locate(row, 1, 100).status_code == 409
    assert locate(row, 0, 8, column=3).status_code == 409
    assert locate(row, 0, 8, page=99).status_code == 409
    assert not state["index_verified"]
    new = ok(update(state, "rebuild", state["snapshot"]))
    assert new["index_verified"]
    key = str(uuid4())
    for _ in range(3):
        withdrawn = ok(
            update(new, "withdraw", row["ref"], sequence=8, idempotency_key=key)
        )
        assert withdrawn["revision"] == 2
    assert locate(row, 0, 8).status_code == 409
    assert update(withdrawn, "correct", row["ref"], sequence=7).status_code == 409
    assert view()["entries"][0]["event"]["sequence"] == 8
    d.edition(replace=d.book["id"], text="Other extract")
    assert locate(row, 0, 8).status_code == 404
    assert row["ref"] not in str(view())


def test_same_name_requires_independent_authorized_approval(desk, monkeypatch):  # noqa: F811
    desk.edition(
        text="One training session.\\nTwo training sessions.".replace("\\n", "\n")
    )
    original = ledger.inventory.read

    def legacy(*args):
        b = deepcopy(original(*args))
        book = b["books"][0]
        hashes = ["c" * 64, "d" * 64]
        book["sha256"] = digest(hashes)
        book["coverage"] = {
            "mode": "originals",
            "files": [
                {"filename": "guide.pdf", "rows": 1, "digest": h} for h in hashes
            ],
        }
        for i, row in enumerate(book["rows"]):
            row["location"] = "guide.pdf · page " + str(i + 1)
        return b

    monkeypatch.setattr(ledger.inventory, "read", legacy)
    view, update, _ = paths(desk)
    editor = view("editor")
    row = editor["disputes"][0]
    assert len(row["options"]) == 2
    assert (
        update(editor, "propose", row["key"], "editor", choice="d" * 64).status_code
        == 409
    )
    proposed = ok(update(editor, "propose", row["key"], "editor", choice="c" * 64))
    assert update(proposed, "approve", row["key"], "editor").status_code == 403
    approved = ok(update(view(), "approve", row["key"]))
    assert approved["disputes"][0]["decision"]["state"] == "approved"
    retracted = ok(update(approved, "retract", row["key"]))
    assert retracted["disputes"][0]["decision"]["state"] == "retract"
    pending = ok(update(retracted, "propose", row["key"], choice="c" * 64))
    assert update(pending, "approve", row["key"]).status_code == 409


def test_resume_queue_and_rebuild_on_large_batch(desk):  # noqa: F811
    text = "\n".join("Training session " + str(i) + " required." for i in range(41))
    desk.edition(text=text)
    desk.edition(text=text, lot="B")
    first = ok(post(desk, get(desk)))
    assert first["mapped"] == 80
    assert ok(post(desk, first))["mapped"] == 82
    view, update, locate = paths(desk)
    snapshot = view()
    row = snapshot["entries"][0]
    pending = ok(update(snapshot, "correct", row["ref"], sequence=7))
    assert pending["entries"][0]["event"]["processed"] == 80
    assert locate(pending["entries"][-1], 0, 2).status_code == 409
    resumed = ok(update(pending, "resume", row["ref"], sequence=7))
    assert resumed["entries"][0]["event"]["processed"] == 82
    assert update(resumed, "resume", row["ref"], sequence=7).status_code == 409
