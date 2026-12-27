"""Explicit, per-invitation controls. Nothing here widens legacy space roles."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.services import commercial_v5_org as org
from app.services.commercial_runtime import digest

# Keep in sync with the af.partner.2 offline migration tool.
SCHEMA = "af.partner.2"
TEMPLATES = {
    "joint_bid": {"read", "claim", "supply"},
    "subcontract": {"read", "report"},
}
Registration = Annotated[str, Field(pattern="^[A-Z]{2}:[A-Z0-9][A-Z0-9-]{1,70}$")]
RIGHTS = Literal["price", "claim", "report", "supply"]


def allow(value):
    if not value:
        raise HTTPException(403, {"code": "partner_access_denied"})


def expect(value, code="partner_changed"):
    if not value:
        raise HTTPException(409, {"code": code})


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invite: UUID


class Bind(Target):
    host_registration: Registration
    partner_registration: Registration
    template: Literal["joint_bid", "subcontract"]
    verified: StrictBool
    evidence_ref: str = Field(min_length=1, max_length=120)


class Accept(Target):
    registration: Registration
    confirmed: StrictBool


class Attachment(Target):
    text: str = Field(min_length=1, max_length=32000)
    reviewed: StrictBool


class Version(Target):
    link: UUID
    version: int = Field(strict=True, ge=1)


class Temporary(Target):
    right: RIGHTS
    minutes: int = Field(strict=True, ge=1, le=1440)


class Exercise(Target):
    right: RIGHTS
    reference: str = Field(min_length=1, max_length=80)


class Review(Target):
    extension: UUID


INPUTS = {
    "bind": Bind,
    "accept": Accept,
    "revoke": Target,
    "attach": Attachment,
    "open": Version,
    "audit": Target,
    "ack": Version,
    "withdraw": Version,
    "request": Temporary,
    "approve": Review,
    "cancel": Review,
    "record": Exercise,
}


@dataclass
class Access:
    organization: dict
    users: dict
    me: dict
    invite: str
    item: dict
    now: datetime
    selected: bool
    cutoff: datetime

    @property
    def host(self):
        return self.me["role"] in ("manager", "reviewer")

    @property
    def subject(self):
        return org.identity(self.organization, self.me, self.users)

    @property
    def native(self):
        return (
            set(self.item["actions"])
            if self.selected
            else set(self.item["actions"]) & {"read", "claim"}
        )

    @property
    def agreement(self):
        return self.organization["agreements"][self.item["agreement"]]

    def ticket(self):
        return {
            "member": self.me["id"],
            "epoch": self.me["epoch"],
            "subject": self.subject,
        }

    def reviewer_active(self, ticket):
        person = self.organization["members"].get(ticket["member"])
        return bool(
            person
            and person["epoch"] == ticket["epoch"]
            and person["role"] in ("manager", "reviewer")
            and org.identity(self.organization, person, self.users) == ticket["subject"]
            and ticket["subject"]
            and ticket["subject"] != self.item["identity"]
            and not org.stale(self.organization, person, self.now)
        )

    def fingerprint(self):
        return digest(
            [
                SCHEMA,
                self.organization["id"],
                self.organization["name"],
                self.invite,
                self.agreement,
                self.item["partner"],
                self.item["member"],
                self.item["identity"],
                self.item["epoch"],
                self.item["project"],
                self.item["lot"],
                self.item["process"],
                self.item["reference"],
                self.item["actions"],
                self.cutoff.isoformat(),
            ]
        )

    def status(self, scope):
        if not scope:
            return "unbound"
        if (
            scope.get("revoked")
            or scope["basis"] != self.fingerprint()
            or not self.reviewer_active(scope["issuer"])
        ):
            return "revoked"
        return "active" if scope.get("accepted") else "pending"

    def grants(self, scope):
        base = self.native & TEMPLATES[scope["template"]]
        ext = scope.get("extension")
        if not ext:
            return base, None
        active = {r["subject"] for r in ext["reviews"] if self.reviewer_active(r)}
        summary = {k: ext[k] for k in ("id", "right", "until")}
        active_window = org.dt(ext["until"]) > self.now and ext["right"] in self.native
        enabled = active_window and len(active) >= 2
        summary.update(
            reviews=len(active),
            can_approve=self.host
            and active_window
            and not enabled
            and self.subject not in active,
            state="approved" if enabled else "pending" if active_window else "expired",
        )
        return base | ({ext["right"]} if enabled else set()), summary


def registration_check(scopes, c, cmd):
    # Avoid same-name matching and inconsistent registrations in this project.
    by_code = {}
    by_id = {}
    pairs = [
        (c.organization["id"], cmd.host_registration),
        (c.item["partner"], cmd.partner_registration),
    ]
    expect(pairs[0][0] != pairs[1][0], "partner_registry_conflict")
    for scope in scopes.values():
        if not scope.get("revoked"):
            pairs.extend(scope["registry"].items())
    for entity, registration in pairs:
        expect(
            by_code.setdefault(entity, registration) == registration
            and by_id.setdefault(registration, entity) == entity,
            "partner_registry_conflict",
        )
    return {
        c.organization["id"]: cmd.host_registration,
        c.item["partner"]: cmd.partner_registration,
    }


def valid_file(scope, cmd):
    item = scope.get("file")
    expect(
        item
        and item["link"] == str(cmd.link)
        and item["version"] == cmd.version
        and not item.get("withdrawn"),
        "partner_file_expired",
    )
    return item


def apply(scopes, c, action, cmd):
    scope = scopes.get(c.invite)
    status = c.status(scope)
    at = c.now.isoformat()
    if action == "bind":
        allow(
            c.host
            and c.me["role"] == "manager"
            and cmd.verified
            and cmd.evidence_ref.strip()
        )
        expect(status == "unbound")
        scope = scopes[c.invite] = {
            "registry": registration_check(scopes, c, cmd),
            "basis": c.fingerprint(),
            "issuer": c.ticket(),
            "evidence": digest(cmd.evidence_ref),
            "template": cmd.template,
            "events": [],
        }
    elif action == "revoke":
        allow(c.host)
        expect(scope and not scope.get("revoked"))
        scope["revoked"] = at
        scope.pop("file", None)
        scope.pop("extension", None)
    elif action == "accept":
        allow(
            not c.host
            and status == "pending"
            and cmd.confirmed
            and cmd.registration == scope["registry"][c.item["partner"]]
        )
        scope["accepted"] = at
    else:
        allow(status == "active")
        grants, summary = c.grants(scope)
        if action == "attach":
            allow(c.host and cmd.reviewed and cmd.text.strip())
            if len(cmd.text.encode()) > 32000 or any(
                not (ch.isprintable() or ch in "\r\n\t") for ch in cmd.text
            ):
                raise ValueError("text_file")
            old = scope.get("file")
            scope["file"] = {
                "link": str(uuid4()),
                "version": old["version"] + 1 if old else 1,
                "body": cmd.text,
                "checksum": sha256(cmd.text.encode()).hexdigest(),
                "acknowledged": False,
            }
        elif action in {"ack", "withdraw"}:
            item = valid_file(scope, cmd)
            if action == "ack":
                allow(not c.host)
                expect(not item["acknowledged"])
                item["acknowledged"] = True
            else:
                allow(c.host)
                item.update(withdrawn=True, acknowledged=False)
                item.pop("body")
        elif action == "request":
            allow(c.host and cmd.right in c.native - grants)
            expect(not summary or summary["state"] == "expired")
            until = c.now + timedelta(minutes=cmd.minutes)
            expect(until <= c.cutoff, "partner_extension_window")
            scope["extension"] = {
                "id": str(uuid4()),
                "right": cmd.right,
                "until": until.isoformat(),
                "reviews": [c.ticket()],
            }
        elif action in {"approve", "cancel"}:
            allow(c.host)
            expect(summary and summary["id"] == str(cmd.extension))
            if action == "approve":
                allow(summary["can_approve"])
                scope["extension"]["reviews"].append(c.ticket())
            else:
                scope.pop("extension")
        elif action == "record":
            allow(not c.host and cmd.right in grants and cmd.reference.strip())
        else:
            raise ValueError("action")
    event = {
        "id": str(uuid4()),
        "kind": action,
        "at": at,
        "member": c.me["id"],
        "side": "host" if c.host else "partner",
    }
    if action in {"attach", "ack", "withdraw"}:
        event["version"] = scope["file"]["version"]
    if action == "record":
        event.update(right=cmd.right, reference_hash=digest(cmd.reference))
    expect(
        len(scope["events"]) < 500 or action in {"withdraw", "revoke", "cancel"},
        "partner_event_limit",
    )
    scope["events"].append(event)
