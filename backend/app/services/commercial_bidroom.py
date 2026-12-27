"""Internal bid evidence. Public notices bind the edition, not the authority to submit it."""

import base64
import re
import unicodedata
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import get_settings
from app.services import commercial_v3_radar_lease as quota
from app.services import commercial_bid_documents as documents
from app.services import commercial_bid_rules as rules
from app.services import commercial_channels as channels
from app.services import commercial_channels_uk as uk
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import require_role
from app.services.commercial_intelligence import get_signal
from app.services.commercial_list_scope import project_list
from app.services.commercial_playbook import locked_opp
from app.services.commercial_promises import Authority
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "r22_bidroom"
AUTHORS = {"sa", "sales", "manager"}
MEMBERS = AUTHORS | {"delivery", "finance", "legal"}


def clock():
    return datetime.now(UTC)


def ensure(test, code, status=409):
    if not test:
        raise HTTPException(status, {"code": "bidroom_" + code})


def _file_key(name):
    key = unicodedata.normalize("NFKC", name).casefold()
    ensure(
        key.strip() == key and key not in ("", ".", "..")
        and not re.search(r"[\\/:]", key)
        and not any(unicodedata.category(char).startswith("C") for char in key),
        "document_invalid", 422,
    )
    return key


def _bundle(oid, author, cmd):
    """Derive all locations and coverage from authorised bytes, never from UI rows."""
    expected = {_file_key(name): name for name in cmd.expected_files}
    ensure(len(expected) == len(cmd.expected_files), "document_duplicate", 422)
    pending, names, hashes = [], set(), set()
    size = 0
    for original in cmd.documents:
        key = _file_key(original.filename)
        ensure(key.endswith((".docx", ".xlsx", ".pdf")), "document_format", 422)
        ensure(key not in names, "document_duplicate", 422)
        names.add(key)
        try:
            raw = base64.b64decode(original.content, validate=True)
        except ValueError:
            raise HTTPException(422, {"code": "bidroom_document_invalid"}) from None
        size += len(raw)
        ensure(size <= documents.MAX_BYTES, "document_size", 413)
        ensure(raw and base64.b64encode(raw).decode("ascii") == original.content, "document_invalid", 422)
        fingerprint = sha256(raw).hexdigest()
        ensure(fingerprint not in hashes, "document_duplicate", 422)
        hashes.add(fingerprint)
        pending.append((original.filename, raw))
    missing = [name for key, name in expected.items() if key not in names]
    files, rows, warnings = [], [], []
    limited = False
    for name, raw in pending:
        report = documents.inspect_document(name, raw)
        limited |= report["limited"]
        files.append({
            "filename": name,
            "rows": len(report["rows"]),
            **{k: report[k] for k in ("digest", "format", "version", "complete", "warnings")},
        })
        rows.extend(
            {**row, "location": name + " · " + row["location"]}
            for row in report["rows"]
        )
    if missing:
        warnings.append(f"缺少 {len(missing)} 份清单原件，待核")
    if any(not file["complete"] for file in files):
        warnings.append("存在未读或需人工核对的原件，请查看各文件提示")
    if not rows:
        warnings.append("没有可用于核对的原文行")
    if limited:
        warnings.append("原件超出解析上限，不能以部分内容定版")
    if len(rows) > 80:
        warnings.append("超过每包 80 行上限，请分包处理")
    characters = sum(len(row["text"]) for row in rows) + max(0, len(rows) - 1)
    if characters > 30000:
        warnings.append("超过每包 30000 字上限")
    can_import = not limited and 0 < len(rows) <= 80 and characters <= 30000
    coverage = {
        "mode": "originals",
        "files": files,
        "missing": missing,
        "expected_files": cmd.expected_files,
        "row_count": len(rows),
        "warnings": warnings,
        "complete": can_import and not warnings,
        "can_import": can_import,
    }
    coverage["checksum"] = digest([
        str(oid), author, cmd.basis, cmd.expected_revision, coverage, rows,
    ])
    return {"basis": cmd.basis, "revision": cmd.expected_revision, "rows": rows, "coverage": coverage}


def _inspect_access(db, actor, oid, cmd, *, previewing):
    with project_list(db, actor, oid) as ctx:
        auth, _, basis = source(ctx)
        require_open_space(db, ctx.opp.space_id)
        ensure(ctx.opp.stage not in ("lost", "won"), "closed")
        ensure(basis == cmd.basis, "basis")
        author = ticket(auth, str(actor.user_id), ["sa", "sales", "manager"])
        if previewing:
            ensure(load(ctx)[0] == cmd.expected_revision, "revision")
        reconfirm(ctx, auth, basis)
    return author


