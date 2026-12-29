"""Handmade record fixtures. No local decks or Office binaries required."""

import json
import struct
import zipfile

import pytest

from . import legacy_design as legacy
from .test_pages import _deck, _slide, _text


def _record(kind, data, instance=0):
    return struct.pack("<HHI", instance << 4, kind, len(data)) + data


def _ints(*values):
    return struct.pack(f"<{len(values)}I", *values)


def _edit_fixture(cycle=False):
    slides = _record(4080, _record(1011, _ints(2)))
    # The notes list deliberately points at a missing object.
    notes = _record(4080, _record(1011, _ints(99)), 1)
    doc = _record(1000, _record(1001, _ints(1600, 900)) + slides + notes)

    def slide(kind):
        group = _record(0xF00A, _ints(1, 1))
        picture = _record(0xF00A, _ints(2, 0), kind)
        deleted = _record(0xF00A, _ints(3, 8), 202)
        shape = _record(0xF004, picture + deleted)
        return _record(
            1006,
            _record(1007, _ints(12, 0, 0, 20))
            + _record(1036, _record(0xF002, _record(0xF003, group + shape))),
        )

    old_offset = len(doc)
    doc += slide(202)
    history = len(doc)
    doc += _record(6002, _ints((2 << 20) | 1, 0, old_offset))
    old_edit = len(doc)
    doc += _record(4085, _ints(0, 0, 0, history, 1, 0, 0))
    new_offset = len(doc)
    doc += slide(75)
    update = len(doc)
    doc += _record(6002, _ints((1 << 20) | 2, new_offset))
    current = len(doc)
    doc += _record(4085, _ints(0, 0, current if cycle else old_edit, update, 1, 0, 0))
    return _record(4086, _ints(20, 0xE391C05F, current, 0, 0)), doc


def _fixture():
    current, doc = _edit_fixture()
    header = bytearray(512)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<4H", header, 26, 3, 0xFFFE, 9, 6)
    end = 0xFFFFFFFE
    struct.pack_into("<9I", header, 44, 1, 1, 0, 4096, 3, 1, end, 0, 0)
    fat = _ints(0xFFFFFFFD, end, end, end, *range(5, 12), end).ljust(512, b"\xff")

    def directory(name, kind, start, size):
        row = bytearray(128)
        value = (name + "\0").encode("utf-16le")
        row[: len(value)] = value
        struct.pack_into("<HB", row, 64, len(value), kind)
        struct.pack_into("<II", row, 116, start, size)
        return row

    records = (
        directory("Root Entry", 5, 2, 64)
        + directory("Current User", 2, 0, len(current))
        + directory("PowerPoint Document", 2, 4, 4096)
    )
    return (
        header
        + fat
        + records.ljust(512, b"\0")
        + current.ljust(512, b"\0")
        + _ints(end).ljust(512, b"\xff")
        + doc.ljust(4096, b"\0")
    )


def _line(path):
    return json.dumps([str(path), path.stat().st_size, path.suffix.lower()[1:]])


def test_active_edit_only_and_no_path_leakage(tmp_path):
    source = tmp_path.resolve() / "CONFIDENTIAL.ppt"
    data = _fixture()
    source.write_bytes(data)
    result = legacy.audit([_line(source)] * 2)
    assert result["coverage"]["parsed"] == 2
    assert result["coverage"]["repeated_count_profile"] == 1
    assert result["occurrences"]["ole"]["slides"] == 2
    page = result["count_profile_totals"]["ole"]
    assert page["slides"] == page["groups"] == page["picture_frames"] == 1
    assert not page["text_boxes"]
    assert (
        page["pages_0_to_5_shapes"] == page["pages_picture_frames_at_least_half"] == 1
    )
    assert "CONFIDENTIAL" not in json.dumps(result)
    assert source.read_bytes() == data


def test_malformed_chains_are_bounded(tmp_path):
    with pytest.raises(ValueError):
        legacy._binary(*_edit_fixture(cycle=True))
    data = _fixture()
    struct.pack_into("<I", data, 512 + 4, 1)
    source = tmp_path.resolve() / "bad.pot"
    source.write_bytes(data)
    result = legacy.audit([_line(source), "invalid", json.dumps({"a": 1})])
    assert result["coverage"]["unreadable_or_unsupported"] == 3
    assert not result["occurrences"]


def test_unknown_key_suffix_never_opened(monkeypatch):
    def fail(*_):
        pytest.fail("a .key candidate must never be opened")

    monkeypatch.setattr(legacy, "_inspect", fail)
    result = legacy.audit([json.dumps(["ignored.key", 4096, "key"])])
    assert result["coverage"]["unsupported_suffix"] == 1


def test_macro_uses_only_declared_xml(tmp_path, monkeypatch):
    path = _deck(
        tmp_path.resolve() / "deck.pptm", [_slide(_text("CONFIDENTIAL")), _slide("", 0)]
    )
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("ppt/vbaProject.bin", b"unread")
    original = zipfile.ZipFile.open

    def checked(self, name, *args, **kwargs):
        assert name.filename.endswith((".xml", ".rels"))
        return original(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", checked)
    res = legacy.audit([_line(path)])
    assert res["occurrences"]["macro_ooxml"]["slides"] == 1
    assert res["occurrences"]["macro_ooxml"]["hidden"] == 1
    assert "CONFIDENTIAL" not in json.dumps(res)


def test_odp_structures_and_rejected_doctype(tmp_path):
    payload = """<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0">
    <office:body><office:presentation><draw:page>
    <draw:g><draw:frame><draw:image/></draw:frame><draw:rect/></draw:g>
    <draw:connector/><?mock ignored?></draw:page></office:presentation></office:body>
    </office:document-content>"""
    root = tmp_path.resolve()
    files = []
    for prefix in ("", "<!DOCTYPE test>"):
        path = root / f"{len(files)}.odp"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("content.xml", prefix + payload)
        files.append(_line(path))
    res = legacy.audit(files)
    assert res["coverage"]["unreadable_or_unsupported"] == 1
    assert res["occurrences"]["odp"] == {
        "slides": 1,
        "groups": 1,
        "rectangles": 1,
        "frames": 1,
        "images": 1,
        "connectors": 1,
    }
