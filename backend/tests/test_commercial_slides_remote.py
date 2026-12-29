"""Scope, provenance and fallback checks for an explicitly selected remote writer."""

import json
from copy import deepcopy

import pytest

from app.services import commercial_slides_provider as api
from app.services import commercial_slides_remote as remote


def create(**options):
    return {
        "mode": "create",
        "count": 2,
        "prompt": "给运营负责人准备试点方案",
        "material": "店长核对退款流程\n\n服务台保留原文\n请提醒渠道负责人补件",
        "use_ai": True,
        "lang": "zh",
        "theme": "jade",
        **options,
    }


def revise(**changes):
    def page(title, locked=False):
        return {
            "title": title,
            "body": ["店长核对原文", "运营更新制度"],
            "notes": "内部讲稿",
            "source": "内部出处",
            "image": "private-image",
            "locked": locked,
            "layout": "brief",
        }

    return create(
        mode="revise",
        index=1,
        deck={
            "title": "勿传整稿名称",
            "slides": [page("已锁页", True), page("本次页面"), page("其他可编辑页")],
            "theme": "jade",
            "warnings": ["内部批注"],
        },
    ) | {"prompt": "润色本页", "material": "旧稿输入材料", **changes}


def suggestion(i, **fields):
    return {
        "i": i,
        "title": "先核对制度版本",
        "body": ["确认适用制度", "安排复测"],
        "speech": "请店长和我们一起核对原文。",
        "layout": "compare",
        "refs": [],
        **fields,
    }


@pytest.fixture
def writer(monkeypatch):
    monkeypatch.setenv(
        "COMMERCIAL_SLIDES_PROVIDERS",
        json.dumps(
            [
                {
                    "id": "trial",
                    "label": "Synthetic",
                    "model": "simulator",
                    "base_url": "https://demo.example.org/v1",
                }
            ]
        ),
    )
    monkeypatch.setattr(api, "_send", lambda *a: pytest.fail("unexpected transport"))
    monkeypatch.setattr(
        remote.local.ollama, "configured", lambda: pytest.fail("unexpected local model")
    )
    profile = api.resolve("trial", "fictional-credential")
    calls = []

    def run(req, *rows, raw=None):
        def fake(selected, system, content, *, max_tokens):
            assert selected is profile
            assert "fictional-credential" not in system + content
            assert 0 < max_tokens <= 16384
            calls.append(json.loads(content))
            return json.dumps({"slides": rows}) if raw is None else raw

        monkeypatch.setattr(api, "chat", fake)
        return remote.plan(req, profile)

    return run, calls


def test_source_line_numbers_deduplication_and_missing_evidence(writer):
    run, calls = writer
    r = run(create(), suggestion(1, refs=[1, 1]), suggestion(2, refs=[3]))
    assert calls[0]["source_lines"] == {
        "1": "店长核对退款流程",
        "3": "服务台保留原文",
        "4": "请提醒渠道负责人补件",
    }
    assert r["engine"] == "api" and r["model_pages"] == [1, 2]
    assert r["deck"]["title"] == r["deck"]["slides"][0]["title"]
    assert [p["source"] for p in r["deck"]["slides"]] == [
        "所附材料 · 第 1 行",
        "所附材料 · 第 3 行",
    ]
    assert len(r["deck"]["warnings"]) == 1 and r["deck"]["warnings"][0].endswith("4")
    assert "Synthetic" in r["message"]


def test_selective_edit_uses_original_page_number_and_sends_only_page_copy(writer):
    run, calls = writer
    req = revise()
    initial = deepcopy(req)
    r = run(req, suggestion(2))
    assert req == initial and r["model_pages"] == [2]
    sent = calls[0]
    assert sent["source_lines"] == {}
    assert sent["pages"] == [
        {
            "i": 2,
            "title": "本次页面",
            "layout": "brief",
            "body": ["店长核对原文", "运营更新制度"],
        }
    ]
    packet = json.dumps(sent, ensure_ascii=False)
    for text in (
        "旧稿输入材料",
        "内部",
        "private-image",
        "勿传整稿名称",
        "已锁页",
        "其他可编辑页",
    ):
        assert text not in packet
    before = req["deck"]["slides"]
    after = r["deck"]["slides"]
    assert after[0] == before[0] and after[2] == before[2]
    assert after[1]["notes"].startswith("内部讲稿\n建议讲稿")
    assert after[1]["source"] == "内部出处" and after[1]["image"] == "private-image"