def preview(db, actor, oid, cmd):
    author = _inspect_access(db, actor, oid, cmd, previewing=True)
    db.rollback()  # Never keep a snapshot or write lock while parsing files.
    result = _bundle(oid, author, cmd)
    ensure(author == _inspect_access(db, actor, oid, cmd, previewing=True), "staff_changed")
    return result


def _excerpt(rows):
    # Legacy editions have no manifest. This does not assert full-file coverage.
    return {
        "mode": "excerpt", "complete": False, "files": [], "expected_files": [], "missing": [],
        "warnings": ["仅核对已录入摘录，未核对整包原件"], "row_count": len(rows),
        "can_import": True, "checksum": "",
    }


def hint(text):
    return rules.classify(rules.interpret(text))


def _refresh_rules(row):
    # When an older book is opened, present current hints without granting fresh approvals.
    info = rules.interpret(row["text"])
    return dict(row, interpretation=info, hint=rules.classify(info))


def lines(text, page):
    """Index the exact nonempty lines, retain article order and page breaks."""
    ensure(
        not re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", text),
        "controls",
        422,
    )
    out = []
    for p, part in enumerate(text.split("\f"), start=page):
        for number, line in enumerate(part.split("\n"), start=1):
            if not line.strip():
                continue
            ensure(len(out) < 80 and len(line) <= 1200 and p <= 99999, "size", 422)
            info = rules.interpret(line)
            out.append(
                {
                    "line": len(out) + 1,
                    "page": p,
                    "number": number,
                    "text": line,
                    "hint": rules.classify(info),
                    "interpretation": info,
                }
            )
    ensure(out, "empty", 422)
    return out


def ticket(auth, uid, roles):
    role = next((role for role in roles if role in auth.jobs.get(uid, ())), None)
    ensure(role, "job", 403)
    return {"actor": uid, "job": role, "authority": auth.pin(uid, role)}


def valid(auth, entry):
    return bool(entry and auth.valid(entry, entry["job"]))


def source(ctx):
    opp = ctx.opp
    db, actor = ctx.db, ctx.actor
    require_role(db, opp.space_id, actor, "reviewer")
    auth = Authority(db, actor, opp)
    ensure(auth.roles & MEMBERS, "job", 403)
    board = channels._load(db, actor, opp)
    if board["revision"]:
        ctx.watch(board["id"], board["revision"])
    linked = board["data"]
    process = linked.get("uk")
    values = {
        "account": str(opp.account_id),
        "source": str(opp.signal_id),
        "signal_revision": channels._rev(ctx),
        "market": linked.get("market"),
        "process": process and process["fingerprint"],
    }
    return auth, linked, digest(values)


def load(ctx):
    docs = records.documents(
        ctx.db, ctx.actor, ctx.opp.space_id, KIND, ctx.oid, object_key=str(ctx.oid)
    )
    if not docs:
        return 0, {}
    ctx.watch(docs[0]["id"], docs[0]["revision"])
    return docs[0]["revision"], docs[0]["data"]


def feed(linked, state, now):
    process = linked.get("uk")
    if not process:
        return None
    projection = uk.triage(process, now)
    latest = projection["notices"][-1]
    probe = state.get("probe")
    pin = process["fingerprint"]
    checked = linked["checked_at"]
    block = None
    if probe and probe["against"] == pin and probe["at"] >= checked:
        if probe["state"] != "match":
            block = "check_feed"
        else:
            checked = probe["at"]
    if datetime.fromisoformat(checked) + timedelta(hours=24) <= now:
        block = block or "refresh"
    choices = []
    for row in projection["current"]:
        available = bool(
            row["decision"] in ("screen", "review_change", "verify_reference")
            and row["stage"] in ("invitation", "update")
            and not row["unmapped"]
            and row["deadline"]
            and datetime.fromisoformat(row["deadline"]) > now
        )
        choices.append(
            {k: row[k] for k in ("lot", "decision", "changes", "deadline", "enquiry")}
            | {"available": available}
        )
    return {
        "ocid": process["ocid"],
        "notice": latest["notice"],
        "checked": checked,
        "block": block,
        "lots": choices,
    }


