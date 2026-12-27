"""Read only visible procurement editions and attached extracts for one project."""

import re
from hashlib import sha256

from app.services import commercial_bidroom as bids
from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as files
from app.services.commercial_identity import require_role
from app.services.commercial_list_scope import project_list
from app.services.commercial_runtime import digest


def _positive(value):
    return type(value) is int and value > 0


def _candidate(scope, kind, identifier, document, text, location, reason=""):
    # Keep the domain and source scope in both keys, even for identical extracts.
    identity = ["anti-fomo/reference-v1", kind, *scope, identifier]
    result = {
        "source_kind": kind,
        "legacy_key": digest(identity),
        "reason": reason,
    }
    if not reason:
        if not isinstance(document, str) or not re.fullmatch("[a-f0-9]{64}", document):
            result["reason"] = "missing_document"
        elif not isinstance(text, str) or not text.strip():
            result["reason"] = "missing_text"
        elif not identifier or not location:
            result["reason"] = "missing_location"
        else:
            result.update(
                document_digest=document,
                text_digest=sha256(text.encode("utf-8")).hexdigest(),
                locator_digest=digest([identity, location]),
            )
    return result


def _span(scope, notice, row):
    start, end = row.get("char_start"), row.get("char_end")
    text = row.get("text")
    location = None
    if (
        row.get("revision_id") == notice["revision_id"]
        and type(start) is int
        and start >= 0
        and _positive(end)
        and isinstance(text, str)
        and end - start == len(text)
        and (row.get("page_no") is None or _positive(row["page_no"]))
    ):
        location = [start, end, row.get("page_no")]
    return _candidate(
        scope,
        "notice_span",
        row.get("id"),
        notice.get("content_sha256"),
        text,
        location,
    )


def _attachment(scope, row):
    location = None
    locator = row.get("locator")
    if isinstance(locator, dict) and _positive(row.get("version")):
        if (
            locator.get("kind") == "page"
            and _positive(locator.get("page_no"))
            and row.get("page_no") == locator["page_no"]
        ):
            location = [row["version"], "page", locator["page_no"]]
        elif locator.get("kind") == "paragraphs" and _positive(locator.get("first")):
            location = [row["version"], "paragraphs", locator["first"]]
    return _candidate(
        scope,
        "notice_attachment",
        row.get("id"),
        row.get("sha256"),
        row.get("text"),
        location,
        "" if row.get("parse_status") == "parsed" else "unverified_extract",
    )


def collect(db, actor, oid, *, reading=False) -> list[dict]:
    """Return digest candidates only. No network access, raw files or writes."""
    with project_list(db, actor, oid) as window:
        opp = window.opp
        require_role(db, opp.space_id, actor, "owner")
        bids.source(window)
        current = intel.get_signal(db, actor, opp.signal_id)
        if current["kind"] != "procurement":
            return []
        editions = intel.signal_revisions(db, actor, opp.signal_id)
        visible = {}
        result = []
        for notice in editions:
            if (
                notice["id"] != str(opp.signal_id)
                or notice["space_id"] != str(opp.space_id)
                or notice["source_id"] != current["source_id"]
            ):
                intel.fail("signal_scope_mismatch", 403)
            scope = [
                str(opp.space_id),
                str(oid),
                notice["source_id"],
                notice["id"],
                notice["revision_id"],
            ]
            visible[notice["revision_id"]] = scope
            # A visible edition without extracted spans is a review item, never
            # an inferred paragraph based on its title or summary.
            for row in notice["spans"] or [{}]:
                item = _span(scope, notice, row)
                if reading and not item["reason"]:
                    item.update(
                        excerpt=row["text"],
                        position=str(row.get("page_no") or row["char_start"]),
                        span=row["id"],
                    )
                result.append(item)

        files_view = files.list_attachments(db, actor, opp.signal_id)
        if files_view["attachments_authorized"]:
            for file in files_view["items"]:
                if file["signal_id"] != str(opp.signal_id):
                    intel.fail("signal_scope_mismatch", 403)
                if file["revision_id"] in visible:
                    item = _attachment(visible[file["revision_id"]], file)
                    if reading and not item["reason"]:
                        item.update(
                            excerpt=file["text"],
                            position=str(
                                file.get("page_no") or file["locator"].get("first")
                            ),
                        )
                    result.append(item)
        require_role(db, opp.space_id, actor, "owner")
        return sorted(result, key=lambda item: item["legacy_key"])
