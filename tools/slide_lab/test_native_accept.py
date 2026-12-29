"""Synthetic, headless tests. Native acceptance is separately opt-in."""

import json
import subprocess
from zipfile import ZipFile

import pytest

from . import native_accept as native


def deck(tmp_path):
    path = tmp_path / "personal-name.pptx"
    with ZipFile(path, "w") as doc:
        doc.writestr(
            "ppt/slides/slide1.xml",
            """<p:sld xmlns:p="urn:ppt" xmlns:a="urn:drawing"><p:spTree>
            <p:nvGrpSpPr/><p:grpSpPr/><p:grpSp><p:sp/></p:grpSp>
            <p:sp><a:t>private-customer</a:t></p:sp>
            <p:cxnSp><a:prstDash val="dash"/><a:tailEnd type="triangle"/></p:cxnSp>
            </p:spTree></p:sld>""",
        )
    return path


def test_preflight_is_read_only(tmp_path, monkeypatch):
    src = deck(tmp_path)
    monkeypatch.setattr(native, "preflight", lambda bundle: "test")
    result = native.inspect_sample(src, tmp_path)
    assert result["status"] == "preflight_only"
    assert not result["native_roundtrip"]
    assert list(tmp_path.iterdir()) == [src]
    assert "private-customer" not in json.dumps(result)
    assert src.name not in json.dumps(result)
    assert result["structure"] == {
        "slides": 1,
        "objects": 3,
        "groups": 1,
        "connectors": 1,
        "one_way": 1,
        "dashed": 1,
        "text_index": 2,
        "edited": False,
    }


@pytest.mark.parametrize(
    "name,body",
    [
        ("ppt/vbaProject.bin", b""),
        ("ppt/embeddings/image.bin", b""),
        ("foo.rels", b'<rels><rel TargetMode="External"/></rels>'),
        ("foo.rels", b'<rels><rel Target="https://example.test"/></rels>'),
    ],
)
def test_reject_before_preflight(tmp_path, monkeypatch, name, body):
    src = deck(tmp_path)
    with ZipFile(src, "a") as doc:
        doc.writestr(name, body)
    monkeypatch.setattr(native, "preflight", lambda bundle: pytest.fail())
    result = native.inspect_sample(src, tmp_path, execute=True)
    assert result["status"] == "blocked"
    assert result["reason"] in ("external_link", "embedded_content")
    assert result["source_unchanged"]


def test_block_if_symlink(tmp_path):
    src = deck(tmp_path)
    link = tmp_path / "link.pptx"
    link.symlink_to(src)
    assert native.inspect_sample(link, tmp_path, True)["reason"] == "source_type"


def test_timeout_redacted(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private location", 42)

    monkeypatch.setattr(native.subprocess, "run", timeout)
    with pytest.raises(native.Blocked, match="^timeout_check_dialog$"):
        native.command("unused")


def test_no_cleanup_automation_after_native_timeout(tmp_path, monkeypatch):
    src = deck(tmp_path)
    monkeypatch.setattr(native, "preflight", lambda bundle: "16")
    monkeypatch.setattr(native.time, "sleep", lambda _secs: None)
    states = iter([2, 2, 3])
    monkeypatch.setattr(native, "state", lambda: next(states))
    calls = []

    def command(*args):
        calls.append(args)
        if args[0] == "/usr/bin/osascript":
            raise native.Blocked("native_error_-1712")
        return ""

    monkeypatch.setattr(native, "command", command)
    result = native.inspect_sample(src, tmp_path, True)
    assert result["reason"] == "native_error_-1712"
    assert not result["native_roundtrip"]
    assert len(calls) == 2
    assert calls[0][1] == "-g"
    assert calls[0][-1] != src and calls[0][-1].name.startswith("af-check-")
    assert calls[-1][2] == "inspect"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        ("private-name (-1712)", "native_error_-1712"),
        ("private-name", "native_error_unknown"),
    ],
)
def test_native_error_redacted(monkeypatch, error, reason):
    proc = subprocess.CompletedProcess([], 1, stderr=error)
    monkeypatch.setattr(native.subprocess, "run", lambda *args, **kwargs: proc)
    with pytest.raises(native.Blocked) as exc:
        native.command("unused")
    assert str(exc.value) == reason


def test_detect_isolated_punctuation_and_empty_text_layer():
    content = """<html xmlns="https://example.test">
    <page><line><word>完整。</word></line><line><word>。</word></line>
    <line><word>3月</word><word>12日。</word></line></page>
    <page><line><word>3月12日</word></line></page><page/></html>"""
    assert native.line_review(content) == (
        3,
        [
            {"page": 1, "orphan_marks": 1, "date_periods": 1},
            {"page": 3, "orphan_marks": 0, "date_periods": 0, "no_text_layer": 1},
        ],
    )


def test_source_changed_cannot_pass(tmp_path, monkeypatch):
    src = deck(tmp_path)
    monkeypatch.setattr(native, "preflight", lambda bundle: "test")

    def simulate_external_edit(copy, report, original, measure):
        assert copy != src and original is None
        src.write_bytes(b"new test content")
        report["native_roundtrip"] = True

    monkeypatch.setattr(native, "roundtrip", simulate_external_edit)
    report = native.inspect_sample(src, tmp_path, True)
    assert report["reason"] == "source_changed"
    assert not report["native_roundtrip"]


@pytest.mark.parametrize("probe", [(1, 0), (1, 1), (1, 3), (2, 2)])
def test_invalid_text_probe_is_rejected_before_open(tmp_path, monkeypatch, probe):
    src = deck(tmp_path)
    monkeypatch.setattr(native, "preflight", lambda bundle: pytest.fail())
    report = native.inspect_sample(src, tmp_path, True, measure=[probe])
    assert report["reason"] == "invalid_text_probe"


def test_native_measurements_and_export_are_distinct(tmp_path, monkeypatch):
    src = deck(tmp_path)
    monkeypatch.setattr(native, "preflight", lambda bundle: "16")
    monkeypatch.setattr(native.time, "sleep", lambda _: None)
    underlying = native.structure
    files = []

    def structure(path, *args):
        result = underlying(path, *args)
        return {**result, "edited": path != src}

    monkeypatch.setattr(native, "structure", structure)
    count = 0
    monkeypatch.setattr(native, "state", lambda: count)

    def command(*args):
        nonlocal count
        if args[0] == "/usr/bin/open":
            assert args[-1] != src
            files.append(args[-1])
            count += 1
            return ""
        assert args[3] == files[-1]
        if args[2] == "inspect":
            return "1, 3, " + ("false" if len(files) == 1 else "true") + ", false"
        if args[2] == "measure":
            assert args[-2:] == (1, 2)
            return "2, 264, 33, 252"
        if args[2] == "close":
            count -= 1
            return "closed"
        if args[2] == "edit":
            return "saved"
        if args[2] == "pdf":
            assert files[0] == files[1] != files[2]
            assert args[-1].name == files[2].name + ".pdf"
            return "exported"
        pytest.fail()

    monkeypatch.setattr(native, "command", command)
    monkeypatch.setattr(
        native, "verify_pdf", lambda *_: {"issues": [{"page": 1, "orphan_marks": 1}]}
    )
    report = native.inspect_sample(src, tmp_path, True, True, [(1, 2)])
    assert report["native_roundtrip"]
    assert report["measure"][0]["lines"] == 2
    assert report["reason"] == "visual_review_required"
    assert report["source_unchanged"]
    assert count == 0
