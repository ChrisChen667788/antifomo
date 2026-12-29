# ruff: noqa: F811
"""Commercial-mode presentation boundaries and reversible exports."""

import base64
import json
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401

from app.api import commercial_slides as slides
from app.services import commercial_slides_planner as planner
from app.services import commercial_slides_provider as provider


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


@pytest.fixture
def external_api(studio, monkeypatch):
    send, revision = studio
    registry = [
        {
            "id": "byo",
            "label": "个人",
            "model": "trial",
            "base_url": "https://example.org/v1",
        },
        {
            "id": "hosted",
            "label": "团队",
            "model": "trial",
            "base_url": "https://example.org/v1",
            "key_env": "AF_SLIDES_KEY_TEST",
        },
    ]
    monkeypatch.setenv("COMMERCIAL_SLIDES_PROVIDERS", json.dumps(registry))
    monkeypatch.setenv("AF_SLIDES_KEY_TEST", "fake-hosted-credential")
    monkeypatch.setattr(
        provider, "_send", lambda *a: pytest.fail("Unexpected model transport")
    )
    # Drive the existing authenticated fixture through the in-process ASGI
    # client, supplying just the per-test optional header and simulated origin.
    origin = {"base": "https://testserver", "keys": []}
    original = TestClient.request

    def local(client, method, url, **kwargs):
        if "/review-lab/slides" in url:
            url = origin["base"] + url
            kwargs["headers"] = [
                *kwargs["headers"].items(),
                *(("X-Slides-Api-Key", key) for key in origin["keys"]),
            ]
        return original(client, method, url, **kwargs)

    monkeypatch.setattr(TestClient, "request", local)
    return send, revision, origin


def cloud(**changes):
    return request(
        **{
            "provider_id": "byo",
            "external_consent": True,
            "use_ai": True,
            "count": 1,
            **changes,
        }
    )


def test_provider_status_no_secrets_and_authorization_before_probe(
    external_api, monkeypatch
):
    send, revision, _ = external_api
    result = send()
    assert result.status_code == 200
    assert result.json()["providers"] == [
        {"id": "byo", "label": "个人", "model": "trial", "requires_key": True},
        {"id": "hosted", "label": "团队", "model": "trial", "requires_key": False},
    ]
    assert all(
        v not in result.text
        for v in ("AF_SLIDES_KEY", "fake-hosted-credential", "example.org")
    )
    assert send("probe", who="external", provider_id="hosted").status_code in (403, 404)
    assert send("probe", provider_id="hosted", revision=revision + 1).status_code == 409
    assert send("plan", who="external", **cloud(provider_id="hosted")).status_code in (
        403,
        404,
    )
    assert (
        send("plan", **cloud(provider_id="hosted", revision=revision + 1)).status_code
        == 409
    )
    assert send("probe", provider_id="byo").status_code == 422
    assert send("probe", provider_id="unknown").status_code == 422
    assert (
        send("probe", provider_id="hosted", material="private-test").status_code == 422
    )
    assert (
        send(
            "plan", **cloud(prompt="fake-hosted-credential", provider_id="hosted")
        ).status_code
        == 422
    )
    monkeypatch.setenv("COMMERCIAL_SLIDES_PROVIDERS", "invalid")
    assert send().json()["providers"] == []
    assert send("plan", **request()).json()["engine"] == "local"


