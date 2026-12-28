"""Opt-in collaboration on scan/1 projections, outside the default application.

An operator submits the actual native inspection command. Recompute its image,
page and block bindings on the server; never import manifest votes as identity.
"""

from copy import deepcopy
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.services import commercial_bidroom as bids
from app.services import commercial_business as business
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_v3_volumes_access as access
from app.services import commercial_v5_org as org
from app.services import commercial_wave_scan as scan
from app.services import commercial_work_record as records
from app.services.commercial_list_scope import project_list
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from app.services.commercial_wave_scan_images import Digest, Record
from fastapi import APIRouter, Depends, HTTPException
from PIL import Image
from pydantic import Field

KIND = "wave_scan_team_v1"
router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["team-scan"],
)
RequestId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{8,96}$")]
Organization = Annotated[str, Field(min_length=36, max_length=36)]


class Catalog(Record):
    action: Literal["list"] = "list"


class Submit(Record):
    action: Literal["submit"]
    organization: Organization
    command: scan.Inspect
    idempotency_key: RequestId


class Find(Record):
    action: Literal["search"]
    batch: Digest
    channel: Literal["body", "note"] = "body"
    term: str = Field(min_length=1, max_length=120)


class Inspect(Record):
    action: Literal["open"]
    batch: Digest


class Decide(Record):
    action: Literal["vote"]
    batch: Digest
    target: Digest
    expected: int = Field(ge=1)
    choice: Literal["accept", "reject"]
    idempotency_key: RequestId


class Receipt(Record):
    action: Literal["submit"]
    batch: Digest
    stamp: Digest
    idempotency_key: RequestId


def must(condition, status=403):
    if not condition:
        raise HTTPException(status, "team_scan_review")


def normalized(text):
    return " ".join(normalize("NFKC", text).casefold().split())


class Context:
    def __init__(self, db, actor, oid):
        self.db, self.actor, self.oid = db, actor, oid
        self.sid = business._opportunity(db, actor, oid, "reviewer").space_id
        self.stamp, available = scan.sources(db, actor, oid)
        self.available = {v["lot"]: v for v in available}
        self.project, _ = org.project(db, actor, self.sid, str(oid))
        with project_list(db, actor, oid) as ctx:
            self.auth, _, basis = bids.source(ctx)
            _, raw = volumes._load(ctx, basis, raw=True)
            self.policy = (
                {"lot_access": raw["lot_access"]} if "lot_access" in raw else {}
            )
            bids.reconfirm(ctx, self.auth, basis)
        state = org.state(db, actor, self.sid)
        self.now = org.clock()
        self.teams = {}
        self.current = {}
        self.user = str(actor.user_id)
        for key, team in state["data"].get("organizations", {}).items():
            if team.get("paused") or team["projects"].get(str(oid)) != self.project:
                continue
            me = org.member(team, self.auth.users, actor)
            if not me or me["role"] not in ("manager", "reviewer", "staff"):
                continue
            person = org.identity(team, me, self.auth.users)
            if not person or org.stale(team, me, self.now):
                continue
            self.teams[key] = team
            self.current[key] = {
                **bids.ticket(self.auth, self.user, volumes.ALL),
                "id": me["id"],
                "epoch": me["epoch"],
                "person": person,
                "role": me["role"],
            }
        self.fence = digest([self.stamp, state["revision"], self.project, self.current])

    def active(self, team_id, lot, ticket):
        team = self.teams.get(team_id)
        if not team or lot not in self.available:
            return False
        user = ticket["actor"]
        allowed = access.allowed(self.policy, self.auth, user, bids.clock())
        member = team["members"].get(ticket["id"])
        return bool(
            (allowed is None or lot in allowed)
            and member
            and member["account"] == user
            and member["epoch"] == ticket["epoch"]
            and member["role"] == ticket["role"]
            and not org.stale(team, member, self.now)
            and org.identity(team, member, self.auth.users) == ticket["person"]
            and bids.valid(self.auth, ticket)
        )

    def grant_generation(self, ticket):
        # Invitations to a lot are replace-all. A new allowlist must never
        # reactivate an old vote, even if the same person gets that lot again.
        if "manager" in self.auth.jobs.get(ticket["actor"], ()):
            return None
        return self.policy.get("lot_access", {}).get("id")

    def accessible(self, data):
        return (
            data["source"] == self.available.get(data["lot"])
            and data["project"] == self.project
            and self.active(data["organization"], data["lot"], data["author"])
        )

    def documents(self, batch=None):
        views = records.documents(
            self.db, self.actor, self.sid, KIND, self.oid, object_key=batch
        )
        return [v for v in views if self.accessible(v["data"])]

    def recheck(self):
        self.db.expire_all()
        current = Context(self.db, self.actor, self.oid)
        must(self.fence == current.fence, 409)
        return current


