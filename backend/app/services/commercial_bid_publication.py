"""Two independent format approvals. A Markdown receipt alone never authorizes external files."""

from base64 import b64decode, b64encode
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZipInfo
from uuid import UUID

from fastapi import HTTPException, Response

from app.models.commercial_pdf_job import PdfTicket
from app.services import commercial_pdf_queue as queue
from app.services import commercial_r12_bid as book
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_runtime import digest
from app.services.commercial_service_pack import render_word
from app.services.commercial_list_scope import ListScope, current as active_scope, project_list
from app.services.commercial_identity import require_role

KIND = "bid_publication"
TEMPLATES = {"bid_summary": ("业务响应摘要", 1), "bid_technical": ("逐条技术应答", 1), "bid_sources": ("采购依据与答疑索引", 1)}
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def require(condition, message, code=409):
    if not condition:
        raise HTTPException(code, message)


@dataclass
class _Download:
    window: ListScope
    until: datetime | None = None


def _authorized_project(db, actor, oid, download):
    if download is None:
        return _opportunity(db, actor, oid, "editor")
    window = download.window
    require(window is active_scope(db, actor) and window.oid == oid, "访问范围已变化，请重新下载")
    # The project scope checks account and project sources at entry and exit.
    # Download still requires editor access, independently of list visibility.
    require_role(db, window.opp.space_id, actor, minimum_role="editor")
    return window.opp


def prepare(db, actor, oid, bid_id, template, revision, receipt_id=None, *, download=None):
    opp = _authorized_project(db, actor, oid, download)
    if download is None:
        from app.services.commercial_reference_control import check_release
        check_release(db, actor, opp, bid_id)
    ctx = book.load_sources(db, actor, opp, bid_id)
    number, data = book.stored(db, actor, opp, bid_id, window=download.window if download else None)
    require(number == revision and data.get("active"), "响应簿或原签发已变化")
    require(not receipt_id or str(receipt_id) == data["active"], "签发回执与当前标包不符")
    receipt = book.by_id(data["receipts"], data["active"])
    view = book.current_signed_state(ctx, data)
    require(book.valid_receipt(data, view, receipt), "请核对补遗、截止时间、证明和原签发")
    require(ctx.original and not view["impact"]["manual"], "请先确定唯一标包和采购原句")
    if download:
        # The request can run across the cutoff even if no database version changes.
        expires = [c["proof_check"].get("expires_at") for c in view["criteria"] if c["ready"]]
        download.until = min([view["clock"], *(datetime.fromisoformat(at) for at in expires if at)])
    title, version = TEMPLATES[template]
    # The receipt pins the layout, including during downloads of old issued pairs.
    version = receipt.get("file_layout", version)
    require(version in (1, 2), "不支持此签发稿的模板版本")
    rows = []
    criteria = {c["id"]: c for c in view["criteria"]}
    for section in data["sections"]:
        for cid in section["criteria"]:
            c = criteria[cid]
            require(c["ready"] and section["versions"][cid] == c["edition"], "应答依据已变化")
            pin = c["pin"]
            replies = [q["reply"] for q in data["questions"]
                       if q["target"] == cid and not q.get("superseded") and q.get("reply")]
            # Only the content already cited in the signed public response is
            # eligible. Never copy a review note or a supplier's internal proof.
            rows.append({
                "section_id": section["id"], "criterion_id": cid, "edition": c["edition"],
                "pin": pin, "attachment_revision": pin.get("version"), "page": pin.get("page_no"),
                "heading": section["heading"], "wording": section["wording"],
                "locator": book.citation_label(ctx, pin),
                "replies": [{"revision": r["revision_id"], "quote": r["quote"],
                             "locator": book.citation_label(ctx, r)} for r in replies],
            })
    require(rows, "未找到允许披露的应答")
    manifest = dict(bid_id=str(bid_id), bid_revision=ctx.bid_revision, book_revision=number,
                    receipt_id=receipt["id"], package_key=ctx.bid["package_key"],
                    lot_id=ctx.original["id"], template=template, template_revision=version,
                    business_sha256=receipt["sha256"], rows=rows)
    blocks = []
    if receipt.get("file_trace"):
        # Legacy receipts retain their exact original Word layout and hash.
        blocks.append(("签发核对", [
            f"业务签发编号 {receipt['id']}",
            f"标包 {manifest['package_key']} · 标包版本 {ctx.bid_revision} · 模板版本 {version}",
        ]))
    if template == "bid_summary":
        blocks.append(("响应概览", [s["heading"]+"　"+s["wording"] for s in data["sections"]]))
    if template == "bid_sources":
        # Index only publicly cited procurement locations. Never include internal proof text.
        index = {}
        for i, row in enumerate(rows, 1):
            index.setdefault(row["locator"], []).append(str(i))
        blocks.append(("核查位置目录", [
            f"{source}　对应条目 {'、'.join(numbers)}" for source, numbers in index.items()
        ]))
    first_clause = len(blocks)
    for i, row in enumerate(rows, 1):
        lines = ["采购要求　"+row["pin"]["quote"]]
        if template == "bid_technical":
            lines.append("应答　"+row["wording"])
        elif template == "bid_sources":
            lines.append(f"引用答疑　{len(row['replies'])} 条")
        else:
            lines.append("对应答复　"+row["heading"])
        lines.append("核查位置　"+row["locator"])
        lines.extend("采购答疑　"+r["quote"]+"　"+r["locator"] for r in row["replies"])
        blocks.append((f"第 {i} 条 · {row['heading']}", lines))
    word = render_word(title+" · 标包 "+manifest["package_key"], number, receipt["sha256"],
                       blocks, edition_label="响应簿版本", keep_from=first_clause if version == 2 else None)
    return manifest, word, {s["author"] for s in data["sections"]} | {data.get("order_by")}