def deadline(s):
    return datetime.fromisoformat(s)


def freeze(item, auth, current, now, basis, stage):
    if item["basis"] != basis:
        return "edition_changed"
    if stage in ("lost", "won"):
        return "closed"
    if not valid(auth, item["author"]):
        return "authority"
    if deadline(item["deadline"]) <= now:
        return "past"
    if current:
        if current["block"]:
            return current["block"]
        if not any(r["lot"] == item["lot"] and r["available"] for r in current["lots"]):
            return "lot_closed"
    return None


def status(row, auth, now):
    if not row.get("owner"):
        return "unassigned"
    if not valid(auth, row["owner"]) or not valid(auth, row["assigned"]):
        return "reassign"
    info = row["interpretation"]
    if info["locked"] and row["category"] != "required":
        return "reassign"
    if info["exception"] and not row.get("correction_reason"):
        return "reassign"
    if row.get("question") and not row.get("resolution"):
        return "clarify"
    if row.get("resolution") and not valid(auth, row["resolution"]):
        return "clarify"
    reply = row.get("response")
    if not reply:
        return "overdue" if deadline(row["due"]) <= now else "respond"
    if deadline(reply["valid_to"]) <= now:
        return "expired"
    if not reply["variance"] and not rules.proof_complete(info, reply.get("proof_refs", {})):
        return "respond"
    if reply["variance"]:
        if row["category"] == "required":
            return "noncompliant"
        disposition = row.get("exception")
        if not valid(auth, disposition):
            return "exception"
        if not disposition["allow"]:
            return "returned"
    decision = row.get("review")
    if not valid(auth, decision):
        return "review"
    if not decision["allow"]:
        return "returned"
    if rules.dual(row):
        second = row.get("second_review")
        if not valid(auth, second) or second["actor"] in (
            row["owner"]["actor"], decision["actor"], row.get("exception", {}).get("actor")
        ):
            return "second_review"
        if not second["allow"]:
            return "returned"
    return "accepted"


def manifest(item):
    # Content address binds internal notes and signatures, without duplicating their text in the register.
    return {
        "lot": item["lot"],
        "source": item["basis"],
        "edition": item["id"],
        "document": item["sha256"],
        "deadline": item["deadline"],
        "evidence": digest(item),
        "lines": [
            {k: row[k] for k in ("line", "page", "number", "category")}
            | {
                "owner": row["owner"]["actor"],
                "reviewer": row["review"]["actor"],
                **({"second_reviewer": row["second_review"]["actor"]} if row.get("second_review") else {}),
                **({"proof_refs": row["response"]["proof_refs"]} if row["response"].get("proof_refs") else {}),
                "reference": row["response"]["reference"],
                "valid_to": row["response"]["valid_to"],
                "variance": row["response"]["variance"],
            }
            for row in item["rows"]
        ],
    }


def summarize(item, auth, current, now, basis, stage):
    issue = freeze(item, auth, current, now, basis, stage)
    rows = []
    counts = {}
    for original in item["rows"]:
        row = _refresh_rules(original)
        flag = status(row, auth, now)
        counts[flag] = counts.get(flag, 0) + 1
        rows.append(dict(**row, status=flag))
    limits = rules.lot_limits(rows)
    coverage = item.get("coverage") or _excerpt(rows)
    ready = (
        not issue
        and (coverage["mode"] == "excerpt" or coverage["complete"])
        and not any(x["exceeded"] for x in limits)
        and counts.get("accepted") == len(rows)
        and any(x.get("category") in ("required", "scored") for x in rows)
    )
    signed = item.get("decision")
    live = bool(not issue and valid(auth, signed) and (not signed["proceed"] or ready))
    packet = manifest(item) if live and signed["proceed"] else None
    return {
        **item,
        "rows": rows,
        "coverage": coverage,
        "block": issue,
        "counts": counts,
        "limits": limits,
        "ready": ready,
        "decision_live": live,
        "packet": packet,
        "checksum": digest(packet) if packet else None,
    }


def excerpts(ctx):
    signal = get_signal(ctx.db, ctx.actor, ctx.opp.signal_id)
    return [
        {
            "id": s["id"],
            "page": s["page_no"] or 1,
            "text": s["text"].replace("\r\n", "\n").replace("\r", "\n"),
            "revision": s["revision_id"],
            "start": s["char_start"],
            "end": s["char_end"],
        }
        for s in signal["spans"][:30]
        if 3 <= len(s["text"]) <= 1200
    ]