def inspect(db, actor, oid, cmd):
    supplied = cmd.command
    context = Context(db, actor, oid)
    must(cmd.organization in context.teams)
    must(context.auth.roles.intersection(volumes.WRITERS))
    must(supplied.lot in context.available)
    must(context.stamp == supplied.stamp, 409)
    report = scan.analyse(db, actor, oid, supplied.model_dump())["result"]
    blocks = {}
    index = {"body": [], "note": []}
    for page in report["pages"]:
        for group, key in (("body", "reading"), ("note", "margin_notes")):
            for block in page["layout"][key]:
                must(not block["votes"], 422)
                target = block["target_sha256"]
                must(target not in blocks, 422)
                blocks[target] = {
                    "target": target,
                    "page": page["physical"],
                    "part": page["part"],
                    "document": page["document"],
                    "image": page["sha256"],
                    "clockwise": page["clockwise"],
                    "exif_orientation": page["exif_orientation"],
                    "size": list(page["result_size"]),
                    "rect": block["rect"],
                    "kind": block["kind"],
                    "column": block["column"],
                    "raw": block["raw"],
                    "events": [],
                }
                index[group].append(target)
    must(0 < len(blocks) <= 160, 422)
    source = context.available[supplied.lot]
    batch = digest(
        [
            KIND,
            str(oid),
            cmd.organization,
            context.project,
            source,
            supplied.start,
            report["manifest"],
        ]
    )
    return context.fence, {
        "batch": batch,
        "organization": cmd.organization,
        "source": source,
        "project": context.project,
        "lot": supplied.lot,
        "binding": report["binding"],
        "manifest": report["manifest"],
        "index": index,
        "blocks": blocks,
        "author": context.current[cmd.organization],
    }


def distinct(person, other):
    return person["actor"] != other["actor"] and person["person"] != other["person"]


def ballot(ctx, data, block):
    key = data["organization"]
    current = ctx.current[key]
    pairs = []
    for event in block["events"]:
        # A tie-break applies to precisely the preceding pair only. A stale
        # signature closes that round. A fresh round retains the full history.
        if event["grant_generation"] != ctx.grant_generation(
            event["ticket"]
        ) or not ctx.active(key, data["lot"], event["ticket"]):
            pairs = []
        elif event["position"] == 1:
            pairs = [event]
        elif event["position"] == len(pairs) + 1:
            pairs.append(event)
        else:
            pairs = []
    if len(pairs) < 2:
        state = "awaiting_pair"
    elif len(pairs) == 3:
        state = "adjudicated"
    elif pairs[0]["choice"] == pairs[1]["choice"]:
        state = "agreed"
    else:
        state = "needs_third"
    eligible = (
        state in ("awaiting_pair", "needs_third")
        and current["role"] in ("manager", "reviewer")
        and distinct(current, data["author"])
        and all(distinct(current, r["ticket"]) for r in pairs)
    )
    return state, pairs, eligible


def cast(ctx, cmd, old):
    must(old and ctx.accessible(old))
    data = deepcopy(old)
    block = data["blocks"].get(cmd.target)
    must(block, 409)
    state, current, eligible = ballot(ctx, data, block)
    must(eligible)
    must(sum(len(b["events"]) for b in data["blocks"].values()) < 500, 409)
    block["events"].append(
        {
            "at": org.clock().isoformat(),
            "position": len(current) + 1,
            "stage": "third" if state == "needs_third" else "pair",
            "ticket": ctx.current[data["organization"]],
            "grant_generation": ctx.grant_generation(ctx.current[data["organization"]]),
            "choice": cmd.choice,
        }
    )
    return data