def queue_input(db, actor, oid, bid_id, revision, document):
    manifest, word, _ = prepare(db, actor, oid, bid_id, document, revision)
    return digest([KIND, str(oid), manifest, sha256(word).hexdigest()]), manifest["business_sha256"], word


def key(manifest):
    return digest([manifest[k] for k in ("bid_id", "receipt_id", "template", "template_revision")])


def current(db, actor, oid, manifest, *, download=None):
    sid = _authorized_project(db, actor, oid, download).space_id
    found = records.documents(db, actor, sid, KIND, oid, object_key=key(manifest))
    if not found:
        return None
    if download:
        download.window.watch(found[0]["id"], found[0]["revision"])
    data = found[0]["data"]
    require(data["manifest_sha256"] == digest(manifest), "模板或清单已变化，请重新核读")
    return data


def issued_bundle(doc,word):
    """Build the exact two issued files using the same current authorization and manifest."""
    require(doc["stage"]=="issued","须先由第二人核读")
    buf=BytesIO()
    with ZipFile(buf,"w") as archive:
        for ext,body in (("docx",word),("pdf",b64decode(doc["pdf"]))):
            require(sha256(body).hexdigest()==doc[ext+"_sha256"],"已签发文件摘要不一致")
            archive.writestr(ZipInfo("issued."+ext),body)
    return buf.getvalue()


def status(db, actor, oid, bid_id, cmd):
    m, word, authors = prepare(db, actor, oid, bid_id, cmd.document, cmd.revision, cmd.receipt_id)
    doc = current(db, actor, oid, m)
    if not doc:
        return {"stage": "draft", "manifest": m, "docx_sha256": sha256(word).hexdigest()}
    require(doc["docx_sha256"] == sha256(word).hexdigest(), "Word 版式已变化，须重新核读")
    return {**{k:v for k,v in doc.items() if k != "pdf"},
            **({"zip_sha256":sha256(issued_bundle(doc,word)).hexdigest()} if doc["stage"]=="issued" else {}),
            "may_review": doc["stage"] == "prepared" and str(actor.user_id) not in authors | {doc["prepared_by"]}}