def test_user_credential_requires_secure_request_and_explicit_consent(
    external_api, monkeypatch
):
    send, _, origin = external_api
    origin["keys"] = ["fake-user-credential"]
    for bad in [
        cloud(external_consent=False),
        cloud(external_consent=1),
        cloud(use_ai=False),
        cloud(provider_id=None),
        cloud(provider_id="hosted"),
        cloud(provider_id="not-configured"),
        cloud(base_url="https://example.org/"),
        cloud(api_key="fake-user-credential"),
        request(),
    ]:
        res = send("plan", **bad)
        assert res.status_code == 422 and "fake-user-credential" not in res.text
    assert (
        send(
            "plan", **{k: v for k, v in cloud().items() if k != "external_consent"}
        ).status_code
        == 422
    )
    origin["base"] = "http://testserver"
    assert send("probe", provider_id="byo").status_code == 400
    assert send("plan", **cloud()).status_code == 400
    origin["base"] = "https://testserver"
    origin["keys"] = ["fake-user-credential", "second-test-value"]
    assert send("probe", provider_id="byo").status_code == 400
    origin["keys"] = ["fake-user-credential"]

    def fake(profile, system, content, *, max_tokens):
        assert (
            profile.id == "byo"
            and "fake-user-credential" not in system + content + repr(profile)
        )
        if "challenge" in system:
            assert "试点" not in content and "门店" not in content
            return json.dumps({"challenge": content})
        assert len(json.loads(content)["pages"]) == 1
        return json.dumps(
            {
                "slides": [
                    {
                        "i": 1,
                        "title": "门店试点",
                        "body": ["核对原文"],
                        "speech": "请运营说明下一步。",
                        "refs": [1],
                    }
                ]
            }
        )

    monkeypatch.setattr(provider, "chat", fake)
    for base in ("https://testserver", "http://127.0.0.1"):
        origin["base"] = base
        result = send("probe", provider_id="byo")
        assert result.json() == {"ready": True, "model": "trial"}
        assert "no-store" in result.headers["cache-control"]
    response = send("plan", **cloud())
    assert response.status_code == 200 and response.json()["model_pages"] == [1]
    assert response.json()["engine"] == "api" and "credential" not in response.text
    origin["keys"] = []
    assert send("plan", **cloud()).status_code == 422


def test_provider_failures_are_sanitized_and_revocation_blocks_probe(
    external_api, monkeypatch
):
    send, _, _ = external_api
    for cause, status in [
        ("busy", 429),
        ("timeout", 502),
        ("auth", 422),
        ("sensitive", 422),
        ("service-failure-with-private-data", 502),
    ]:

        def fail(*a, reason=cause, **kw):
            raise provider.ProviderError(reason)

        monkeypatch.setattr(provider, "chat", fail)
        response = send("plan", **cloud(provider_id="hosted"))
        assert response.status_code == status
        assert all(
            v not in response.text
            for v in ("private-data", "fake-hosted-credential", "门店")
        )
    check = slides.authorize
    calls = []

    def revoke(*args):
        calls.append(1)
        if len(calls) > 1:
            raise slides.HTTPException(403, {"code": "revoked"})
        return check(*args)

    monkeypatch.setattr(slides, "authorize", revoke)
    monkeypatch.setattr(provider, "probe", lambda target: None)
    result = send("probe", provider_id="hosted")
    assert result.status_code == 403 and "ready" not in result.text


@pytest.mark.parametrize("bad", ["invalid", "incomplete"])
def test_rejected_single_page_recovers_from_source_only(external_api, monkeypatch, bad):
    send, _, _ = external_api
    calls = []

    def fail(*a, **kw):
        calls.append(1)
        if bad == "incomplete":
            raise provider.ProviderError("incomplete")
        return '{"title":"虚构承诺","blocks":[]}'

    monkeypatch.setattr(provider, "chat", fail)
    opts = {"provider_id": "hosted", "composition": "evidence"}
    material = "原件在法务部。\n需先签字再提交。"
    response = send("plan", **cloud(**opts, material=material))
    assert response.status_code == 200
    value = response.json()
    assert value["engine"] == "fallback" and value["model_pages"] == []
    assert value["craft"]["covered"] == [1, 2]
    assert value["deck"]["slides"][0]["body"] == material.splitlines()
    assert value["message"] in value["deck"]["warnings"] == value["craft"]["flags"]
    assert "未采用模型文案" in value["message"] and "虚构承诺" not in response.text
    assert calls == [1]
    assert send("plan", **cloud(**opts, material="api_key=secret")).status_code == 422
    assert calls == [1]
    assert send("plan", **cloud(**opts, material="")).status_code == 502
    assert calls == [1, 1]


