"""No model server, private content or browser required for these tests."""

import json
from copy import deepcopy

import pytest

from app.services import commercial_slides_planner as planner


def draft(**options):
    req = {
        "mode": "create",
        "lang": "zh",
        "theme": "azure",
        "count": 0,
        "prompt": "给售前做一份 4 页《门店服务台试点》方案",
        "material": "现状需要更换窗口。\n\n试点仅覆盖 5 家门店。\n目标是缩短服务等待。",
        "use_ai": False,
    }
    return planner.plan({**req, **options})


def test_route_size_and_source_references(monkeypatch):
    monkeypatch.setattr(
        planner.ollama, "configured", lambda: pytest.fail("opt-in only")
    )
    result = draft()
    d = result["deck"]
    assert result["engine"] == "local" and result["route"] == "试点验证"
    assert d["title"] == "门店服务台试点" and len(d["slides"]) == 4
    assert d["slides"][0]["layout"] == "cover"
    assert d["slides"][-1]["layout"] == "action"
    matched = next(p for p in d["slides"] if "试点仅覆盖 5 家门店。" in p["body"])
    assert "3" in matched["source"]
    assert all(p["notes"] for p in d["slides"])
    assert (
        draft(prompt="Technical design", lang="en", count=16)["route"]
        == "Technical design"
    )


def test_long_input_is_not_silently_cut_or_repeated():
    d = draft(count=16, material="x" * 12000)["deck"]
    assert len(d["slides"]) == 16
    assert len({p["title"] for p in d["slides"]}) == 16
    assert d["warnings"] and not any(p["source"] for p in d["slides"])


def test_beautify_preserves_original_and_locks(monkeypatch):
    monkeypatch.setattr(
        planner.ollama, "configured", lambda: pytest.fail("visual only")
    )
    original = draft()["deck"]
    original["slides"][0]["locked"] = True
    original["slides"][1].update(layout="brief", body=["甲", "乙"])
    before = deepcopy(original)
    d = draft(mode="beautify", deck=original, theme="jade", use_ai=True)["deck"]
    assert d["slides"][0] == original["slides"][0] and d["theme"] == original["theme"]
    assert d["slides"][1] == {**original["slides"][1], "layout": "compare"}
    assert original == before


def test_scoped_revision_does_not_drop_numbers_notes_or_citations():
    d = draft()["deck"]
    d["slides"][1].update(
        body=["试点仅覆盖 5 家门店，汇总结果，交由主管确认"],
        source="测试记录",
        image="unchanged",
    )
    out = draft(
        mode="revise",
        deck=d,
        index=1,
        prompt="改成三步流程，保留原文中的数字",
        theme="jade",
    )["deck"]
    page = out["slides"][1]
    assert page["layout"] == "flow" and len(page["body"]) == 3
    assert "".join(page["body"]) == d["slides"][1]["body"][0]
    assert page["source"] == "测试记录" and page["image"] == "unchanged"
    assert out == {**d, "slides": [d["slides"][0], page, *d["slides"][2:]]}
    d["slides"][1]["locked"] = True
    assert draft(mode="revise", deck=d, index=1, prompt="改成双栏")["deck"] == d
    with pytest.raises(ValueError):
        draft(mode="revise", deck=d, index=-1)


@pytest.fixture
def fake(monkeypatch):
    config = ("fictional:tiny", "a" * 64)
    monkeypatch.setattr(planner.ollama, "configured", lambda: config)
    calls = []
    change = []

    def run(path, payload=None):
        calls.append((path, payload))
        if path == "/api/tags":
            return {
                "models": [
                    {
                        "name": config[0],
                        "digest": config[1],
                        "details": {"format": "gguf"},
                    }
                ]
            }
        if path == "/api/show":
            return {"model_info": {"mock.context_length": 8192}}
        assert path == "/api/chat"
        assert payload["stream"] is False and "tools" not in payload
        data = {
            "speech": "请大家看一下这个例子。我们可以从这里开始讨论。",
            "title": "门店服务从现场问题入手",
            "body": "请门店负责人确认流程",
        }
        for fn in change:
            fn(data)
        return {
            "model": config[0],
            "done": True,
            "done_reason": "stop",
            "message": {"content": json.dumps(data)},
        }

    monkeypatch.setattr(planner.ollama, "_request", run)
    return calls, change


def test_local_model_generates_speech_and_body_but_cannot_remove_source_lines(fake):
    result = draft(use_ai=True)
    assert result["engine"] == "ollama"
    assert [x[0] for x in fake[0]] == [
        "/api/tags",
        "/api/show",
        "/api/chat",
        "/api/chat",
        "/api/chat",
        "/api/tags",
    ]
    slides = result["deck"]["slides"]
    assert any("试点仅覆盖 5 家门店。" in p["body"] for p in slides)
    assert any("请门店负责人确认流程" in s for p in slides for s in p["body"])
    assert any("这里开始讨论" in p["notes"] for p in slides)


