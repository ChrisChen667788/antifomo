"""Offline partner invitation, exposure and audit review. No credentials or grants."""

import json
from hashlib import sha256
from typing import Annotated, Literal

from forecast_io import Parser, ensure, identifier, instant, load, run
from pydantic import AfterValidator, Field
from references import Address, Hex, Record, catalogue, propose

Id = Annotated[str, AfterValidator(identifier)]
Epoch = Annotated[int, Field(ge=1)]
Action = Literal["read", "claim", "supply", "report", "price"]
TEMPLATES = {
    "joint_bid": {"read", "claim", "supply"},
    "subcontract": {"read", "report"},
}
Registration = Annotated[str, Field(pattern="^[A-Z]{2}:[A-Z0-9][A-Z0-9-]{1,70}$")]
SAFE = {"access_granted": False, "external_delivery": False, "applied": False}


def digest(data):
    return sha256(
        json.dumps(
            data, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


class Entity(Record):
    # The host uses its organization UUID. The partner uses its agreement key.
    code: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    registration: Registration
    verified: bool


class Acceptance(Record):
    member: Id
    epoch: Epoch
    registration: Registration
    binding: Hex
    at: str


class Review(Record):
    reviewer: Id
    epoch: Epoch
    binding: Hex
    at: str


class Extension(Record):
    action: Action
    starts: str
    until: str
    reviews: list[Review] = Field(max_length=10)


class Event(Record):
    id: Id
    kind: Literal["attach", "ack", "dispute", "review", "resolve", "withdraw"]
    at: str
    actor: Id
    epoch: Epoch
    binding: Hex
    link: Id
    version: Epoch
    file_digest: Hex
    internal_note: str | None = None
    evidence: Hex | None = None
    outcome: Literal["uphold", "withdraw"] | None = None


class Case(Record):
    schema_version: Literal["af.partner.2"]
    as_of: str
    space_id: Id
    organization: Id
    project: Id
    lot: str = Field(min_length=1, max_length=200)
    invite: Id
    recipient: Id
    registration: Registration
    template: Literal["joint_bid", "subcontract"]
    issued_at: str
    view: dict
    subjects: dict[Id, Hex]
    registry: list[Entity] = Field(min_length=2, max_length=200)
    current_sources: list[dict] = Field(max_length=1)
    inventory: list[Address] = Field(max_length=5000)
    allowed: list[Address] = Field(max_length=5000)
    acceptance: Acceptance | None
    extension: Extension | None
    events: list[Event] = Field(max_length=5000)


def context(c):
    """Read the native manager/reviewer organization projection without forwarding it."""
    view = c.view
    ensure(
        view["role"] in ("manager", "reviewer")
        and view["organization"] == c.organization
        and view["paused"] is False
        and view["stale"] is False
    )
    inv = view["invitations"][c.invite]
    member = view["members"][c.recipient]
    agreement = view["agreements"][identifier(inv["agreement"])]
    project = view["projects"][c.project]
    actions = inv["actions"]
    ensure(
        type(actions) is list
        and "read" in actions
        and len(actions) == len(set(actions))
        and set(actions) <= {"read", "supply", "report", "claim", "price"}
    )
    ensure(
        inv["member"] == c.recipient
        and inv["project"] == c.project
        and c.lot == c.lot.strip() == inv["lot"]
        and c.lot.isprintable()
        and type(inv["selected"]) is bool
        and inv["reference"] == project
        and project["source"]
        and project["account"]
        and all(
            agreement[k] == inv[k] and inv[k] for k in ("partner", "region", "product")
        )
        and member["role"] == "partner"
        and type(inv["epoch"]) is int
        and type(member["epoch"]) is int
        and member["epoch"] == inv["epoch"] > 0
    )
    ensure(
        inv["active"] is True
        and inv["conflict"] is False
        and member["active"] is True
        and member["verified"] is True
        and not inv.get("revoked")
        and not agreement.get("revoked")
    )
    now = instant(c.as_of)
    cutoff = min(instant(inv["until"]), instant(agreement["until"]))
    if inv.get("cutoff"):
        cutoff = min(cutoff, instant(inv["cutoff"]))
    ensure(instant(c.issued_at) <= now < cutoff)
    return inv, agreement, member, cutoff


def entities(c, inv, agreement):
    registry = {r.code: r for r in c.registry}
    names = [o["name"] for o in c.view["organizations"] if o["id"] == c.organization]
    if (
        len(registry) != len(c.registry)
        or len({r.registration for r in c.registry}) != len(registry)
        or c.organization == inv["partner"]
        or len(names) != 1
    ):
        return None
    host = registry.get(c.organization)
    partner = registry.get(inv["partner"])
    if not (
        host
        and partner
        and host.verified
        and partner.verified
        and host.name == names[0]
        and partner.name == agreement["name"]
        and partner.registration == c.registration
        and host.name.strip()
        and partner.name.strip()
    ):
        return None
    return host.registration, partner.registration


def inventory(c):
    def index(rows):
        result = {}
        for item in rows:
            key = (item.project_id, item.ref)
            ensure(
                item.space_id == c.space_id
                and item.project_id in c.view["projects"]
                and key not in result
            )
            result[key] = item
        return result

    old = index(c.inventory)
    allow = index(c.allowed)
    ensure(
        all(
            v.project_id == c.project and v.lot == c.lot and old.get(k) == v
            for k, v in allow.items()
        )
    )
    return old, allow


def scope_binding(c):
    inv, agreement, member, cutoff = context(c)
    registry = entities(c, inv, agreement)
    if registry is None:
        return None
    _, allow = inventory(c)
    # A withdrawn or changed source closes the entire old share, even when
    # the invitation itself remains current. Manual reissue is required.
    source = catalogue(c.current_sources)
    if allow:
        ledger, _ = source[c.space_id, c.project]
        ensure(
            ledger.get("can_rebuild") is True
            and len({row["ref"] for row in ledger["entries"]}) == len(ledger["entries"])
        )
        ensure(all(propose(source, item)[1] == item for item in allow.values()))
    else:
        ensure(not source)
    return digest(
        [
            c.schema_version,
            c.space_id,
            c.organization,
            registry,
            c.project,
            c.lot,
            c.invite,
            c.recipient,
            member["epoch"],
            c.subjects[c.recipient],
            c.issued_at,
            c.template,
            inv["process"],
            inv["selected"],
            inv["partner"],
            inv["agreement"],
            inv["region"],
            inv["product"],
            inv["reference"],
            sorted(inv["actions"]),
            cutoff.isoformat(),
            [allow[k].model_dump() for k in sorted(allow)],
        ]
    )


def extension_binding(c, key):
    e = c.extension
    return digest(["temporary", key, e.action, e.starts, e.until])


def accepted(c, key):
    a = c.acceptance
    return bool(
        key
        and a
        and a.binding == key
        and a.member == c.recipient
        and a.epoch == c.view["members"][c.recipient]["epoch"]
        and a.registration == c.registration
        and instant(c.issued_at) <= instant(a.at) <= instant(c.as_of)
    )


def staff(c, actor, epoch):
    member = c.view["members"].get(actor)
    return bool(
        member
        and actor != c.recipient
        and actor in c.subjects
        and c.subjects[actor] != c.subjects[c.recipient]
        and member["role"] in ("manager", "reviewer")
        and member["active"] is True
        and member["verified"] is True
        and type(member["epoch"]) is int
        and member["epoch"] == epoch
    )


def actions(c, key, inv, cutoff):
    native = set(inv["actions"])
    if inv["selected"] is not True:
        native &= {"read", "claim"}
    base = native & TEMPLATES[c.template]
    e = c.extension
    if not e:
        return base, "absent"
    if e.action not in native - base:
        return base, "outside_scope"
    now = instant(c.as_of)
    start, end = instant(e.starts), instant(e.until)
    if not instant(c.acceptance.at) <= start <= now < end <= cutoff:
        return base, "inactive"
    target = extension_binding(c, key)
    reviewers = {
        c.subjects[r.reviewer]
        for r in e.reviews
        if r.binding == target
        and staff(c, r.reviewer, r.epoch)
        and instant(c.acceptance.at) <= instant(r.at) <= start
    }
    if len(reviewers) < 2:
        return base, "pending_second_review"
    return base | {e.action}, "reviewed"


def invalid():
    return {
        **SAFE,
        "decision": "unavailable",
        "invalidate": ["sessions", "files", "temporary", "links"],
    }


def inspect(c):
    try:
        key = scope_binding(c)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return None, "unavailable"
    if not key:
        return None, "registry_review"
    return key, "ready" if accepted(c, key) else "unconfirmed"


def exposure(data):
    c = Case.model_validate(data)
    # This projection is for authorized internal migration reviewers only.
    ensure(
        c.view["organization"] == c.organization
        and c.view["role"] in ("manager", "reviewer")
        and c.view["paused"] is False
        and c.view["stale"] is False
    )
    old, allowed = inventory(c)
    _, decision = inspect(c)
    if decision != "ready":
        allowed = {}
    return {
        **SAFE,
        "decision": decision,
        "space_inheritance": False,
        "inventory_count": len(old),
        "explicit_candidates": len(allowed),
        "exposed": [
            {
                "project": a.project_id,
                "lot": a.lot,
                "document": a.document,
                "ref": a.ref,
            }
            for k, a in sorted(old.items())
            if k not in allowed
        ],
    }


def replay(c, key, mode):
    """Bind each event to one invitation and an immutable attachment version."""
    ensure(
        not c.events
        or (c.allowed and c.view["invitations"][c.invite]["selected"] is True)
    )
    state = {}
    seen = set()
    trail = []
    last = instant(c.acceptance.at)
    for event in c.events:
        timestamp = instant(event.at)
        ensure(
            event.id not in seen
            and event.binding == key
            and last <= timestamp <= instant(c.as_of)
        )
        seen.add(event.id)
        last = timestamp
        party = event.actor == c.recipient and event.epoch == c.acceptance.epoch
        ensure(party or staff(c, event.actor, event.epoch))
        kind = event.kind
        ensure(
            (kind in ("review", "resolve")) == (event.evidence is not None)
            and (kind == "resolve") == bool(event.outcome)
        )
        item = state.get(event.link)
        if kind == "attach":
            ensure(
                not party
                and (not item or not item["frozen"] and not item["withdrawn"])
                and event.version == (item["version"] + 1 if item else 1)
            )
            state[event.link] = {
                "version": event.version,
                "digest": event.file_digest,
                "acknowledged": False,
                "withdrawn": False,
                "frozen": False,
            }
        else:
            ensure(
                item
                and item["version"] == event.version
                and item["digest"] == event.file_digest
            )
            if kind == "withdraw":
                ensure(not party and not item["withdrawn"])
                item.update(withdrawn=True, acknowledged=False)
            elif kind == "ack":
                ensure(
                    party
                    and not item["withdrawn"]
                    and not item["frozen"]
                    and not item["acknowledged"]
                )
                item["acknowledged"] = True
            elif kind == "dispute":
                ensure(not item["withdrawn"] and not item["frozen"])
                item.update(
                    frozen=True,
                    raised_by=c.subjects[event.actor],
                    reviewer=None,
                    acknowledged=False,
                )
            elif kind == "review":
                ensure(
                    not party
                    and item["frozen"]
                    and c.subjects[event.actor] != item["raised_by"]
                    and not item["reviewer"]
                )
                item["reviewer"] = c.subjects[event.actor]
            else:
                ensure(
                    kind == "resolve"
                    and not party
                    and item["frozen"]
                    and item["reviewer"]
                    and c.subjects[event.actor]
                    not in (item["reviewer"], item["raised_by"])
                )
                item.update(
                    frozen=False,
                    withdrawn=item["withdrawn"] or event.outcome == "withdraw",
                )
        # Both exports use an allowlist. Debug fields, internal notes and raw
        # content are never copied even if the manager includes them.
        entry = {
            "kind": kind,
            "link": event.link,
            "at": timestamp.isoformat(),
            "version": event.version,
        }
        if event.outcome:
            entry["outcome"] = event.outcome
        if mode == "host":
            entry.update(event=event.id, actor=event.actor, evidence=event.evidence)
        trail.append(entry)
    files = []
    for link, item in sorted(state.items()):
        if item["withdrawn"]:
            continue
        files.append(
            {
                "link": link,
                "version": item["version"],
                "frozen": item["frozen"],
                "acknowledged": item["acknowledged"],
                "preview": "blocked" if item["frozen"] else "recheck_source",
            }
        )
    return {"files": files, "events": trail}


def audit(data, mode):
    ensure(mode in ("host", "partner"))
    c = Case.model_validate(data)
    key, status = inspect(c)
    if status != "ready":
        return invalid() if mode == "partner" else {**invalid(), "decision": status}
    inv, _, _, cutoff = context(c)
    permitted, extension = actions(c, key, inv, cutoff)
    try:
        result = replay(c, key, mode)
    except (KeyError, ValueError, TypeError, OverflowError):
        return invalid()
    return {
        **SAFE,
        "decision": "recheck_native",
        "audience": mode,
        "template": c.template,
        "candidate_actions": sorted(permitted),
        "temporary": extension,
        **result,
    }


def binding(data):
    c = Case.model_validate(data)
    key, status = inspect(c)
    return {
        **SAFE,
        "decision": status,
        "binding": key,
        "temporary_binding": extension_binding(c, key) if key and c.extension else None,
    }


def main():
    cli = Parser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    sub.add_parser("example")
    for name in ("exposure", "binding", "audit"):
        parser = sub.add_parser(name)
        if name == "audit":
            parser.add_argument("audience", choices=["host", "partner"])
        parser.add_argument("input")
    args = cli.parse_args()
    if args.mode == "example":
        from partner_example import example

        return example()
    data = load(args.input)
    if args.mode == "exposure":
        return exposure(data)
    if args.mode == "binding":
        return binding(data)
    return audit(data, args.audience)


if __name__ == "__main__":
    run(main)
