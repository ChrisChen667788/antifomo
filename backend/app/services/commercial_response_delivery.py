"""A recipient-scoped manifest over already-issued files. No implicit format grants."""

from base64 import b64decode
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile, ZipInfo

from fastapi import HTTPException, Response
from pypdf import PdfReader

from app.services import (
    commercial_bid_publication as pub,
)
from app.services import commercial_r12_bid as book
from app.services import (
    commercial_work_record as records,
)
from app.services.commercial_runtime import digest

KIND = "formal_response_dispatch"


def load(ctx):
    rows = records.documents(
        ctx.db,
        ctx.actor,
        ctx.opp.space_id,
        KIND,
        ctx.opp.id,
        object_key=str(ctx.bid_id),
    )
    return (rows[0]["revision"], rows[0]["data"]) if rows else (0, {})


def inspect_word(word, terms):
    with ZipFile(BytesIO(word)) as package:
        for path in package.namelist():
            pub.require(
                not path.startswith(("word/media/", "word/embeddings/")),
                "暗标卷中的图片或嵌入对象需人工核实",
            )
            if path.endswith(".xml"):
                xml = ElementTree.fromstring(package.read(path))
                contents = "".join(xml.itertext()).casefold()
                pub.require(
                    not any(term.casefold() in contents for term in terms),
                    "暗标文档属性或正文包含禁用信息",
                )


def inspect_pdf(pdf, terms):
    try:
        reader = PdfReader(BytesIO(pdf), strict=True)
        count = len(reader.pages)
        pub.require(0 < count <= 1000, "请核对 PDF 页码范围")
        if terms:
            content = str(reader.metadata or {})
            for page in reader.pages:
                pub.require(not page.images, "暗标图片待人工核读")
                content += page.extract_text()
            pub.require(
                not any(t.casefold() in content.casefold() for t in terms),
                "暗标 PDF 含禁用信息",
            )
        return count
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(409, "无法核对 PDF 的真实页数") from exc


def inventory(ctx, rev, data, receipt, formats):
    from app.services.commercial_reference_control import check_release

    check_release(ctx.db, ctx.actor, ctx.opp, ctx.bid_id)
    raw = book.current_signed_state(ctx, data)["document"].encode()
    pub.require(sha256(raw).hexdigest() == receipt["sha256"], "原签发摘要不符")
    files = [("response.md", raw)]
    lines = [
        {
            "name": "response.md",
            "sha256": receipt["sha256"],
            "bytes": len(raw),
            "pages": None,
            "template": receipt.get("file_layout"),
            "reviewer": receipt["by"],
        }
    ]
    rule = data.get("collab", {}).get("rule", {})
    terms = rule.get("forbidden", []) if rule.get("blind") else []
    pub.require(len(set(formats)) == len(formats), "不能重复选择文件")
    for name in formats:
        m, word, _ = pub.prepare(
            ctx.db, ctx.actor, ctx.opp.id, ctx.bid_id, name, rev, receipt["id"]
        )
        doc = pub.current(ctx.db, ctx.actor, ctx.opp.id, m)
        pub.require(doc and doc["stage"] == "issued", "请先完成每一卷的格式核读")
        pub.issued_bundle(doc, word)
        if terms:
            inspect_word(word, terms)
        pdf = b64decode(doc["pdf"], validate=True)
        pages = inspect_pdf(pdf, terms)
        for ext, body in (("docx", word), ("pdf", pdf)):
            fn = name + "." + ext
            files.append((fn, body))
            lines.append(
                {
                    "name": fn,
                    "sha256": doc[ext + "_sha256"],
                    "pages": pages if ext == "pdf" else None,
                    "bytes": len(body),
                    "template": m["template_revision"],
                    "reviewer": doc["reviewed_by"],
                }
            )
    return lines, files


def manifest(ctx, rev, data, receipt, formats, limit, size):
    lines, files = inventory(ctx, rev, data, receipt, formats)
    pub.require(
        sum(x["pages"] or 0 for x in lines) <= limit
        and sum(x["bytes"] for x in lines) <= size,
        "文件页数或体积超出本次限制",
    )
    return lines, files


def download(db, actor, oid, bid_id, cmd):
    from app.services.commercial_business import _opportunity
    from app.services.commercial_r7_sales import require_open_space
    from app.services.commercial_response_collaboration import active, check

    opp = _opportunity(db, actor, oid, "editor")
    require_open_space(db, opp.space_id)
    ctx = book.load_sources(db, actor, opp, bid_id, lock=True)
    rev, data = book.stored(db, actor, opp, bid_id)
    receipt = active(ctx, data)
    version, register = load(ctx)
    item = register.get("release")
    check(
        receipt
        and item
        and version == cmd.dispatch_revision
        and item.get("approved")
        and not item.get("revoked")
        and item["receipt"] == receipt["id"]
        and item["recipient"] == cmd.recipient
        and item["formats"]
        and datetime.fromisoformat(item["expires"]) > datetime.now(UTC),
        "release_stale",
    )
    lines, files = manifest(
        ctx, rev, data, receipt, item["formats"], item["pages"], item["size"]
    )
    check(
        lines == item["manifest"] and item["files"] == [x["sha256"] for x in lines],
        "files_changed",
    )
    out = BytesIO()
    with ZipFile(out, "w") as z:
        for name, body in files:
            z.writestr(ZipInfo(name), body)
    check(
        datetime.fromisoformat(item["expires"]) > datetime.now(UTC)
        and active(ctx, data),
        "release_stale",
    )
    return Response(
        out.getvalue(),
        media_type="application/zip",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": 'attachment; filename="response-package.zip"',
            "X-Manifest-Digest": digest(lines),
        },
    )
