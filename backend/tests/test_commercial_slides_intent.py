"""Guarded slide intent routing, no real archive, network or local checkpoint."""

import pytest

from app.services import commercial_slides_intent as intent


@pytest.fixture(autouse=True)
def default_mode(monkeypatch):
    monkeypatch.delenv("ANTIFOMO_SLIDES_BGE_DIR", raising=False)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("燃气巡检系统端、边、云分别部署了什么", "layers"),
        ("从选车开始一步一步说到还车和结清费用", "journey"),
        ("发电收益达标与否要对照哪几张电表读数", "evidence"),
        ("保留这份母版原有的颜色", None),
        ("全篇翻译成英文", None),
        ("甲" * 300, None),
        ("how to show the architecture", None),
    ],
)
def test_offline_suggestions(text, expected, monkeypatch):
    def forbidden(*_):
        pytest.fail("default mode must not call a transformer")

    monkeypatch.setattr(intent, "_semantic", forbidden)
    assert intent.suggest(text) == expected


def test_local_checkpoint_mismatch_uses_lightweight_fallback(tmp_path, monkeypatch):
    (tmp_path / "model.safetensors").write_bytes(b"wrong")
    monkeypatch.setenv("ANTIFOMO_SLIDES_BGE_DIR", str(tmp_path))
    assert intent.suggest("燃气巡检系统端、边、云分别部署了什么") == "layers"


def test_prototype_rejection_is_final(monkeypatch):
    monkeypatch.setenv("ANTIFOMO_SLIDES_BGE_DIR", "configured")
    monkeypatch.setattr(intent, "_semantic", lambda *_: [0.79, 0.79, 0.78])
    assert intent.suggest("燃气巡检系统端、边、云分别部署了什么") is None
    monkeypatch.setattr(intent, "_semantic", lambda *_: [0.75, 0.92, 0.74])
    assert intent.suggest("燃气巡检系统端、边、云分别部署了什么") == "journey"


def test_missing_artifact_is_safe(monkeypatch):
    def absent():
        raise FileNotFoundError

    monkeypatch.setattr(intent, "_parameters", absent)
    assert intent.suggest("燃气巡检系统端、边、云分别部署了什么") is None


def test_nonfinite_scores_are_rejected():
    assert intent._decision([float("nan"), 0.1, 0.9], [0.8, 0.1]) is None
