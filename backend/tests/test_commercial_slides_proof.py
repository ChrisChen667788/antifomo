"""Rendered office diagnostics and privacy/quality gates, using synthetic copy."""

import base64
import json
import os
import subprocess
from copy import deepcopy
from io import BytesIO
from time import monotonic

import pytest
from defusedxml.ElementTree import fromstring
from PIL import Image

from app.services import commercial_slides_proof as proof


def _deck():
    page = {
        "layout": "brief",
        "title": "如何确认退款流程合规？",
        "body": ["核对资料｜查阅制度原文，确认适用", "执行复核｜由门店负责人确认范围"],
        "source": "演练材料",
        "notes": "PRIVATE_SPEAKER_COPY",
        "locked": False,
        "image": "",
        "transition": "fade",
    }
    return {
        "title": "Pilot",
        "theme": "azure",
        "warnings": [],
        "slides": [page, {**page, "locked": True}],
    }


def _report(score, *flags):
    return proof._Report(
        {"score": score, "issues": list(flags)}, f"preview{score}", set(flags)
    )


@pytest.fixture
def stub_tools(monkeypatch):
    monkeypatch.setattr(
        proof, "_tools", lambda: proof._Tools("office", "bitmap", "words")
    )


def test_missing_tools_never_receive_a_deck(monkeypatch):
    monkeypatch.setenv("AF_SLIDES_SOFFICE", "non-absolute")
    monkeypatch.setattr(proof.office, "export_pptx", lambda _: pytest.fail("exported"))
    result = proof.proof(_deck(), "en")
    assert not result["available"] and "Poppler" in result["message"]
    assert not result["changed"] and not result["pages"]


def test_busy_worker_rejects_without_export(stub_tools):
    with proof._SLOT:
        status = proof.proof(_deck())
        assert not status["available"] and "稍后" in status["message"]