def test_rewrite_skips_locked_page_in_both_directions(writer):
    run, calls = writer
    req = revise(mode="rewrite", index=None)
    r = run(req, suggestion(2), suggestion(3))
    assert r["model_pages"] == [2, 3] and [p["i"] for p in calls[0]["pages"]] == [2, 3]
    assert r["deck"]["slides"][0] == req["deck"]["slides"][0]
    with pytest.raises(api.ProviderError, match="^invalid$"):
        run(req, suggestion(1), suggestion(2))


@pytest.mark.parametrize(
    "change",
    [
        {"refs": [2]},
        {"refs": [True]},
        {"refs": [-1]},
        {"refs": ["1"]},
        {"refs": {}},
        {"title": "节省了 95% 的成本"},
        {"body": ["已完成验收"]},
        {"body": []},
        {"speech": "token: synthetic"},
        {"title": "<script>"},
        {"body": ["http://example.invalid"]},
        {"speech": "请访问\x00"},
    ],
)
def test_invalid_slide_keeps_local_page_without_discarding_approved_sibling(
    writer, change
):
    run, _ = writer
    req = create()
    local = remote.local.plan({**req, "use_ai": False})
    r = run(req, suggestion(1, **change), suggestion(2, refs=[3]))
    assert r["engine"] == "api" and r["model_pages"] == [2]
    assert r["deck"]["slides"][0] == local["deck"]["slides"][0]
    assert r["deck"]["slides"][1]["title"] == "先核对制度版本"


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        '["slides"]',
        '{"slides":null}',
        '{"slides":[{"i":1}]}',
        '{"slides":[{"i":true},{"i":2}]}',
        '{"slides":[{"i":1},{"i":1}]}',
        '{"slides":[{"i":2},{"i":1}]}',
        '{"slides":[{"i":0,"i":1},{"i":2}]}',
    ],
)
def test_no_success_when_order_or_numbering_ambiguous(writer, raw):
    with pytest.raises(api.ProviderError, match="^invalid$"):
        writer[0](create(), raw=raw)


def test_reject_all_invalid_and_unknown_refs_on_revisions(writer):
    run, _ = writer
    with pytest.raises(api.ProviderError, match="^invalid$"):
        run(revise(), suggestion(2, refs=[1]))
    with pytest.raises(api.ProviderError, match="^invalid$"):
        run(create(), suggestion(1, refs=[2]), suggestion(2, refs=[2]))


@pytest.mark.parametrize("prompt,field", [("只改标题", "title"), ("只补讲稿", "notes")])
def test_scope_constrained_even_when_model_changes_ignored_fields(
    writer, prompt, field
):
    req = revise(prompt=prompt)
    update = writer[0](req, suggestion(2))["deck"]["slides"][1]
    original = req["deck"]["slides"][1]
    assert {k for k, v in update.items() if v != original[k]} == {field}


def test_edit_keeps_numbers_and_qualifications_when_model_drops_them(writer):
    req = revise()
    original = req["deck"]["slides"][1]
    original.update(title="尚未通过验收", body=["仅试点 2 家门店"])
    r = writer[0](req, suggestion(2))
    revised = r["deck"]["slides"][1]
    assert revised["title"] == original["title"] and revised["body"] == original["body"]
    assert revised["notes"] != original["notes"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": "beautify", "index": None},
        {"prompt": "标题改为调整退款方式"},
        {"prompt": "‘原文’替换为‘条款’"},
        {"prompt": "只改版式，保留原文"},
    ],
)
def test_no_model_for_explicit_local_operations(writer, kwargs):
    run, calls = writer
    assert run(revise(**kwargs))["engine"] == "local"
    assert not calls


def test_no_transport_for_secret_like_data_or_oversized_requests(writer):
    run, calls = writer
    edit = revise()
    edit["deck"]["slides"][1]["body"] = ["X-Api-Key: simulated"]
    for req in (
        create(material="authorization: synthetic"),
        create(prompt="password: simulated"),
        edit,
    ):
        with pytest.raises(api.ProviderError, match="^sensitive$"):
            run(req)
    page = edit["deck"]["slides"][1]
    page.update(title="📄" * 90, body=["📄" * 140] * 6)
    edit["deck"]["slides"] = [deepcopy(page) for _ in range(32)]
    edit.update(mode="rewrite", index=None)
    with pytest.raises(api.ProviderError, match="^budget$"):
        run(edit)
    assert not calls
