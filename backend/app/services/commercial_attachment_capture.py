"""Retrieve one file explicitly linked by the current visible notice revision."""

import base64
from pathlib import PurePosixPath
from urllib import error, request
from urllib.parse import unquote, urlsplit

from app.schemas.commercial_signal_evidence import AttachmentImport
from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as evidence
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_source_parsers import PORTAL_USER_AGENT, portal_tls_context
from app.services.public_url_guard import PublicOnlyHTTPSHandler, UnsafePublicUrlError


def read_file(url, config, *, wrap_opener=None):
    limit = min(config["max_bytes"], 5 * 1024 * 1024)
    try:
        intel.column_url(url, config, dns=True)
        opener = request.build_opener(
            request.ProxyHandler({}),
            intel._NoPortalRedirect(),
            PublicOnlyHTTPSHandler(context=portal_tls_context()),
        )
        if wrap_opener is not None:
            opener = wrap_opener(opener)
        intel._portal_robots(opener, url, config, {})
        req = request.Request(
            url,
            headers={"User-Agent": PORTAL_USER_AGENT, "Accept-Encoding": "identity"},
        )
        with opener.open(req, timeout=12) as response:
            if (
                response.geturl() != url
                or response.headers.get("Content-Encoding", "identity") != "identity"
            ):
                intel.fail("attachment_response_changed", 422)
            if response.headers.get_content_type() in {
                "text/html",
                "application/xhtml+xml",
            }:
                intel.fail("attachment_unexpected_response", 422)
            raw = response.read(limit + 1)
            if not raw or len(raw) > limit:
                intel.fail("attachment_source_byte_limit", 413)
            return raw
    except (error.URLError, TimeoutError, OSError, UnsafePublicUrlError, ValueError):
        intel.fail("attachment_origin_unavailable", 422)


def capture(db, actor, sid, cmd, *, reader=None):
    def authorized():
        source = evidence.attachment_source(db, actor, sid, "editor")
        signal = intel.get_signal(db, actor, sid)
        if (
            source.status != "active"
            or source.config["collection_method"] == "authorized_import"
        ):
            intel.fail("source_http_not_enabled", 403)
        if signal["revision_id"] != str(cmd.revision_id):
            intel.fail("signal_revision_changed")
        if cmd.url not in {a["url"] for a in signal["attachments"]}:
            intel.fail("attachment_not_in_revision", 422)
        url = intel.column_url(cmd.url, source.config)
        if urlsplit(url).scheme != "https":
            intel.fail("attachment_https_required", 422)
        return source, url

    source, url = authorized()
    space_id, revision, config = source.space_id, source.revision, dict(source.config)
    filename = PurePosixPath(unquote(urlsplit(url).path)).name
    if len(filename) > 250 or PurePosixPath(filename).suffix.lower() not in {
        ".pdf",
        ".csv",
        ".docx",
        ".xlsx",
        ".txt",
    }:
        intel.fail("attachment_format_requires_upload", 422)
    db.rollback()
    raw = (reader or read_file)(url, config)
    require_open_space(db, space_id)
    new_source, _ = authorized()
    if new_source.revision != revision:
        intel.fail("source_revision_changed")
    return evidence.add_attachment(
        db,
        actor,
        sid,
        AttachmentImport(
            revision_id=cmd.revision_id,
            expected_version=cmd.expected_version,
            filename=filename,
            url=url,
            page_no=cmd.page_no,
            content_base64=base64.b64encode(raw).decode("ascii"),
        ),
    )