def project_block(ctx, data, block):
    state, pairs, eligible = ballot(ctx, data, block)
    me = ctx.current[data["organization"]]
    history = []
    for event in block["events"]:
        current = event in pairs
        visible = current and (len(pairs) >= 2 or not distinct(me, event["ticket"]))
        history.append(
            {
                "at": event["at"],
                "stage": event["stage"],
                "current": current,
                "member": event["ticket"]["id"] if current else None,
                "choice": event["choice"] if visible else None,
            }
        )
    return {
        **{k: v for k, v in block.items() if k != "events"},
        "state": state,
        "decision": pairs[-1]["choice"] if state in ("agreed", "adjudicated") else None,
        "can_vote": eligible,
        "history": history,
        "commitment": False,
    }


def output(ctx, cmd):
    if isinstance(cmd, Catalog):
        return {
            "stamp": ctx.stamp,
            "teams": [
                {"id": key, "name": team["name"]} for key, team in ctx.teams.items()
            ],
            "volumes": list(ctx.available.values()) if ctx.teams else [],
            "batches": [
                {
                    **{k: r["data"][k] for k in ("batch", "lot", "organization")},
                    "revision": r["revision"],
                }
                for r in ctx.documents()
            ],
        }
    docs = ctx.documents(cmd.batch)
    must(len(docs) == 1)
    data = docs[0]["data"]
    key = data["organization"]
    idx = data["index"]
    if isinstance(cmd, Find):
        term = normalized(cmd.term)
        must(term, 422)
        targets = [
            i for i in idx[cmd.channel] if term in normalized(data["blocks"][i]["raw"])
        ]
    else:
        targets = idx["body"] + idx["note"]
    visible = [project_block(ctx, data, data["blocks"][i]) for i in targets]
    counts = {
        status: sum(b["state"] == status for b in visible)
        for status in ("awaiting_pair", "agreed", "needs_third", "adjudicated")
    }
    return {
        "revision": docs[0]["revision"],
        "batch": data["batch"],
        "organization": key,
        "binding": data["binding"],
        "lot": data["lot"],
        "operator_mapping": True,
        "blocks": visible,
        "states": counts,
    }


def process(db, actor, oid, command):
    action = command.get("action", "list")
    cmd = {
        "submit": Submit,
        "list": Catalog,
        "open": Inspect,
        "search": Find,
        "vote": Decide,
    }[action].model_validate(command)
    if isinstance(cmd, (Submit, Decide)):
        proposed = None
        if isinstance(cmd, Submit):
            fence, proposed = inspect(db, actor, oid, cmd)
            db.expire_all()
        opp = locked_opp(db, actor, oid)
        require_open_space(db, opp.space_id)
        ctx = Context(db, actor, oid)
        if proposed:
            must(ctx.fence == fence and ctx.accessible(proposed), 409)
            batch = proposed["batch"]
            expected = 0
            receipt = Receipt(
                action="submit",
                batch=batch,
                stamp=cmd.command.stamp,
                idempotency_key=cmd.idempotency_key,
            )
        else:
            batch = cmd.batch
            expected = cmd.expected
            must(ctx.documents(batch))
            receipt = cmd

        def change(_id, old):
            if proposed:
                return proposed
            return cast(ctx, cmd, old)

        records.write(
            db,
            actor,
            space_id=ctx.sid,
            opportunity_id=oid,
            kind=KIND,
            object_key=batch,
            command=receipt,
            expected=expected,
            create_data=change,
        )
        db.expire_all()
        cmd = Inspect(action="open", batch=batch)
    ctx = Context(db, actor, oid)
    result = output(ctx, cmd)
    current = ctx.recheck()
    must(output(current, cmd) == result, 409)
    return {**result, "external_delivery": False, "approval_allowed": False}


@router.post("/scan-team")
def entry(oid: UUID, command: dict, db: DB, actor: Actor):
    try:
        return process(db, actor, oid, command)
    except HTTPException as exc:
        raise HTTPException(
            exc.status_code, {"code": "team_scan_unavailable"}
        ) from None
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OverflowError,
        AttributeError,
        OSError,
        RecursionError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(422, {"code": "team_scan_invalid"}) from None