def test_only_selected_slide_text_enters_the_model(fake):
    d = draft()["deck"]
    d["slides"][1].update(
        title="查找政策",
        body=["门店答错问题"],
        notes="speaker_private",
        source="doc_private",
        image="image_private",
    )
    d["slides"][2].update(title="locked_private", locked=True)
    r = draft(use_ai=True, mode="revise", deck=d, index=1, prompt="改写要点")
    assert r["engine"] == "ollama"
    assert "_private" not in repr(fake[0])
    page = r["deck"]["slides"][1]
    assert page["body"] == ["请门店负责人确认流程"]
    assert page["notes"].startswith("speaker_private")
    assert page["source"] == "doc_private" and page["image"] == "image_private"
    assert r["deck"]["slides"][2] == d["slides"][2]


@pytest.mark.parametrize(
    "bad", ["已验收", "收益提升 85%", "合计 672 元", "正式签署 https://example.invalid"]
)
def test_rejects_ungrounded_machine_output_atomically(fake, bad):
    fake[1].append(lambda data: data.update(speech=bad))
    r = draft(use_ai=True)
    assert r["engine"] == "fallback" and r["deck"] == draft()["deck"]


def test_timeout_redacted_and_semaphore_released(fake):
    def fail(data):
        raise planner.ollama.Unavailable("redacted detail")

    fake[1].append(fail)
    r = draft(use_ai=True)
    assert r["engine"] == "fallback" and "redacted" not in r["message"]
    fake[1].clear()
    assert draft(use_ai=True)["engine"] == "ollama"


def test_explicit_copy_edits_do_not_touch_adjacent_content_or_call_a_model(fake):
    d = draft()["deck"]
    page = d["slides"][1]
    r = draft(
        mode="revise", deck=d, index=1, prompt="标题改为《营业厅知识检索》", use_ai=True
    )
    assert r["deck"]["slides"][1] == {**page, "title": "营业厅知识检索"}
    page["body"] = ["先拿到台账，再抽样"]
    r = draft(
        mode="revise", deck=d, index=1, prompt="把“台账”改为“收款单”", use_ai=True
    )
    assert r["deck"]["slides"][1] == {**page, "body": ["先拿到收款单，再抽样"]}
    assert not fake[0]


def test_script_only_and_feedback_are_distinct(fake):
    d = draft()["deck"]
    r = draft(mode="revise", deck=d, index=2, prompt="只改讲稿", use_ai=True)
    assert r["engine"] == "ollama" and "仅参与第 3 页" in r["message"]
    revised = r["deck"]["slides"][2]
    assert revised["notes"].startswith(d["slides"][2]["notes"])
    assert {**revised, "notes": d["slides"][2]["notes"]} == d["slides"][2]
    assert (
        "全稿"
        in draft(mode="rewrite", deck=d, prompt="精简表述", use_ai=True)["message"]
    )


def test_long_model_pass_reports_only_changed_slides(fake):
    r = draft(use_ai=True, count=16)
    assert "2, 3, 4, 5, 6, 7 页" in r["message"]
    assert len([x for x in fake[0] if x[0] == "/api/chat"]) == 6


def test_unsupported_amounts_and_approvals_cannot_replace_qualified_figures(fake):
    d = draft()["deck"]
    d["slides"][1].update(title="尚未通过审核", body=["仅试点 100 万元"])
    r = draft(use_ai=True, mode="revise", deck=d, index=1, prompt="简短易懂")
    assert r["deck"]["slides"][1]["body"] == ["仅试点 100 万元"]
    assert r["deck"]["slides"][1]["title"] == "尚未通过审核"


@pytest.mark.parametrize(
    ("prompt", "count"),
    [("十二页销售汇报", 12), ("A five-slide proposal", 5), ("准备 15 页建议", 15)],
)
def test_natural_page_count(prompt, count):
    assert len(draft(prompt=prompt)["deck"]["slides"]) == count


def test_secrets_never_enter_chat(fake):
    r = draft(prompt="password=" + "example" + " 5 页", use_ai=True)
    assert not fake[0] and r["engine"] == "fallback"


@pytest.mark.parametrize("instruction", ["只改标题，让它更精简", "Edit the title only"])
def test_title_only_changes_nothing_else(fake, instruction):
    deck = draft()["deck"]
    before = deepcopy(deck)
    result = draft(deck=deck, mode="revise", index=0, prompt=instruction, use_ai=True)
    assert result["engine"] == "ollama"
    before["slides"][0]["title"] = "门店服务从现场问题入手"
    assert result["deck"] == before


def test_keep_existing_title_when_rewriting(fake):
    deck = draft()["deck"]
    deck["slides"][1]["title"] = "关于现场支持的相关内容"
    result = draft(deck=deck, mode="rewrite", prompt="保留标题，润色正文", use_ai=True)
    assert result["deck"]["slides"][1]["title"] == "关于现场支持的相关内容"


def test_invalid_page_does_not_discard_other_valid_slides(fake):
    def inject(data):
        if len([p for p, _ in fake[0] if p == "/api/chat"]) == 2:
            data["title"] = "已经实现增长 200%"

    fake[1].append(inject)
    result = draft(use_ai=True)
    assert "仅参与第 2, 4 页" in result["message"]
    assert result["deck"]["slides"][2] == draft()["deck"]["slides"][2]
