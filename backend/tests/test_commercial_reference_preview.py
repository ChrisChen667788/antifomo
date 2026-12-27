"""Exercise the v3 mapping rehearsal through authenticated, migrated workspaces."""

import pytest
from app.services import commercial_reference_preview as preview
from fastapi import HTTPException
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, ok, restrict  # noqa: F401
from test_r22_bids import desk  # noqa: F401


@pytest.fixture(autouse=True)
def enable_rehearsal(monkeypatch):
    monkeypatch.setattr(preview.get_settings(), "commercial_reference_rehearsal", True)


def test_switch_closes_even_existing_mappings(desk, monkeypatch):  # noqa: F811
    desk.edition()
    assert desk.refresh()["reference_rehearsal"]
    plan = get(desk)
    ok(post(desk, plan))
    monkeypatch.setattr(preview.get_settings(), "commercial_reference_rehearsal", False)
    assert not desk.refresh()["reference_rehearsal"]
    assert desk.req("admin", "GET", endpoint(desk)).status_code == 404
    assert post(desk, plan).status_code == 404


def endpoint(d):
    return d.url.replace("/bidroom", "/reference-preview")


def get(d):
    r = d.req("admin", "GET", endpoint(d))
    assert "no-store" in r.headers["cache-control"]
    return ok(r)


def post(d, p, actor="admin", **extra):
    return d.req(
        actor,
        "POST",
        endpoint(d),
        {"plan_id": p["plan_id"], "expected_revision": p["revision"], **extra},
    )


def test_batches_and_retries_leave_the_business_record_untouched(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(preview, "LIMIT", 1)
    assert get(desk)["entries"] == []
    desk.edition(text="First original\nSecond original")
    before = desk.refresh()
    plan = get(desk)
    assert plan["eligible"] == 2 and not plan["mapped"]
    assert "original" not in str(plan) and "text_digest" not in str(plan)
    assert post(desk, plan, page=1).status_code == 422
    assert post(desk, plan, plan_id="f" * 64).status_code == 409
    assert post(desk, plan, actor="editor").status_code == 403
    first = ok(post(desk, plan))
    assert first["mapped"] == 1
    assert first == ok(post(desk, plan))
    assert get(desk) == first
    second = ok(post(desk, first))
    assert second["mapped"] == 2 and not second["blocked"]
    assert len({r["reference_id"] for r in second["entries"]}) == 2
    assert ok(post(desk, plan)) == second
    assert ok(post(desk, second)) == second
    after = desk.refresh()
    for key in ("revision", "basis", "books", "events"):
        assert after[key] == before[key]


def test_stale_or_inaccessible_plan_cannot_create_or_return_old_markers(desk):  # noqa: F811
    desk.edition()
    initial = get(desk)
    ref = ok(post(desk, initial))["entries"][0]["reference_id"]
    desk.edition(replace=desk.book["id"], text="Different version")
    assert post(desk, initial).status_code == 409
    new = get(desk)
    assert new["mapped"] == 0 and new["eligible"] == 1
    assert ref not in str(new)
    restrict(desk.req, desk.c["source"])
    assert desk.req("editor", "GET", endpoint(desk)).status_code in (403, 404)
    assert get(desk)["eligible"] == 1  # still visible to the owner
    for role in desk.refresh()["roles"]:
        desk.c["staff"]("admin", role, "deny")
    for response in [desk.req("admin", "GET", endpoint(desk)), post(desk, new)]:
        assert response.status_code in (403, 404)
        assert ref not in response.text


def test_failure_between_flush_and_commit_rolls_back_all_rows(desk, monkeypatch):  # noqa: F811
    desk.edition()
    plan = get(desk)
    original = preview._project
    calls = []

    def changed(*args):
        calls.append(1)
        if len(calls) > 1:
            raise HTTPException(409, "revision changed")
        return original(*args)

    monkeypatch.setattr(preview, "_project", changed)
    assert post(desk, plan).status_code == 409
    monkeypatch.setattr(preview, "_project", original)
    assert get(desk) == plan
    assert ok(post(desk, plan))["mapped"] == 1
