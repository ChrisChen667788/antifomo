"""Mount-only partner PDF pilot. No listener, document parser, public URLs or tenant discovery."""

import base64
import re
import secrets
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.services import commercial_business as business
from app.services import commercial_wave_partner as partner
from app.services import commercial_work_record as records
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from app.services.commercial_wave_partner_policy import allow, expect
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

KIND = "wave_partner_pdf_lab"
LIMIT = 256 * 1024
router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["partner-pdf"],
)


class Status(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["status"]
    lot: str = Field(min_length=1, max_length=120)


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    idempotency_key: str = Field(pattern="^[A-Za-z0-9_-]{1,64}$")


class Upload(Write):
    action: Literal["upload"]
    lot: str = Field(min_length=1, max_length=120)
    reviewed: bool
    pdf: str = Field(min_length=1, max_length=((LIMIT + 2) // 3) * 4)


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    lot: str = Field(min_length=1, max_length=120)
    link: str = Field(pattern="^[a-f0-9-]{36}$")
    version: int = Field(ge=1)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


class Open(Reference):
    action: Literal["open"]


class Acknowledge(Write, Reference):
    action: Literal["ack"]
    receipt: str = Field(pattern="^[a-f0-9]{64}$")
    confirmed: bool


class Dispute(Write, Reference):
    action: Literal["dispute"]
    reason: Literal["wrong_version", "incomplete", "scope"]


class Decide(Write, Reference):
    action: Literal["respond", "resolve"]
    decision: Literal["retain", "replace"]
    evidence: str = Field(pattern="^[a-f0-9]{64}$")


class Withdraw(Write, Reference):
    action: Literal["withdraw"]


Command = Annotated[
    Status | Upload | Open | Acknowledge | Withdraw | Dispute | Decide,
    Field(discriminator="action"),
]


def pdf_bytes(encoded, pins):
    """Pins are the trust boundary. Header and token checks only catch operator mistakes."""
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (TypeError, ValueError):
        raw = b""
    if (
        not raw
        or len(raw) > LIMIT
        or base64.b64encode(raw).decode() != encoded
        or not re.match(rb"%PDF-1\.[0-7][\r\n]", raw)
        or not raw.rstrip().endswith(b"%%EOF")
        or raw.count(b"%%EOF") != 1
        or re.search(
            rb"#[0-9a-fA-F]{2}|/(?:Encrypt|JavaScript|JS|OpenAction|AA|Launch|RichMedia|EmbeddedFile|Filespec|AcroForm|XFA|URI|SubmitForm|GoToR|ObjStm)\b",
            raw,
        )
    ):
        raise HTTPException(422, {"code": "partner_pdf_invalid"})
    checksum = sha256(raw).hexdigest()
    allow(checksum in pins)
    return raw, checksum


def authorize(db, actor, oid, key, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sid = opp.space_id
    require_open_space(db, sid)
    c = partner.contexts(db, actor, opp, lock=True).get(key)
    allow(c and cmd.lot == c.item["lot"])
    rows = records.documents(db, actor, sid, partner.KIND, oid, object_key=str(oid))
    scope = rows[0]["data"]["scopes"].get(key) if rows else None
    allow(c.status(scope) == "active" and "read" in c.grants(scope)[0])
    if c.host:
        allow(c.me["role"] == "manager" and c.ticket() == scope["issuer"])
        allow(cmd.action in {"status", "upload", "withdraw", "respond"})
    else:
        allow(cmd.action in {"status", "open", "ack", "dispute", "resolve"})
    binding = digest(
        [scope[k] for k in ("basis", "issuer", "accepted", "registry", "template")]
    )
    return sid, c, binding


@router.post("/partner-pdf/{invite}")
def partner_pdf(
    oid: UUID, invite: UUID, cmd: Command, request: Request, db: DB, actor: Actor
):
    key = str(invite)
    sid, c, binding = authorize(db, actor, oid, key, cmd)
    record_key = digest([str(oid), key, cmd.lot])

    def pins():
        approved = getattr(request.app.state, "partner_pdf_pins", {})
        allowed = approved.get((str(oid), key, cmd.lot))
        return allowed if isinstance(allowed, frozenset) else frozenset()

    def current():
        rows = records.documents(db, actor, sid, KIND, oid, object_key=record_key)
        return (rows[0]["revision"], rows[0]["data"]) if rows else (0, {})

    def view(basis):
        revision, item = current()
        result = {"revision": revision, "lot": cmd.lot, "file": None}
        if item and item.get("binding") == basis:
            result["cases"] = item.get("cases", [])
        if item and not item.get("withdrawn"):
            allow(item["binding"] == basis)
            if item["sha256"] not in pins():
                # The issuing manager may retire a blocked item without opening it.
                allow(c.host)
                result["blocked"] = True
            fields = ("link", "version", "sha256", "size", "acknowledged")
            result["file"] = {k: item[k] for k in fields}
            if result.get("blocked"):
                result["file"]["acknowledged"] = False
        return result

    def check_target(item):
        expect(
            item
            and not item.get("withdrawn")
            and item["binding"] == binding
            and all(item[k] == getattr(cmd, k) for k in ("link", "version", "sha256")),
            "partner_file_expired",
        )

    if isinstance(cmd, Status):
        return view(binding)
    if isinstance(cmd, Open):
        _, item = current()
        check_target(item)
        raw, checksum = pdf_bytes(item["pdf"], pins())
        expect(checksum == item["sha256"] and len(raw) == item["size"])
        return Response(
            content=raw,
            media_type="application/pdf",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f'attachment; filename="partner-v{cmd.version}.pdf"',
                "Content-Security-Policy": "default-src 'none'; sandbox",
                "X-Content-Type-Options": "nosniff",
                "X-Partner-Receipt": item["receipt"],
            },
        )
    if isinstance(cmd, Upload):
        allow(cmd.reviewed)
        raw, checksum = pdf_bytes(cmd.pdf, pins())

    def change(_id, old):
        cases = old.get("cases", []) if old.get("binding") == binding else []
        active = cases and cases[-1]["stage"] in ("frozen", "reviewed")
        if isinstance(cmd, Upload):
            expect(not active, "partner_file_frozen")
            return {
                "cases": cases,
                "binding": binding,
                "link": str(uuid4()),
                "version": old.get("version", 0) + 1,
                "pdf": cmd.pdf,
                "size": len(raw),
                "sha256": checksum,
                "acknowledged": False,
                "receipt": secrets.token_hex(32),
            }
        check_target(old)
        if isinstance(cmd, Withdraw):
            # Safety removal always wins, including when a pin is no longer valid.
            if active:
                cases = [
                    *cases[:-1],
                    {**cases[-1], "stage": "withdrawn", "at": c.now.isoformat()},
                ]
            return {
                "binding": binding,
                "version": old["version"],
                "withdrawn": True,
                "cases": cases,
            }
        allow(old["sha256"] in pins())
        if isinstance(cmd, (Dispute, Decide)):
            at = c.now.isoformat()
            if isinstance(cmd, Dispute):
                expect(not cases or cases[-1]["version"] < cmd.version)
                row = {
                    "stage": "frozen",
                    "reason": cmd.reason,
                    "opened_at": at,
                    "version": cmd.version,
                    "sha256": cmd.sha256,
                }
            else:
                expect(active and cases[-1]["version"] == cmd.version)
                row = cases[-1]
                cases = cases[:-1]
                if cmd.action == "respond":
                    expect(row["stage"] == "frozen")
                    row = {
                        **row,
                        "stage": "reviewed",
                        "reviewed_at": at,
                        "review_ref": cmd.evidence,
                        "decision": cmd.decision,
                    }
                else:
                    expect(
                        row["stage"] == "reviewed" and row["decision"] == cmd.decision
                    )
                    row = {
                        **row,
                        "stage": "resolved",
                        "closed_at": at,
                        "resolution_ref": cmd.evidence,
                    }
            return {**old, "cases": [*cases, row], "acknowledged": False}
        if isinstance(cmd, Acknowledge):
            expect(
                not active
                and not (
                    cases
                    and cases[-1]["version"] == cmd.version
                    and cases[-1].get("decision") == "replace"
                ),
                "partner_file_frozen",
            )
            allow(
                cmd.confirmed
                and old["sha256"] in pins()
                and secrets.compare_digest(cmd.receipt, old["receipt"])
            )
            expect(not old["acknowledged"])
            return {**old, "acknowledged": True, "acknowledged_at": c.now.isoformat()}
        raise HTTPException(422, "unknown_command")

    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=KIND,
        object_key=record_key,
        command=cmd,
        expected=cmd.revision,
        create_data=change,
    )
    # Never return a saved revision (including on idempotent replay).
    _, _, fresh_binding = authorize(db, actor, oid, key, cmd)
    return view(fresh_binding)
