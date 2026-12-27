"""Read-only bidroom migration candidates. Only accepts an authorised read snapshot.

No stored project record, previous edition, ticket, span or upload is consulted.
The caller must obtain a fresh commercial_bidroom.read before each use. A
successful candidate identifies a visible line, not coverage or bid approval.
"""

import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from app.services.commercial_bidroom import KIND, MEMBERS
from app.services.commercial_runtime import digest


def _string(value):
    return value if isinstance(value, str) and value.strip() else ""


def _hash(value):
    return value if re.fullmatch("[a-f0-9]{64}", _string(value)) else ""


def _instant(value):
    try:
        parsed = datetime.fromisoformat(_string(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _positive(n):
    return type(n) is int and n > 0


def _current(book, basis, now):
    if not isinstance(book, dict) or book.get("basis") != basis or book.get("block", True) is not None:
        return False
    end = _instant(book.get("deadline"))
    if not end or end <= now or not isinstance(book.get("rows"), list):
        return False
    # Only a minted edition has an identity. Never invent a legacy key for a
    # preview, a placeholder, a missing ID or a row that has no line number.
    key = _string(book.get("id"))
    try:
        return key == str(UUID(key))
    except ValueError:
        return False


def _original(coverage, book_hash, item):
    place = _string(item.get("location"))
    if not place:
        return "", "", "missing_location"
    files = coverage.get("files")
    if not isinstance(files, list) or not files:
        return "", place, "missing_document"
    names = [_string(f.get("filename")) if isinstance(f, dict) else "" for f in files]
    hashes = [_hash(f.get("digest")) if isinstance(f, dict) else "" for f in files]
    if not all(names) or not all(hashes) or not book_hash:
        return "", place, "missing_document"
    # The aggregate is not a per-document digest for multi-file editions.
    # Validate the ordered manifest before selecting the actual original.
    expected = hashes[0] if len(files) == 1 else digest(hashes)
    if expected != book_hash or len(set(names)) != len(names) or len(set(hashes)) != len(hashes):
        return "", place, "conflict_document"
    # Filenames can contain the location separator. File row counts recorded
    # at capture disambiguate the prefix without guessing from free text.
    matched = [i for i, name in enumerate(names) if place.startswith(name + " · ")]
    if not matched:
        return "", place, "missing_document"
    offset = 0
    for i, file in enumerate(files):
        count = file.get("rows")
        if type(count) is not int or count < 0:
            return "", place, "conflict_document"
        offset += count
        if item["line"] <= offset:
            if i not in matched or len(names[i]) != max(len(names[j]) for j in matched):
                return "", place, "conflict_document"
            if not place[len(names[i]) + 3:].strip():
                return hashes[i], "", "missing_location"
            return hashes[i], place, ""
    return "", place, "conflict_document"


def _source(book, row):
    coverage = book.get("coverage")
    if not isinstance(coverage, dict):
        return "", "", "missing_document"
    recorded = _hash(book.get("sha256"))
    if coverage.get("mode") == "originals":
        return _original(coverage, recorded, row)
    if coverage.get("mode") != "excerpt":
        return "", "", "missing_document"
    page, number = row.get("page"), row.get("number")
    if not _positive(page) or not _positive(number):
        return recorded, "", "missing_location"
    # Excerpts store the captured page and original line within that page.
    # Their immutable document hash covers blank lines and page breaks too.
    return recorded, f"page:{page}/line:{number}", "" if recorded else "missing_document"


def candidates(board: dict) -> list[dict]:
    """Project only current, authorised, numbered lines. Empty reason means mappable."""
    if not isinstance(board, dict) or board.get("closed") is not False:
        return []
    roles, books = board.get("roles"), board.get("books")
    if not isinstance(roles, list) or not any(_string(r) in MEMBERS for r in roles):
        return []
    basis, now = _hash(board.get("basis")), _instant(board.get("as_of"))
    if not basis or not now or not isinstance(books, list):
        return []

    result = {}
    positions = Counter()
    for book in books:
        if not _current(book, basis, now):
            continue
        for item in book["rows"]:
            if not isinstance(item, dict) or not _positive(item.get("line")):
                continue
            book_id, line = book["id"], item["line"]
            key = digest([KIND, book_id, line])
            if key in result:
                # A duplicate legacy identity is never resolved by list order.
                result[key].update(reason="conflict_line", document_digest="", location="", text_digest="")
                continue
            lot = _string(book.get("lot"))
            text = _string(item.get("text"))
            document, place, reason = _source(book, item)
            if not lot:
                reason = "missing_lot"
            elif not text:
                reason = "missing_text"
            result[key] = {
                "legacy_key": key,
                "book_id": book_id,
                "lot": lot,
                "line": line,
                "document_digest": document,
                "location": place,
                "text_digest": sha256(text.encode("utf-8")).hexdigest() if text else "",
                "reason": reason,
            }
            if place and book.get("coverage", {}).get("mode") == "excerpt":
                positions[(book_id, place)] += 1

    # Multiple PDF rows can legitimately share a page. Only an excerpt's
    # captured page + line pair must be unique within the edition.
    for value in result.values():
        if not value["reason"] and positions[(value["book_id"], value["location"])] > 1:
            value["reason"] = "conflict_location"
    return list(result.values())