def commit(db, actor, oid, bid_id, cmd):
    sid = _opportunity(db, actor, oid, "editor").space_id
    m, word, authors = prepare(db, actor, oid, bid_id, cmd.document, cmd.revision, cmd.receipt_id)
    require(cmd.template_revision == m["template_revision"], "模板版本已更新，请重新生成")
    approved = cmd.action == "approve"
    if approved:
        current_doc = current(db, actor, oid, m)
        require(current_doc, "请先生成待核读文件")
        require(str(actor.user_id) not in authors | {current_doc["prepared_by"]}, "须由另一位成员核读", 403)
    else:
        ticket = db.get(PdfTicket, cmd.request_id)
        require(queue.matches(ticket, actor, oid, bid_id) and ticket.document == cmd.document
                and ticket.revision == cmd.revision, "找不到本次生成请求", 404)
        pdf = queue.inspect_ticket(db, actor, oid, bid_id, cmd.request_id, "file", bid=True).body
    def write(_, previous):
        live, latest, _ = prepare(db, actor, oid, bid_id, cmd.document, cmd.revision, cmd.receipt_id)
        require(live == m and latest == word, "清单已变化")
        stamp = datetime.now(UTC).isoformat()
        if approved:
            require(previous["stage"] == "prepared" and
                    previous["manifest_sha256"] == cmd.manifest_sha256 == digest(live) and
                    previous["docx_sha256"] == cmd.docx_sha256 == sha256(word).hexdigest() and
                    previous["pdf_sha256"] == cmd.pdf_sha256 == sha256(b64decode(previous["pdf"])).hexdigest(),
                    "核读摘要或文件已变化")
            return {**previous, "stage":"issued", "reviewed_by":str(actor.user_id), "reviewed_at":stamp}
        return {"stage":"prepared", "manifest":m, "manifest_sha256":digest(m),
                "docx_sha256":sha256(word).hexdigest(), "pdf_sha256":sha256(pdf).hexdigest(),
                "pdf":b64encode(pdf).decode(), "prepared_by":str(actor.user_id), "prepared_at":stamp}
    records.write(db, actor, space_id=sid, opportunity_id=oid, kind=KIND, object_key=key(m),
                  command=cmd, expected=int(approved), create_data=write, role="editor")
    return status(db, actor, oid, bid_id, cmd)


def file(db, actor, oid, bid_id, cmd, extension, internal):
    from app.services.commercial_reference_control import check_release
    check_release(db, actor, _opportunity(db, actor, oid, "editor"), bid_id)
    # Only this read gets a bounded current-revision scope. Approval, conversion
    # and writes keep their independent checks. Exit verifies live session,
    # project, package, response book, publication and source revisions before
    # the Response can be sent. Never reuse data between requests or principals.
    with project_list(db, actor, oid) as window:
        guard = _Download(window)
        result = _download(db, actor, oid, bid_id, cmd, extension, internal, guard)
        require(window is active_scope(db, actor), "访问范围已变化，请重新下载")
    require(guard.until and datetime.now(UTC) < guard.until, "已截标或证明已过期，请重新核对")
    return result


def _download(db, actor, oid, bid_id, cmd, extension, internal, guard):
    m, word, _ = prepare(db, actor, oid, bid_id, cmd.document, cmd.revision, cmd.receipt_id, download=guard)
    doc = current(db, actor, oid, m, download=guard)
    require(doc and (internal or doc["stage"] == "issued"), "尚未完成独立核读")
    if extension == "zip":
        require(not internal,"样张不提供打包下载")
        body=issued_bundle(doc,word)
        checksum=sha256(body).hexdigest()
    else:
        body=word if extension=="docx" else b64decode(doc["pdf"])
        checksum=sha256(body).hexdigest()
        require(checksum==doc[extension+"_sha256"],"文件摘要不一致")
    name = ("check-" if internal else "issued-")+cmd.document+"-r"+str(cmd.revision)+"."+extension
    return Response(body, media_type={"docx":WORD,"pdf":"application/pdf","zip":"application/zip"}[extension], headers={
        "Cache-Control":"private, no-store", "X-Content-SHA256": checksum,
        "X-Bid-Receipt": m["receipt_id"], "X-Bid-Revision": str(m["bid_revision"]),
        "X-Content-Digest":m["business_sha256"], "Content-Disposition":f'attachment; filename="{name}"'})
