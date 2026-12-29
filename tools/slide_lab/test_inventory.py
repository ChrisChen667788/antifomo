"""Offline, synthetic inventory tests. Do not traverse real user folders."""

import io
import json
import stat
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from .inventory import check_roots, inventory, stage_members, zip_members


def _put(folder, name, content=b"asset"):
    path = folder / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(content)
    return path


def _rows(out, name):
    return [
        json.loads(line)
        for line in (out / "private" / f"{name}.jsonl").read_text().splitlines()
    ]


def test_scope_priority_privacy_and_no_reentry(tmp_path):
    root = tmp_path.resolve() / "PRIVATE_TOKEN"
    for name in [
        "模板/s.PPTX",
        "a.Potx",
        "b.PPSX",
        "example.key",
        "p.PSD",
        "icon.png",
        "模板/a.jpg",
        "d.glb",
        "e.svg",
        "legacy.ppt",
        "t.blend",
        "z.JPG",
        "raw.zip",
        "obj",
        ".hidden/s.pptx",
        "Gallery.photoslibrary/x.pptx",
        "Library/internal.pptx",
        "secrets/p.pptx",
        "a.app/S.pptx",
        "聊天记录临时/k.svg",
        "~$draft.pptx",
        "omit/work.pptx",
    ]:
        _put(root, name)
    _put(root, "empty.potx", b"")
    (root / "symlink").symlink_to(root / "omit")
    (root / "linked.pptx").symlink_to(root / "a.Potx")
    (root / "package.key").mkdir()
    out = root / "scan"
    result = inventory([root / "模板", root], out, exclude=[root / "omit"])
    assert result["total"]["groups"] == {"slides": 3, "media": 6, "legacy": 2}
    assert result["roots"]["0"]["groups"] == {"slides": 1, "media": 1}
    assert result["total"]["counts"]["links"] == 2
    assert result["total"]["counts"]["keynote_packages"] == 1
    assert sorted(x[2] for x in _rows(out, "slides")) == ["potx", "ppsx", "pptx"]
    assert "PRIVATE_TOKEN" not in (out / "inventory.json").read_text()
    assert (out / "private" / "ready").exists()
    assert (root / "a.Potx").read_bytes() == b"asset"
    with pytest.raises(ValueError):
        inventory([root], out)


def test_bad_roots(tmp_path):
    root = tmp_path.resolve()
    (root / "kit").mkdir()
    (root / "alias").symlink_to(root / "kit")
    (root / "secrets").mkdir()
    for roots in (
        [],
        [root, root],
        [root, root / "kit"],
        [root / "alias"],
        [root / "secrets"],
        [Path("/")],
        [Path(".")],
    ):
        with pytest.raises(ValueError):
            check_roots(roots)
    with pytest.raises(ValueError):
        inventory([root / "kit"], root / "output", exclude=[root])
    assert not (root / "output").exists()


def _archive(root):
    root.mkdir(exist_ok=True)
    z = root / "templates.zip"
    with zipfile.ZipFile(z, "w", compression=zipfile.ZIP_DEFLATED) as f:
        f.writestr("PRIVATE_TOKEN/slide.PPTX", b"source")
        f.writestr("x.blend", b"mesh")
        for name in [
            "../a.pptx",
            "/a.pptx",
            "C:\\slide.pptx",
            "a/../b.pptx",
            "nested.zip",
            ".x/x.psd",
            "secrets/b.pptx",
        ]:
            f.writestr(name, b"exclude")
        f.writestr("oversized.svg", b"0" * 100_000)
        link = zipfile.ZipInfo("link.pptx")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        f.writestr(link, b"/file")
    return z


def test_safe_zip_inventory_is_opt_in_and_no_extraction(tmp_path):
    root = tmp_path.resolve() / "test-source"
    z = _archive(root)
    _put(root, "icons.zip", b"bad")
    _put(root, "templates.rar")
    out = root.parent / "index"
    assert "archives" not in inventory([root], out)
    assert not (out / "private" / "zip.jsonl").exists()
    out = root.parent / "index-zip"
    data = inventory([root], out, inspect_zips=True)
    assert data["archives"]["types"] == {"pptx": 1, "blend": 1}
    assert data["archives"]["counts"] == {
        "ok": 1,
        "with_assets": 1,
        "rejected": 1,
        "unsupported": 1,
    }
    assert [row[2:] for row in _rows(out, "zip")] == [[0, 6, "pptx"], [1, 4, "blend"]]
    assert not list(out.rglob("*.pptx"))
    with pytest.raises(ValueError):
        zip_members(z, z.stat().st_size + 1)


def test_bounded_anonymous_staging(tmp_path):
    root = tmp_path.resolve()
    z = _archive(root)
    dest = root / "stage"
    dest.mkdir(mode=0o700)
    counts = Counter()
    log = io.StringIO()
    source = z.read_bytes()
    stage_members(
        z,
        len(source),
        set(range(20)),
        {"pptx", "blend"},
        dest,
        log,
        counts,
        budget=7,
        reserve=0,
    )
    assert counts == {"staged": 1, "bytes": 6, "size_refused": 1}
    name, size, ext = json.loads(log.getvalue())
    assert Path(name).parent == dest and "PRIVATE_TOKEN" not in name
    assert Path(name).read_bytes() == b"source" and size == 6 and ext == "pptx"
    assert z.read_bytes() == source
    with pytest.raises(ValueError):
        stage_members(z, len(source), {0}, {"zip"}, dest, log, counts)
    assert len(list(dest.iterdir())) == 1


def test_explicit_staging_matches_loose_manifest_schema(tmp_path, monkeypatch):
    import shutil
    from types import SimpleNamespace

    monkeypatch.setattr(
        shutil, "disk_usage", lambda _: SimpleNamespace(free=9 * 1024**3)
    )
    root = tmp_path.resolve() / "kit"
    _archive(root)
    out = root.parent / "out"
    result = inventory([root], out, stage_zips=True)
    assert result["staging"]["zip-slides"]["staged"] == 1
    assert result["staging"]["zip-media"]["staged"] == 1
    for group, ext in (("zip-slides", "pptx"), ("zip-media", "blend")):
        (row,) = _rows(out, group)
        assert Path(row[0]).parent == out / "private" / group
        assert row[1] == Path(row[0]).stat().st_size and row[2] == ext
        assert "PRIVATE_TOKEN" not in row[0]
    out = root.parent / "starved"
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=1024))
    result = inventory([root], out, stage_zips=True)
    assert result["staging"]["zip-slides"]["size_refused"] == 1
    assert not _rows(out, "zip-slides")
    assert not _rows(out, "zip-media")