def test_brand_and_proof_remain_project_bound(studio, monkeypatch):
    from test_commercial_slides_brand import template

    from app.services import commercial_slides_proof as proof

    send, revision = studio
    raw = base64.b64encode(template()).decode("ascii")
    assert send("brand", "external", lang="zh", content=raw).status_code in (403, 404)
    assert (
        send("brand", lang="zh", content=raw, revision=revision + 1).status_code == 409
    )
    assert send("brand", lang="zh", content="eHh4").status_code == 422
    r = send("brand", lang="zh", content=raw)
    assert r.status_code == 200 and "NOT_FOR_EXPORT" not in r.text
    brand = r.json()["brand"]
    assert brand["logo"] and brand["accent"] == "126F48"
    deck = send("plan", **request(use_ai=False)).json()["deck"]
    deck["brand"] = brand
    deck["slides"][0]["notes"] = "PRIVATE_SPEECH"
    captured = []

    def render(source, lang):
        captured.append(source)
        assert all(not p["notes"] for p in source["slides"])
        return {"available": False, "message": "No render", "pages": [], "changed": []}

    monkeypatch.setattr(proof, "proof", render)
    assert send("proof", "external", deck=deck).status_code in (403, 404)
    assert send("proof", deck=deck, revision=revision + 1).status_code == 409
    assert not captured
    assert send("proof", deck=deck).json()["available"] is False
    assert captured[0]["brand"] == brand
    res = send("export", deck=deck)
    assert res.status_code == 200
    back = send(
        "import", content=base64.b64encode(res.content).decode(), lang="zh"
    ).json()
    assert back["brand"] == brand and not back["slides"][0]["notes"]
    assert (
        send("plan", **request(mode="beautify", deck=deck, use_ai=False)).json()[
            "deck"
        ]["brand"]
        == brand
    )


def test_selected_master_and_single_page_treatment_survive_revise_and_export(studio):
    from test_commercial_slides_brand import deck, save
    from test_commercial_slides_design import edge, example, second_master

    send, _ = studio
    book = example()
    another = second_master(book)
    edge(another, "roundRect", "995633")
    book.slides.add_slide(another)
    response = send("brand", content=base64.b64encode(save(book)).decode(), lang="zh")
    assert response.status_code == 200 and "NOT_FOR_EXPORT" not in response.text
    (candidate,) = response.json()["alternatives"]
    assert candidate["firstPage"] == 2
    brand = candidate["brand"]
    assert brand["graphics"][0]["color"] == "995633" and brand["accent"] == "8B2650"
    spec = deck(brand)
    page = {
        **spec["slides"][0],
        "layout": "evidence",
        "body": ["产品｜版本记录", "渠道｜服务范围", "人员｜复核责任"],
    }
    spec["slides"] = [
        {**page, "locked": True, "treatment": "sectionDark"},
        {**page, "treatment": "columns"},
        {**page, "treatment": "sectionLight"},
    ]
    assert send("resume", deck=spec).json() == spec
    result = send(
        "plan",
        **request(deck=spec, mode="revise", index=1, prompt="标题改为核对服务范围"),
    )
    assert result.status_code == 200
    revised = result.json()["deck"]
    assert revised["brand"] == brand
    for i in (0, 2):
        assert revised["slides"][i] == spec["slides"][i]
    assert revised["slides"][1]["title"] == "核对服务范围"
    assert revised["slides"][1]["treatment"] == "columns"
    blob = send("export", deck=revised)
    assert blob.status_code == 200
    restored = send(
        "import", content=base64.b64encode(blob.content).decode(), lang="zh"
    )
    assert restored.json()["slides"] == revised["slides"]
    assert restored.json()["brand"] == brand
    revised["brand"]["graphics"][0]["y"] = 135
    assert send("export", deck=revised).status_code == 422