def reconfirm(window, auth, basis):
    again, _, recheck = source(window)
    ensure(
        again.jobs == auth.jobs
        and again.users == auth.users
        and again.org == auth.org
        and again.project == auth.project
        and recheck == basis,
        "staff_changed",
    )


def read(db, actor, oid):
    with project_list(db, actor, oid) as window:
        auth, linked, basis = source(window)
        revision, state = load(window)
        now = clock()
        current = feed(linked, state, now)
        probe = state.get("probe")
        books = [
            summarize(x, auth, current, now, basis, window.opp.stage)
            for x in state.get("books", [])
        ]
        # Old excerpts belong to their original source scope, not a replacement project signal.
        for n, item in enumerate(books):
            receipt = state.get("receipts", {}).get(item["id"])
            item["receipt"] = (
                receipt
                if receipt
                and item["checksum"] == receipt["checksum"]
                and valid(auth, receipt)
                else None
            )
            if item["block"] == "edition_changed":
                books[n] = {k: item[k] for k in ("id", "lot", "block")} | {
                    "rows": [],
                    "counts": {},
                    "ready": False,
                    "decision_live": False,
                }
        output = {
            "revision": revision,
            "basis": basis,
            "as_of": now.isoformat(),
            "roles": sorted(auth.roles),
            "market": linked.get("market"),
            "reference_rehearsal": get_settings().commercial_reference_rehearsal,
            "spans": excerpts(window) if auth.roles & AUTHORS else [],
            "feed": current,
            "probe": probe,
            "books": books,
            "closed": window.opp.stage in ("won", "lost"),
            "events": list(reversed(state.get("events", []))),
            "external_action_authorized": False,
            "team": [
                {"id": uid, "name": auth.users[uid]["name"]}
                for uid, roles in auth.jobs.items()
                if roles & MEMBERS
            ],
        }
        reconfirm(window, auth, basis)
        return output


def edition(cmd, books, who, auth, current, now, market, bundle=None):
    author = ticket(auth, who, ["sa", "sales", "manager"])
    old = next(
        (
            x
            for x in books
            if (x["lot"] == cmd.lot if current else x["lot"].lower() == cmd.lot.lower())
        ),
        None,
    )
    ensure(
        (old and old["id"] == str(cmd.replace))
        or (not old and not cmd.replace and len(books) < 12),
        "replace",
    )
    lot = cmd.lot
    if current:
        row = next((r for r in current["lots"] if r["lot"] == lot), None)
        ensure(
            row and row["available"] and not current["block"] and not cmd.deadline,
            "uk_lot",
        )
        if lot.startswith("~"):
            ensure(
                cmd.official_reference
                and uk.lot_reference(current["ocid"], cmd.official_reference) == lot,
                "reference",
                422,
            )
        else:
            ensure(not cmd.official_reference, "reference", 422)
        due = row["deadline"]
        enquiry = row["enquiry"]
    else:
        ensure(
            market != "GB"
            and not cmd.official_reference
            and lot
            and not lot.startswith("~")
            and cmd.deadline
            and cmd.deadline > now,
            "lot",
            422,
        )
        due = cmd.deadline.isoformat()
        enquiry = None
    if bundle:
        coverage = bundle["coverage"]
        rows = []
        for number, entry in enumerate(bundle["rows"], 1):
            info = rules.interpret(entry["text"])
            rows.append({
                **entry,
                "line": number,
                "number": number,
                "hint": rules.classify(info),
                "interpretation": info,
            })
        hashes = [file["digest"] for file in coverage["files"]]
        document_digest = hashes[0] if len(hashes) == 1 else digest(hashes)
    else:
        text = cmd.text.replace("\r\n", "\n").replace("\r", "\n")
        rows = lines(text, cmd.page)
        coverage = _excerpt(rows)
        document_digest = sha256(text.encode()).hexdigest()
    value = {
        "id": str(uuid4()),
        "basis": cmd.basis,
        "lot": lot,
        "author": author,
        "title": cmd.title,
        "confirmation": cmd.confirmation,
        "deadline": due,
        "enquiry": enquiry,
        "at": now.isoformat(),
        "sha256": document_digest,
        "rows": rows,
        "coverage": coverage,
    }
    if old:
        value["supersedes"] = {
            "id": old["id"],
            "sha256": old.get("sha256"),
            "line_count": len(old["rows"]),
        }
        books[books.index(old)] = value
    else:
        books.append(value)
    ensure(sum(len(x["rows"]) for x in books) <= 240, "capacity", 422)
    return value


