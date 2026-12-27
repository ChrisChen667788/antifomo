"""Read-only responsibility and repeat-contact checks. No server permission is issued."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from handoff_audit import Contacts, Journal, Rejected, Snapshot, replay, warnings


def demo():
    def uid(n):
        return str(UUID(int=n))

    stamp = "2026-04-15T10:00:00Z"
    end = "2026-04-15T12:00:00Z"
    scope = {"space_id": uid(1), "opportunity_id": uid(2), "revision": 5}
    offer = {"from": uid(3), "to": uid(4), "due": end, "revision": 8}
    book = {
        **scope,
        "captured_at": "2026-04-15T09:00:00Z",
        "users": {
            uid(3): {"persona": "service", "pin": uid(5)},
            uid(4): {"persona": "sa", "pin": uid(6)},
        },
        "organization": {},
        "project": {
            "job_updates": {uid(4): {"service": uid(7)}},
            "roles": {
                uid(4): {
                    "service": {
                        "action": "delegate",
                        "from_id": uid(3),
                        "pin": uid(6),
                        "from_pin": uid(5),
                        "project": True,
                        "from_epoch": [None, None, None],
                        "start": stamp,
                        "end": end,
                    }
                }
            },
        },
        "tickets": [
            {
                "ticket": uid(20 + i),
                "owner": uid(3),
                "role": "service",
                "revision": 8,
                "offer": offer,
                "via": "project",
                "delegation_revision": uid(7),
            }
            for i in range(3)
        ],
    }
    journal = {
        **scope,
        "entries": [
            {
                "ticket": uid(20 + i),
                "actor_id": uid(4),
                "expected_revision": 8,
                "idempotency_key": uid(30 + i),
                "at": stamp,
                "decision": "accept" if i != 1 else "return",
                "reason": "missing_evidence" if i == 1 else None,
            }
            for i in range(3)
        ],
    }
    journal["entries"].append(
        {
            "ticket": uid(20),
            "actor_id": uid(4),
            "expected_revision": 9,
            "idempotency_key": uid(40),
            "at": "2026-04-15T11:00:00Z",
            "decision": "hand_back",
            "reason": "handoff_complete",
        }
    )
    subject = {
        "opportunity_id": uid(2),
        "customer_id": uid(50),
        "topic_id": uid(51),
        "audience": "customer",
    }
    touch = {
        **subject,
        "channel": "customer_email",
        "state": "verified",
        "confirmed_at": stamp,
        "verified_at": "2026-04-15T10:30:00Z",
        "verified_by": uid(60),
        "item_revision": 4,
        "current_revision": 4,
    }
    contacts = {
        "space_id": uid(1),
        "rows": [
            {**touch, "role": "sales", "submitted_by": uid(3), "sha256": "a" * 64},
            {**touch, "role": "sa", "submitted_by": uid(4), "sha256": "b" * 64},
            {
                **touch,
                "role": "service",
                "submitted_by": uid(61),
                "sha256": "c" * 64,
                "audience": "internal",
            },
        ],
        "plans": [{**subject, "role": "delivery"}],
    }
    return {"snapshot": book, "journal": journal, "contacts": contacts}


def fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Rejected("duplicate_field")
        result[key] = value
    return result


def read(path, model):
    limit = 12 * 1024 * 1024
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise Rejected("invalid_file")
    with path.open("rb") as src:
        data = src.read(limit + 1)
    if len(data) > limit:
        raise Rejected("invalid_file")
    return model.model_validate(json.loads(data.decode(), object_pairs_hook=fields))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejected("invalid_arguments")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="mode", required=True)
    sample = actions.add_parser("example")
    sample.add_argument("part", choices=("snapshot", "journal", "contacts"))
    for mode in ("handoff", "contacts"):
        cmd = actions.add_parser(mode, allow_abbrev=False)
        cmd.add_argument("--space", type=UUID, required=True)
        cmd.add_argument("--snapshot", type=Path, required=True)
        cmd.add_argument(
            "--simulate-at", help="Optional timestamp for synthetic replay only"
        )
        if mode == "handoff":
            cmd.add_argument("--project", type=UUID, required=True)
            cmd.add_argument("--journal", type=Path, required=True)
        else:
            cmd.add_argument("--project", type=UUID, required=True, action="append")
            cmd.add_argument("--hours", type=int, required=True)
    args = parser.parse_args()
    if args.mode == "example":
        print(json.dumps(demo()[args.part], indent=2))
        return 0
    now = datetime.now(UTC)
    if args.simulate_at:
        now = datetime.fromisoformat(args.simulate_at)
        if now.tzinfo is None:
            raise Rejected("offset_required")
    if args.mode == "handoff":
        report = replay(
            read(args.snapshot, Snapshot),
            read(args.journal, Journal),
            space=args.space,
            project=args.project,
            now=now,
        )
    else:
        report = warnings(
            read(args.snapshot, Contacts),
            space=args.space,
            projects=set(args.project),
            hours=args.hours,
            now=now,
        )
    print(json.dumps({"simulation": bool(args.simulate_at), **report}, indent=2))
    return int(report["needs_review"])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Rejected as exc:
        code = str(exc)
    except (OSError, TypeError, ValueError, RecursionError, OverflowError):
        code = "invalid_input"
    print(json.dumps({"error": code, "authorization": False}))
    sys.exit(2)
