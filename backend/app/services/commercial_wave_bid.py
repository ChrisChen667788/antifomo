"""Read-only review of live bid material on an authorised project."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from app.services import commercial_bid as bids
from app.services import commercial_business as business
from app.services import commercial_r12_bid as books
from app.services import commercial_response_collaboration as joint
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_wave_bid_files as files
from app.services import commercial_wave_bid_pages as pages
from app.services import commercial_wave_bid_quote as quote
from app.services.commercial_runtime import digest

Lot = Annotated[str, Field(min_length=1, max_length=300)]
Day = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class Scan(quote.Strict):
    action: Literal["scan"] = "scan"


class Bound(quote.Strict):
    stamp: files.Hash
    lot: Lot


class Dates(quote.Strict):
    deadline: Day
    opening: Day
    performance: Day


class Extension(Bound):
    action: Literal["delay"]
    dates: Dates


class Arithmetic(Bound):
    action: Literal["quote"]
    quote_sheet: quote.Quote


class Consult(Bound):
    action: Literal["book"]
    bid_id: Annotated[str, Field(min_length=36, max_length=36)]


class Selected(Bound):
    bid_id: Annotated[str, Field(min_length=36, max_length=36)]
    book_stamp: files.Hash


class Reply(Selected):
    action: Literal["reply"]
    source: files.Hash
    targets: list[quote.LineId] = Field(min_length=1, max_length=80)


class Compare(Selected):
    action: Literal["compare"]
    sheets: files.Sheets


class Overlay(Selected):
    action: Literal["seals"]
    layout: files.Layout


class Freeze(Selected):
    action: Literal["freeze"]
    terms: files.Terms


class Restore(Selected):
    action: Literal["restore"]
    terms: files.Terms
    snapshot: files.Hash


COMMANDS = {
    "scan": Scan,
    "delay": Extension,
    "quote": Arithmetic,
    "book": Consult,
    "reply": Reply,
    "compare": Compare,
    "seals": Overlay,
    "freeze": Freeze,
    "restore": Restore,
}


def source(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    view = volumes.read(db, actor, oid)
    lots = {v["lot"]: v for v in view["volumes"]}
    visible = {}
    for item in bids.list_bids(db, actor, oid)["items"]:
        data = item["data"]
        lot = data["package_key"]
        if (
            view["lot_access"]["restricted"]
            and "manager" not in view["roles"]
            and lot not in lots
        ) or data["terminated"]:
            continue
        if any(row.get("status") == "restricted" for row in data["rows"]):
            continue
        visible[str(item["id"])] = [lot, item["revision"]]
    # A project change, expired grant, re-import or assignment invalidates a prior result.
    fence = digest(
        [
            str(actor.user_id),
            str(opp.space_id),
            str(oid),
            opp.revision,
            view["roles"],
            view["basis"],
            view["revision"],
            view["lot_access"],
            visible,
            [
                [
                    k,
                    v["id"],
                    v["block"],
                    v["invalid_prior"],
                    v["missing"],
                    digest(
                        [
                            [
                                r["ref"],
                                r["status"],
                                r["owner"],
                                r.get("check") and digest(r["check"]),
                            ]
                            for r in v["rows"]
                        ]
                    ),
                ]
                for k, v in lots.items()
            ],
        ]
    )
    return fence, lots, view["proofs"], visible


def authorised_book(db, actor, oid, cmd):
    bid_id = UUID(cmd.bid_id)
    info = joint.read(db, actor, oid, bid_id)
    book = books.read(db, actor, oid, bid_id)
    files.current(
        info["lot"] == book["package_key"] == cmd.lot
        and info["revision"] == book["revision"]
        and info["bid_revision"] == book["bid_revision"]
        and not book.get("reference_recheck_required")
    )
    replies = {key: book["sources"][key] for key in book["reply_keys"]}
    usable = files.authorised_release(info)
    stamp = digest(
        [
            str(actor.user_id),
            str(oid),
            str(bid_id),
            info["revision"],
            info["bid_revision"],
            info["dispatch_revision"],
            info["sheet"]["sheet"],
            info["release"],
            usable,
            info["stops"],
            [digest(r) for r in replies.values()],
            [s["version"] for s in info["sections"]],
        ]
    )
    return stamp, info, replies


def inspect_book(db, actor, oid, cmd):
    bid_id = UUID(cmd.bid_id)
    stamp, view, replies = authorised_book(db, actor, oid, cmd)
    if cmd.action == "book":
        result = {
            "book_stamp": stamp,
            "questions": len(view["sheet"]["rows"]),
            "sections": [
                {"id": s["id"], "heading": s["heading"]} for s in view["sections"]
            ],
            "formats": view["release"]["formats"]
            if files.authorised_release(view)
            else [],
            "replies": [
                {"source": k, "excerpt": v["quote"][:200]} for k, v in replies.items()
            ],
        }
    else:
        files.current(cmd.book_stamp == stamp)
        if cmd.action == "reply":
            files.current(cmd.source in replies)
            result = replies[cmd.source]
        elif cmd.action == "compare":
            result = files.workbook_diff(view, cmd.sheets)
        else:
            package = files.checked_package(db, actor, oid, bid_id, view)
            if cmd.action == "seals":
                result = files.seal_checks(package, view, cmd.layout)
            else:
                result = files.freeze(view, bid_id, cmd.terms)
                if cmd.action == "restore":
                    result = files.reconstruct(package, view, result, cmd.snapshot)
    files.current(authorised_book(db, actor, oid, cmd)[0] == stamp)
    return result


def analyse(db, actor, oid, command):
    action = command.get("action", "scan")
    if not isinstance(action, str) or action not in COMMANDS:
        raise ValueError("unknown")
    cmd = COMMANDS[action].model_validate(command)
    stamp, lots, proofs, visible = source(db, actor, oid)
    if action == "scan":
        result = {
            "books": [{"id": k, "lot": v[0]} for k, v in visible.items()],
            "volumes": [
                {
                    "lot": lot,
                    "id": v["id"],
                    "pages": v["total"],
                    "dates": {point: v[point][:10] for point in pages.POINTS},
                    **pages.audit(v),
                }
                for lot, v in lots.items()
            ],
        }
    else:
        files.current(stamp == cmd.stamp)
        vol = lots.get(cmd.lot)
        if vol is None and not any(lot == cmd.lot for lot, _ in visible.values()):
            raise HTTPException(403, "bid_review_access")
        if action in {"delay", "reply"}:
            files.current(vol is not None)
        if action == "quote":
            result = quote.review(cmd.quote_sheet)
            result["sheet_digest"] = digest(
                cmd.quote_sheet.model_dump(by_alias=True, exclude_unset=True)
            )
        elif action == "delay":
            result = pages.delay(vol, proofs, cmd.dates.model_dump())
        else:
            if cmd.bid_id not in visible or visible[cmd.bid_id][0] != cmd.lot:
                raise HTTPException(403, "bid_review_access")
            result = inspect_book(db, actor, oid, cmd)
            if action == "reply":
                result = {
                    "source": cmd.source,
                    "matches": pages.track(vol, result["quote"], cmd.targets),
                }
    # A long inspection must not outlive a grant or return an obsolete job.
    db.expire_all()
    files.current(source(db, actor, oid)[0] == stamp)
    return {
        "stamp": stamp,
        "action": action,
        "lot": getattr(cmd, "lot", None),
        "result": result,
        "manual_review": True,
        "write_allowed": False,
    }