def change(row, cmd, who, auth, book, now):
    row.update(_refresh_rules(row))
    action = cmd.action
    if action == "assign":
        signer = ticket(auth, who, ["sa", "sales", "manager"])
        ensure(now < cmd.due <= deadline(book["deadline"]), "due", 422)
        info = row["interpretation"]
        ensure(not info["locked"] or cmd.category == "required", "category", 422)
        corrected = row["hint"] != "unknown" and cmd.category != row["hint"]
        needs_reason = corrected or info["exception"]
        ensure(not needs_reason or (cmd.correction_reason and not cmd.same_hint), "category", 422)
        if cmd.correction_reason:
            ensure(not cmd.same_hint, "category", 422)
            row["correction_reason"] = cmd.correction_reason
        else:
            row.pop("correction_reason", None)
        owner = ticket(
            auth,
            str(cmd.owner),
            ["sa", "delivery", "sales", "finance", "legal", "manager"],
        )
        row.update(
            owner=owner, assigned=signer, category=cmd.category, due=cmd.due.isoformat()
        )
        for key in ("response", "review", "exception", "second_review"):
            row.pop(key, None)
        return
    phase = status(row, auth, now)
    ensure(phase not in ("unassigned", "reassign"), "owner")
    owner = who == row["owner"]["actor"]
    if action == "ask":
        ensure(owner, "owner", 403)
        ensure(
            phase != "clarify"
            and (not book["enquiry"] or deadline(book["enquiry"]) > now),
            "enquiry",
        )
        row["question"] = {"actor": who, "text": cmd.question, "at": now.isoformat()}
        for key in ("resolution", "response", "review", "exception", "second_review"):
            row.pop(key, None)
    elif action == "resolve":
        signer = ticket(auth, who, ["sales", "manager"])
        ensure(phase == "clarify", "question")
        row["resolution"] = {
            **signer,
            "answer": cmd.answer,
            "source": cmd.source,
            "at": now.isoformat(),
        }
        for key in ("response", "review", "exception", "second_review"):
            row.pop(key, None)
    elif action == "reply":
        ensure(owner, "owner", 403)
        ensure(phase != "clarify" and cmd.valid_to > now, "evidence", 422)
        info = row["interpretation"]
        ensure(cmd.proof_refs.keys() <= set(info["proofs"]), "proofs", 422)
        ensure(cmd.variance or rules.proof_complete(info, cmd.proof_refs), "proofs", 422)
        row["response"] = {
            **({"proof_refs": cmd.proof_refs} if cmd.proof_refs else {}),
            "text": cmd.response,
            "reference": cmd.reference,
            "quote": cmd.quote,
            "valid_to": cmd.valid_to.isoformat(),
            "variance": cmd.variance,
            "at": now.isoformat(),
        }
        row.pop("exception", None)
        row.pop("review", None)
        row.pop("second_review", None)
    else:
        ensure(not owner, "separate", 403)
        if action == "exception":
            signer = ticket(auth, who, ["legal"])
        else:
            signer = ticket(auth, who, ["manager", "sa"])
            ensure(who != row.get("exception", {}).get("actor"), "separate", 403)
        if action == "second_review":
            ensure(who != row.get("review", {}).get("actor"), "separate", 403)
        else:
            row.pop("second_review", None)
        ensure(phase == action, "phase")
        row[action] = {
            **signer,
            "allow": cmd.allow,
            "reason": cmd.reason,
            "at": now.isoformat(),
        }


