# ruff: noqa: F811
"""Commercial-mode presentation boundaries and reversible exports."""

import base64
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401

from app.api import commercial_slides as slides
from app.services import commercial_slides_planner as planner


@pytest.fixture
def studio(team):
    call, _ = team
    _, project = sample_opportunity(team)
    path = f"/api/commercial/opportunities/{project['id']}/review-lab/slides"
    version = project["revision"]

    def send(route="", who="editor", **body):
        if not route:
            return call(who, "GET", path)
        return call(who, "POST", path + "/" + route, {"revision": version, **body})

    return send, version


def request(**changes):
    return {
        "mode": "create",
        "lang": "zh",
        "theme": "jade",
        "count": 4,
        "prompt": "给业务团队的试点验收汇报",
        "material": "首批 2 家门店\n验收人尚未确认",
        "use_ai": False,
        **changes,
    }


def test_access_and_sanitized_errors(studio, monkeypatch):
    send, revision = studio
    status = send()
    assert status.status_code == 200
    assert status.json()["revision"] == revision
    assert "no-store" in status.headers["cache-control"]
    assert send(who="external").status_code in (403, 404)
    monkeypatch.setattr(planner, "plan", lambda _: pytest.fail("unexpected generation"))
    assert send("plan", who="external", **request()).status_code in (403, 404)
    assert send("plan", **request(revision=revision + 1)).status_code == 409
    for bad in [
        {"prompt": "hidden-never-return" + "x" * 1700},
        {"count": 17},
        {"mode": "revise"},
        {"model_url": "hidden-never-return"},
    ]:
        res = send("plan", **request(**bad))
        assert res.status_code == 422 and "hidden-never-return" not in res.text
    assert send("import", lang="zh", content="abcd").status_code == 422
    assert (
        send("import", lang="zh", content="A" * (slides.MAX_REQUEST + 1)).status_code
        == 413
    )


def test_round_trip_authoring_and_notes(studio):
    send, _ = studio
    created = send("plan", **request())
    assert created.status_code == 200, created.text
    deck = created.json()["deck"]
    assert len(deck["slides"]) == 4 and created.json()["engine"] == "local"
    deck["slides"][0]["locked"] = True
    deck["slides"][1]["notes"] = "private rehearsal observation"
    assert send("resume", deck=deck).json() == deck
    assert send("resume", deck=deck, who="external").status_code in (403, 404)
    assert send("plan", **request(deck=deck, index=0, mode="revise")).status_code == 422
    revised = send(
        "plan",
        **request(deck=deck, mode="revise", index=1, prompt="标题改为先确认试点边界"),
    )
    changed = revised.json()["deck"]
    assert changed["slides"][1]["title"] == "先确认试点边界"
    assert changed["slides"][0] == deck["slides"][0]
    assert changed["slides"][2:] == deck["slides"][2:]
    styled = send(
        "plan", **request(deck=changed, theme="midnight", mode="beautify")
    ).json()["deck"]
    assert styled["theme"] == deck["theme"]
    assert all(
        a["body"] == b["body"] for a, b in zip(styled["slides"], changed["slides"])
    )
    assert send("export", deck=changed, who="external").status_code in (403, 404)
    for include in (False, True):
        res = send(
            "export", deck=changed, **({"include_notes": True} if include else {})
        )
        assert res.status_code == 200 and res.headers["content-type"] == slides.PPTX
        with ZipFile(BytesIO(res.content)) as book:
            assert (
                any(
                    "notesSlides/" in n and b"private rehearsal" in book.read(n)
                    for n in book.namelist()
                )
                == include
            )
        data = base64.b64encode(res.content).decode()
        imported = send("import", content=data, lang="zh")
        assert imported.status_code == 200, imported.text
        pages = imported.json()["slides"]
        assert len(pages) == 4 and pages[0]["locked"]
        assert pages[1]["title"] == "先确认试点边界"
        assert ("private rehearsal" in pages[1]["notes"]) == include


def test_failed_scope_cannot_silently_overwrite(studio, monkeypatch):
    send, _ = studio
    deck = send("plan", **request()).json()["deck"]
    altered = deepcopy(deck)
    altered["slides"][3]["title"] = "out of scope"
    monkeypatch.setattr(
        planner,
        "plan",
        lambda _: {"deck": altered, "engine": "local", "message": "", "route": ""},
    )
    assert send("plan", **request(deck=deck, mode="revise", index=2)).status_code == 422
    assert send("plan", **request(deck=deck, mode="beautify")).status_code == 422
    deck["slides"][0]["image"] = "data:image/png;base64,AAAA"
    assert send("export", deck=deck).status_code == 422


def test_access_is_checked_again_after_generation(studio, monkeypatch):
    send, _ = studio
    check = slides.authorize
    calls = []

    def revoke(*args):
        calls.append(1)
        if len(calls) > 1:
            raise slides.HTTPException(403, {"code": "revoked"})
        return check(*args)

    monkeypatch.setattr(slides, "authorize", revoke)
    response = send("plan", **request())
    assert response.status_code == 403 and "deck" not in response.text