def test_environment_and_expired_deadline(monkeypatch, tmp_path):
    records = []

    class Child:
        def __init__(self, command, **kwargs):
            records.append((command, kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def wait(self, timeout):
            assert 0 < timeout <= 35
            return 0

    monkeypatch.setenv("AF_PROOF_PRIVATE_TEST", "SENTINEL")
    monkeypatch.setattr(subprocess, "Popen", Child)
    proof._run(["only", "literal; argument"], tmp_path, monotonic() + 70)
    [(command, params)] = records
    assert command == ["only", "literal; argument"]
    assert not params.get("shell")
    assert params["env"]["HOME"] == params["env"]["TMPDIR"] == str(tmp_path)
    assert "AF_PROOF_PRIVATE_TEST" not in params["env"]
    assert params["start_new_session"] and params["stderr"] == subprocess.DEVNULL
    with pytest.raises(proof._Unavailable):
        proof._run(["expired"], tmp_path, monotonic() - 2)
    assert len(records) == 1


def test_timeout_kills_only_private_child_group(monkeypatch, tmp_path):
    killed = []

    class Child:
        pid = 123456

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def wait(self, timeout):
            raise subprocess.TimeoutExpired([], timeout)

    monkeypatch.setattr(subprocess, "Popen", lambda *_args, **_kw: Child())
    monkeypatch.setattr(
        proof.os, "killpg", lambda pid, sig: killed.append(pid), raising=False
    )
    with pytest.raises(proof._Unavailable):
        proof._run(["timeout"], tmp_path, monotonic() + 3)
    assert killed == [Child.pid]


def test_only_layout_changes_rechecked_without_modifying_deck(monkeypatch, stub_tools):
    deck = _deck()
    deck["brand"] = {"test": "preserved"}
    snapshot = deepcopy(deck)
    attempts = []

    def render(current, *_):
        attempts.append(deepcopy(current))
        return [
            _report(91, "weight") if p["layout"] == "brief" else _report(100)
            for p in current["slides"]
        ]

    monkeypatch.setattr(proof, "_render", render)
    output = proof.proof(deck)
    assert deck == snapshot == attempts[0] and len(attempts) == 2
    revised = deepcopy(snapshot)
    revised["slides"][0]["layout"] = "evidence"
    assert attempts[1] == revised
    assert output["available"] and output["changed"] == [0]
    changed, locked = output["pages"]
    assert changed["revised"] == "preview100" and changed["preview"] == "preview91"
    assert changed["before"]["score"] < changed["after"]["score"]
    assert locked["before"] == locked["after"] and not locked["revised"]
    assert "PRIVATE_SPEAKER_COPY" not in json.dumps(output)


@pytest.mark.parametrize(
    "fields",
    [
        {"layout": "cover"},
        {"chart": {"kind": "line"}},
        {"image": "data"},
        {"locked": True},
        {"body": ["Single"]},
    ],
)
def test_protected_visuals_assessed_only(fields):
    page = {**_deck()["slides"][0], **fields}
    assert proof._candidate(page, _report(72, "edge")) == page["layout"]


@pytest.mark.parametrize(
    "candidate",
    [
        _report(80, "dense"),
        _report(88, "weight"),
        _report(99, "small"),
        _report(96, "overlap"),
        _report(97, "text"),
        _report(96, "edge"),
        _report(95, "faint"),
    ],
)
def test_no_new_problems_no_cosmetic_or_risky_wins(candidate):
    assert not proof._better(
        _report(85, "weight", "text", "overlap", "edge", "faint"), candidate
    )


def test_failed_second_pass_returns_original_and_releases_worker(
    stub_tools, monkeypatch
):
    attempts = 0

    def unreliable(*_args):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return [_report(91, "weight"), _report(100)]
        raise OSError("not-for-the-client")

    monkeypatch.setattr(proof, "_render", unreliable)
    first = proof.proof(_deck(), "en")
    assert (
        first["available"] and not first["changed"] and "original" in first["message"]
    )
    second = proof.proof(_deck(), "en")
    assert attempts == 3 and not second["available"]
    assert "not-for-the-client" not in json.dumps([first, second])


def test_only_newly_generated_files_and_no_notes_pass_to_renderer(
    stub_tools, monkeypatch
):
    original = proof.office.export_pptx
    captured = []
    directories = []

    def observe(deck, **kwargs):
        captured.append(deck)
        return original(deck, **kwargs)

    def stop(args, root, deadline):
        directories.append(root)
        assert f"-env:UserInstallation={(root / 'profile').as_uri()}" in args
        assert (root / "review.pptx").is_file()
        assert args[-1] == "review.pptx" and "--headless" in args
        raise proof._Unavailable

    monkeypatch.setattr(proof.office, "export_pptx", observe)
    monkeypatch.setattr(proof, "_run", stop)
    deck = _deck()
    assert not proof.proof(deck)["available"]
    assert all(not p["notes"] for p in captured[0]["slides"])
    assert deck["slides"][0]["notes"]
    assert not directories[0].exists()


def test_body_hierarchy_rendered_text_coverage_and_collisions():
    page = _deck()["slides"][0]
    image = BytesIO()
    Image.new("RGB", (768, 432), "white").save(image, format="PNG")
    xml = fromstring(f"""<page xmlns="{proof._NS[1:-1]}" width="960" height="540">
    <word xMin="12" yMin="48" xMax="415" yMax="74">Title</word>
    <word xMin="12" yMin="52" xMax="415" yMax="76">Missing</word>
    <word xMin="14" yMin="533" xMax="200" yMax="544">Edges</word>
    </page>""")
    measured = proof._measure(page, xml, (12, [10, 10]), image.getvalue(), True)
    assert {"hierarchy", "edge", "text", "overlap", "faint", "small"} <= measured.flags
    assert measured.stats["collisions"] == 1
    assert measured.stats["hierarchy"] == 1.2
    assert proof._overlaps([(0, 0, 75, 24), (0, 20, 75, 45), (75, 20, 121, 45)]) == 0


@pytest.mark.parametrize("failure", ["no_output", "empty", "process_error"])
def test_missing_impress_fails_before_poppler(stub_tools, monkeypatch, failure):
    calls = []

    def convert(args, root, deadline):
        calls.append(args[0])
        assert args[args.index("--convert-to") + 1] == "pdf:impress_pdf_Export"
        if failure == "empty":
            (root / "review.pdf").touch()
        elif failure == "process_error":
            raise OSError("PRIVATE_PATH")

    monkeypatch.setattr(proof, "_run", convert)
    for language in ("zh", "en"):
        result = proof.proof(_deck(), language)
        assert not result["available"] and not result["pages"] and not result["changed"]
        assert "LibreOffice Impress" in result["message"] and "PDF" in result["message"]
        assert "PRIVATE" not in result["message"]
    assert calls == ["office", "office"]


def test_real_office_rehearsal():
    try:
        proof._tools()
    except proof._Unavailable:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("GitHub CI requires LibreOffice Impress and Poppler")
        pytest.skip(
            "Install LibreOffice Impress and Poppler for a local renderer check"
        )
    deck = _deck()
    original = deepcopy(deck)
    report = proof.proof(deck)
    assert report["available"] and len(report["pages"]) == 2, report["message"]
    assert deck == original
    first, locked = report["pages"]
    for page in [first, locked]:
        image = Image.open(BytesIO(base64.b64decode(page["preview"].split(",")[1])))
        assert image.width >= 760 and image.height >= 428
        assert 0 < page["before"]["density"] <= 100
        assert 50 <= page["before"]["balance"] <= 100
        assert page["before"]["hierarchy"] > 1
    assert (
        locked["before"] == locked["after"] and locked["layout"] == locked["proposed"]
    )
    # Font availability and metrics vary by system. Any suggested alternative
    # must be backed by a distinct image and a strict diagnostic improvement.
    if report["changed"]:
        assert report["changed"] == [0] and first["proposed"] == "evidence"
        assert first["revised"] and first["revised"] != first["preview"]
        assert first["after"]["score"] > first["before"]["score"]


def test_empty_copy_never_invents_structure_and_detects_brief_fallback():
    deck = _deck()
    page = deck["slides"][0]
    page.update(locked=False, layout="layers", body=["", " "])
    assert proof._candidate(page, _report(50, "weight")) == "layers"
    fallback = set()
    proof.office.export_pptx(deck, fallback_pages=fallback)
    assert 0 in fallback
    assert not proof._better(_report(60, "fallback"), _report(95, "fallback"))


def test_font_table_uses_only_requested_scripts_and_tolerates_subsets_and_weights():
    d = _deck()
    d["brand"] = {
        "heading": "Microsoft YaHei",
        "body": "Noto Sans CJK SC",
        "headingLatin": "Avenir Next",
        "bodyLatin": "Arial",
    }
    d["slides"] = d["slides"][:1]
    d["slides"][0].update(title="演示", body=["测试 02"], source="材料")
    table = "name type\n-----\nAAAAAA+MicrosoftYaHei-Bold TrueType\nBBBBBB+NotoSansCJKsc-Regular CID\nCCCCCC+ArialMT TrueType"
    assert proof._family_status(d, table) == "detected"
    assert proof._family_status(d, table.replace("YaHei", "Fake")) == "needs_review"
    assert proof._family_status(d, "") == "unverified"
    d["slides"][0]["title"] = "演示 PPT"
    assert proof._family_status(d, table) == "needs_review"
    assert (
        proof._family_status(d, table + "\nAvenirNext-DemiBold TrueType") == "detected"
    )


def test_missing_font_probe_does_not_disable_rendering(monkeypatch, tmp_path):
    monkeypatch.setattr(proof.shutil, "which", lambda _: None)
    assert not proof._font_audit(_deck(), tmp_path, monotonic() + 3)
    assert (
        proof._font_audit({"brand": {"test": True}}, tmp_path, monotonic() + 3)
        == "unverified"
    )
    assert "字体替换" in proof._font_message("needs_review", False)
    assert "substitutions" in proof._font_message("needs_review", True)