def write(db, actor, oid, cmd):
    who = str(actor.user_id)
    require_open_space(db, _opportunity(db, actor, oid, "reviewer").space_id)
    bundle = None
    if cmd.action == "edition" and cmd.documents:
        # records.write still performs the optimistic revision check and exact
        # command replay. Recompute bytes first, outside the transaction.
        author = _inspect_access(db, actor, oid, cmd, previewing=False)
        db.rollback()
        bundle = _bundle(oid, author, cmd)
        ensure(bundle["coverage"]["checksum"] == cmd.preview_checksum, "document_changed")
        ensure(bundle["coverage"]["can_import"], "document_coverage", 422)
    probe = None
    if cmd.action == "probe":
        with project_list(db, actor, oid) as window:
            auth, linked, basis = source(window)
            ensure(auth.roles & AUTHORS, "job", 403)
            revision, state = load(window)
            ensure(linked.get("uk") and basis == cmd.basis, "binding")
            last = state.get("probe")
            # Identical retries replay the stored command without causing another public fetch.
            replay = last and last["request"] == digest([who, cmd.idempotency_key])
            if not replay:
                ensure(revision == cmd.expected_revision, "revision")
                ensure(not last or deadline(last["retry"]) <= clock(), "cooldown", 429)
        if not replay:
            db.rollback()
            probe = quota.probe(db, actor, linked["uk"], clock())
            probe.update(
                against=linked["uk"]["fingerprint"],
                at=clock().isoformat(),
                request=digest([who, cmd.idempotency_key]),
            )
    opp = locked_opp(db, actor, oid)
    require_open_space(db, opp.space_id)

    def apply(_id, old):
        with project_list(db, actor, oid) as ctx:
            auth, linked, basis = source(ctx)
            ensure(basis == cmd.basis, "basis")
            now = clock()
            state = deepcopy(old)
            books = state.setdefault("books", [])
            current = feed(linked, state, now)
            item = None
            if cmd.action == "probe":
                ensure(auth.roles & AUTHORS and probe, "probe", 403)
                state["probe"] = probe
            else:
                ensure(ctx.opp.stage not in ("lost", "won"), "closed")
                if cmd.action == "edition":
                    item = edition(
                        cmd, books, who, auth, current, now, linked.get("market"), bundle
                    )
                    if bundle:
                        ensure(item["author"] == author, "staff_changed")
                    if cmd.span:
                        span = next(
                            (s for s in excerpts(ctx) if s["id"] == str(cmd.span)), None
                        )
                        ensure(
                            span
                            and span["text"] == cmd.text
                            and span["page"] == cmd.page,
                            "span",
                        )
                        item["anchor"] = {k: v for k, v in span.items() if k != "text"}
                    if cmd.replace:
                        state.get("receipts", {}).pop(str(cmd.replace), None)
                else:
                    item = next((x for x in books if x["id"] == str(cmd.edition)), None)
                    ensure(item, "edition")
                    view = summarize(item, auth, current, now, basis, ctx.opp.stage)
                    ensure(not view["block"], "blocked")
                    if cmd.action != "verify":
                        state.get("receipts", {}).pop(str(cmd.edition), None)
                    if cmd.action == "verify":
                        ensure(view["checksum"] == cmd.checksum, "checksum")
                        ensure(who != item["decision"]["actor"], "separate", 403)
                        verifier = ticket(
                            auth,
                            who,
                            ["sales", "sa", "delivery", "finance", "legal", "manager"],
                        )
                        state.setdefault("receipts", {})[item["id"]] = {
                            **verifier,
                            "checksum": cmd.checksum,
                            "at": now.isoformat(),
                        }
                    elif cmd.action == "decide":
                        manager = ticket(auth, who, ["manager"])
                        ensure(not cmd.proceed or view["ready"], "incomplete")
                        item["decision"] = {
                            **manager,
                            "proceed": cmd.proceed,
                            "reason": cmd.reason,
                            "at": now.isoformat(),
                        }
                    else:
                        ensure(1 <= cmd.line <= len(item["rows"]), "line", 422)
                        row = item["rows"][cmd.line - 1]
                        row.update(_refresh_rules(row))
                        if cmd.action == "assign" and cmd.same_hint:
                            ensure(
                                not row.get("owner") and row["hint"] != "unknown" and not row["interpretation"]["exception"],
                                "batch",
                            )
                            for sibling in item["rows"]:
                                if (
                                    not sibling.get("owner")
                                    and hint(sibling["text"]) == row["hint"]
                                    and not rules.interpret(sibling["text"])["exception"]
                                ):
                                    change(sibling, cmd, who, auth, item, now)
                        else:
                            change(row, cmd, who, auth, item, now)
                        item.pop("decision", None)
            event = {
                "at": now.isoformat(),
                "action": cmd.action,
                "actor": who,
                "edition": item and item["id"],
                "line": getattr(cmd, "line", None),
            }
            if cmd.action == "verify":
                event["checksum"] = cmd.checksum
            state["events"] = [*state.get("events", [])[-29:], event]
            reconfirm(ctx, auth, basis)
            return state

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)
