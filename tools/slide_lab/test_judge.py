"""Offline contracts for local visual reviews; no weights, network or user files."""

from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import patch

import pytest
from PIL import Image, PngImagePlugin

from . import judge
from .judge_dino import SlideEncoder

_PROPS = {"model_alias": "qwen3.5:0.8b", "modalities": {"vision": True}}


def _fixture(color="white", label=""):
    f = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("comment", label)
    Image.new("RGB", (96, 54), color).save(f, format="PNG", pnginfo=metadata)
    return f.getvalue()


def _result(choice="A", defect_a="none", defect_b="none"):
    return {
        **dict.fromkeys((*judge._AXES, "overall"), choice),
        "defectA": defect_a,
        "defectB": defect_b,
    }


def _reply(vote):
    return {
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(vote)}}]
    }


def test_reversed_positions_and_only_stable_issues_reported():
    left, right = _fixture(), _fixture("black")
    first = {**_result("B", "tiny", "faint"), "finish": "tie"}
    second = _result("A", "none", "tiny")
    with patch.object(
        judge, "_request", side_effect=[_PROPS, _reply(first), _reply(second)]
    ) as req:
        result = judge.judge_pair(left, right, backend="llamacpp")
    assert result["choice"] == "right"
    assert result["votes"] == [-1, -1] and result["delta"] == -0.75
    assert result["issues"] == {"left": ["tiny"], "right": []}
    assert result["axes"]["finish"] is None
    inputs = [call.args[3]["messages"][0]["content"] for call in req.call_args_list[1:]]
    assert inputs[0][1] == inputs[1][3] and inputs[0][3] == inputs[1][1]


def test_ollama_requires_local_vision_support_before_asking():
    tag = {"name": "qwen3.5:0.8b"}
    for tags, details in (
        ({**tag, "remote_host": "remote"}, {}),
        (tag, {"capabilities": ["completion"]}),
        (tag, {"remote_host": "remote", "capabilities": ["vision"]}),
    ):
        with patch.object(
            judge, "_request", side_effect=[{"models": [tags]}, details]
        ) as req:
            result = judge.judge_pair(_fixture(), _fixture("blue"))
        assert result["status"] == "unavailable" and result["choice"] == "abstain"
        assert all(call.args[2] != "/api/chat" for call in req.call_args_list)


def test_no_network_or_preference_for_same_pixels_with_different_metadata():
    with patch.object(judge, "_request") as req:
        result = judge.judge_pair(
            _fixture(label="original"), _fixture(label="reviewed")
        )
    assert result["choice"] == "abstain" and result["votes"] == []
    req.assert_not_called()


def test_malformed_inputs_and_cloud_backends_never_make_requests():
    with patch.object(judge, "_request") as req:
        for opts in (
            {"model": "local:cloud"},
            {"model": "https://host/"},
            {"port": 0},
            {"timeout": float("nan")},
            {"backend": "online"},
        ):
            assert (
                judge.judge_pair(_fixture(), _fixture("red"), **opts)["status"]
                == "invalid"
            )
        assert judge.judge_pair(b"invalid", _fixture())["status"] == "invalid"
    req.assert_not_called()


@pytest.mark.parametrize(
    "objection", [_result("A"), _result("tie"), {**_result("A"), "overall": "B"}]
)
def test_order_bias_or_no_axis_support_prevents_preference(objection):
    result = judge._compare(_result("A"), objection)
    assert (
        result["status"] == "unstable"
        and result["choice"] == "abstain"
        and result["delta"] == 0
    )


def test_ties_are_valid_but_never_decisive():
    result = judge._compare(_result("tie"), _result("tie"))
    assert (
        result["status"] == "ok"
        and result["choice"] == "abstain"
        and result["delta"] == 0
    )


@pytest.mark.parametrize(
    "response",
    [
        {},
        _reply({"overall": "A"}),
        _reply({**_result(), "extra": "secret"}),
        _reply({**_result(), "defectA": "secret"}),
    ],
)
def test_schema_rejection_and_non_disclosure(response):
    with patch.object(judge, "_request", side_effect=[_PROPS, response]):
        result = judge.judge_pair(_fixture(), _fixture("black"), backend="llamacpp")
    assert result["status"] == "invalid" and "secret" not in json.dumps(result)


def test_no_partial_vote_after_timeout():
    with patch.object(
        judge, "_request", side_effect=[_PROPS, _reply(_result()), TimeoutError()]
    ):
        result = judge.judge_pair(_fixture(), _fixture("black"), backend="llamacpp")
    assert result["status"] == "unavailable" and result["votes"] == []


def test_encoder_refuses_an_unrecognized_model_before_any_inference(tmp_path):
    (tmp_path / "config.json").write_text('{"model_type":"different"}')
    with pytest.raises(ValueError, match="DINOv2"):
        SlideEncoder(tmp_path)


@pytest.mark.parametrize(
    "server",
    [
        {**_PROPS, "modalities": {"vision": False}},
        {**_PROPS, "model_alias": "unexpected"},
    ],
)
def test_llama_cpp_checks_alias_and_vision_before_sending_a_render(server):
    with patch.object(judge, "_request", return_value=server) as req:
        result = judge.judge_pair(_fixture(), _fixture("black"), backend="llamacpp")
    assert req.call_count == 1 and req.call_args.args[2] == "/props"
    assert result["status"] == "unavailable"


def test_dino_fit_refuses_equal_pairs_and_reversal_changes_sign():
    pytest.importorskip("sklearn")
    from .judge_dino import fit_pair_ranker

    with pytest.raises(ValueError):
        fit_pair_ranker([([1.0, 0.0], [1.0, 0.0])])
    rank = fit_pair_ranker([([1.0, 0.0], [0.0, 1.0]), ([0.2, 0.9], [0.1, 0.8])])
    assert rank([1.0, 0.0], [0.0, 1.0]) > 0
    assert rank([1.0, 0.0], [0.0, 1.0]) == -rank([0.0, 1.0], [1.0, 0.0])


def test_duplicate_json_keys_never_count_as_a_vote():
    response = _reply(_result())
    message = response["choices"][0]["message"]
    message["content"] = '{"overall":"B",' + message["content"][1:]
    with patch.object(judge, "_request", side_effect=[_PROPS, response]):
        assert (
            judge.judge_pair(_fixture(), _fixture("black"), backend="llamacpp")[
                "status"
            ]
            == "invalid"
        )


def test_metadata_removed_and_oversized_or_tiny_png_rejected():
    import base64

    png = base64.b64decode(judge._png(_fixture(label="sensitive")))
    assert b"sensitive" not in png
    for geometry in [(10, 10), (8193, 32)]:
        b = BytesIO()
        Image.new("RGB", geometry).save(b, format="PNG")
        with pytest.raises(ValueError, match="geometry"):
            judge._png(b.getvalue())


def test_grouped_holdout_excludes_shared_pages_subjects_and_images():
    pytest.importorskip("sklearn")
    from .judge_dino import holdout_margins

    a = (("a", 1), [1, 0], [0, 1])
    b = (("b", 2), [1, 0], [0, 0.2])
    c = (("a", 2), [0.8, 0], [0, 0.4])
    d = (("b", 1), [0.7, 0], [0, 0.1])
    result = holdout_margins([a, b, c, d])
    assert result[:2] == [None, None]
    assert result[2] > 0 and result[3] > 0
    with pytest.raises(ValueError):
        holdout_margins([a, (("x",), [0, 1], [1, 0])])
