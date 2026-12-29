"""Local, read-only excerpts. No source Office object is rendered or executed."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from .panel_render import digest

REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
AXES = ("layout", "contrast", "focus")
ROLES = {"service": "服务负责人", "presales": "客户技术负责人"}


def _xml(z, path):
    item = z.getinfo(path)
    if item.file_size > 4_000_000:
        raise ValueError("oversized slide part")
    return fromstring(z.read(item))


def _slide(z, page):
    """Physical slide order, not slide part number."""
    if type(page) is not int or page <= 0:
        raise ValueError("page")
    refs = _xml(z, "ppt/presentation.xml").findall("./{*}sldIdLst/{*}sldId")
    if page > len(refs):
        raise ValueError("page outside presentation")
    rid = refs[page - 1].attrib[REL]
    matches = [
        r.get("Target", "")
        for r in _xml(z, "ppt/_rels/presentation.xml.rels")
        if r.get("Id") == rid and r.get("TargetMode", "Internal") == "Internal"
    ]
    if len(matches) != 1 or not re.fullmatch(
        r"(?:/ppt/)?slides/slide\d+\.xml", matches[0]
    ):
        raise ValueError("invalid slide reference")
    target = (
        matches[0].lstrip("/") if matches[0].startswith("/") else "ppt/" + matches[0]
    )
    slide = _xml(z, target)
    if slide.get("show", "1").strip().lower() not in ("1", "true"):
        raise ValueError("hidden slide")
    return slide


def _shape_issue(node):
    """Inherit restrictions down through nested group shapes."""
    kind = node.tag.rsplit("}", 1)[-1]
    if kind == "AlternateContent":
        return "alternate"
    if kind not in ("sp", "grpSp"):
        return None
    props = "./{*}nvGrpSpPr" if kind == "grpSp" else "./{*}nvSpPr"
    meta = node.find(props + "/{*}cNvPr")
    if meta is not None and meta.get("hidden", "0").strip().lower() not in (
        "0",
        "false",
    ):
        return "hidden"
    placeholder = node.find(props + "/{*}nvPr/{*}ph")
    # Static slide text in a normal placeholder is still authored content.
    # OOXML defaults an omitted placeholder type to obj. No master text is read.
    if placeholder is not None and (
        placeholder.get("type", "obj")
        not in ("title", "ctrTitle", "subTitle", "body", "obj")
        or placeholder.get("hasCustomPrompt", "0").strip().lower() not in ("0", "false")
    ):
        return "placeholder"
    return None


def _text_issue(p, raw, text):
    if p.find(".//{*}fld") is not None:
        return "field"
    if p.find(".//{*}br") is not None or re.search(r"[\t\r\n\v\u2028\u2029]", raw):
        return "break"
    if len(text) > 110:
        return "length"
    # Normalize only for screening. The approved wording is never rewritten.
    probe = unicodedata.normalize("NFKC", text)
    if re.search(r"(?i)https?://|www\.|@|\d(?:[\s()‐‑–—.+/-]*\d){8}", probe):
        return "sensitive"
    return None


def _candidates(z, page):
    # Retain the previous zero-based indices, even for rejected paragraphs.
    # Visit in XML order without descending recursively into deeply nested groups.
    todo = [(_slide(z, page), None)]
    while todo:
        node, inherited = todo.pop()
        issue = inherited or _shape_issue(node)
        if node.tag.rsplit("}", 1)[-1] == "sp":
            for p in node.findall("./{*}txBody/{*}p"):
                raw = "".join(el.text or "" for el in p.findall(".//{*}t"))
                text = raw.strip()
                if len(text) >= 2:
                    reason = issue or _text_issue(p, raw, text)
                    yield (None if reason else text), reason
        todo.extend((child, issue) for child in reversed(node))


def paragraphs(z, page) -> list[str | None]:
    """Return eligible shape text or None, retaining all original two-character slots."""
    return [text for text, _ in _candidates(z, page)]


@contextmanager
def source(path):
    path = Path(path)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.suffix.lower() != ".pptx"
        or path.stat().st_size > 400_000_000
    ):
        raise ValueError("expected a local PPTX")
    with path.open("rb") as reader:
        fingerprint = file_digest(reader, "sha256").hexdigest()
        reader.seek(0)
        with ZipFile(reader) as z:
            if len(z.namelist()) != len(set(z.namelist())):
                raise ValueError("ambiguous source")
            yield fingerprint, z


def extract(spec):
    """Local operator chooses complete paragraphs by index. Never infer relationships."""
    sources = {}
    seen = set()
    result = []
    if not isinstance(spec, list) or not 1 <= len(spec) <= 100:
        raise ValueError("source count")
    for entry in spec:
        project = entry["project"]
        if not re.fullmatch(r"P[0-9]{2,4}", project):
            raise ValueError("project alias")
        expected = entry.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", expected
        ):
            raise ValueError("expected approved source sha256")
        with source(entry["path"]) as (fingerprint, z):
            if expected.lower() != fingerprint:
                raise ValueError("source sha256 mismatch, review the approved version")
            if sources.setdefault(fingerprint, project) != project:
                raise ValueError("one deck is assigned multiple projects")
            for r in entry["pages"]:
                if r["role"] not in ROLES or r["axis"] not in AXES:
                    raise ValueError("invalid role or axis")
                p = paragraphs(z, r["page"])
                groups = r["items"]
                if len(groups) != 3 or any(len(g) not in (1, 2) for g in groups):
                    raise ValueError("three excerpts required")
                targets = [r["title"]] + [i for group in groups for i in group]
                if any(
                    type(i) is not int or not 0 <= i < len(p) for i in targets
                ) or len(set(targets)) != len(targets):
                    raise ValueError("invalid paragraphs")
                for i in targets:
                    if p[i] is None:
                        raise ValueError(
                            f"review blocked paragraph locally: {project} page {r['page']} index {i}"
                        )
                body = digest(
                    "\x00".join(
                        sorted("".join(p[g[-1]].split()) for g in groups)
                    ).encode()
                )
                if body in seen or (fingerprint, r["page"]) in seen:
                    raise ValueError("duplicate source slide or body")
                seen.update([body, (fingerprint, r["page"])])
                result.append(
                    {
                        "project": project,
                        "source": fingerprint,
                        "page": r["page"],
                        "role": r["role"],
                        "axis": r["axis"],
                        "body": body,
                        "title": p[r["title"]],
                        "items": [tuple(p[i] for i in group) for group in groups],
                    }
                )
    if not 1 <= len(result) <= 100:
        raise ValueError("expected 1 to 100 excerpts")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="本机检查已授权 PPTX 的 SHA-256 和候选段落。默认隐藏原文，筛查不能替代人工脱敏。",
    )
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--page",
        type=int,
        help="物理页序从 1 开始。按 XML 顺序，仅普通形状中去除首尾空白后至少两字的段落参与编号，从 0 起。禁用段落仍占原编号。",
    )
    parser.add_argument(
        "--show-local-text",
        action="store_true",
        help="仅在本机查看本页可选段落原文，须指定 --page。请勿转发或记录输出。",
    )
    args = parser.parse_args(argv)
    if args.show_local_text and args.page is None:
        parser.error("查看原文须指定 --page")
    try:
        with source(args.file) as (sha, z):
            result = {"sha256": sha}
            if args.page is not None:
                items = []
                for i, (text, reason) in enumerate(_candidates(z, args.page)):
                    item = {"index": i, "eligible": reason is None, "reason": reason}
                    if args.show_local_text and text is not None:
                        item["text"] = text
                    items.append(item)
                result.update(page=args.page, paragraphs=items)
    except (
        ValueError,
        OSError,
        KeyError,
        RuntimeError,
        BadZipFile,
        ParseError,
        DefusedXmlException,
    ):
        parser.error("无法读取本地演示稿或指定页，请核对文件、页序和隐藏状态。")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
