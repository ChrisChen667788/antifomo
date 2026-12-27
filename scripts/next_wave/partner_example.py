"""Fictional partner scenario. Deliberately includes private annotations in the input."""

from hashlib import sha256

from partner import Case, extension_binding, scope_binding


def uid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


def hour(n):
    return f"2027-01-05T{n:02d}:00:00Z"


def example():
    def member(role):
        return {"role": role, "active": True, "verified": True, "epoch": 1}

    def address(i, lot):
        return {
            "schema_version": "af.ref.2",
            "space_id": uid(1),
            "project_id": uid(3),
            "lot": lot,
            "revision": "f" * 64,
            "ref": str(i) * 64,
            "document": str(i) * 64,
            "expected_text": sha256(b"PRIVATE-SOURCE").hexdigest(),
        }

    reference = {"account": uid(6), "source": uid(7), "revision": 1}
    args = {
        "schema_version": "af.partner.2",
        "space_id": uid(1),
        "organization": uid(2),
        "project": uid(3),
        "lot": "A",
        "invite": uid(4),
        "recipient": uid(5),
        "registration": "GB:020202",
        "template": "joint_bid",
        "issued_at": hour(1),
        "as_of": hour(18),
        "subjects": {uid(i): str(i) * 64 for i in (5, 8, 9)},
        "view": {
            "organization": uid(2),
            "role": "manager",
            "paused": False,
            "stale": False,
            "organizations": [{"id": uid(2), "name": "Example"}],
            "projects": {uid(3): reference},
            "members": {
                uid(5): member("partner"),
                uid(8): member("manager"),
                uid(9): member("reviewer"),
            },
            "agreements": {
                uid(10): {
                    "partner": "reseller",
                    "name": "Example",
                    "product": "AI",
                    "region": "GB",
                    "until": hour(22),
                }
            },
            "invitations": {
                uid(4): {
                    "active": True,
                    "conflict": False,
                    "selected": True,
                    "member": uid(5),
                    "epoch": 1,
                    "project": uid(3),
                    "lot": "A",
                    "process": "P1",
                    "agreement": uid(10),
                    "partner": "reseller",
                    "region": "GB",
                    "product": "AI",
                    "reference": reference,
                    "until": hour(21),
                    "actions": ["read", "claim", "report", "price", "supply"],
                }
            },
            "internal_note": "PRIVATE-NATIVE",
        },
        "registry": [
            {
                "code": uid(2),
                "name": "Example",
                "registration": "GB:010101",
                "verified": True,
            },
            {
                "code": "reseller",
                "name": "Example",
                "registration": "GB:020202",
                "verified": True,
            },
        ],
        "current_sources": [
            {
                "space_id": uid(1),
                "project_id": uid(3),
                "ledger": {
                    "snapshot": "f" * 64,
                    "index_verified": True,
                    "can_rebuild": True,
                    "entries": [
                        {
                            "lot": "A",
                            "document": "1" * 64,
                            "ref": "1" * 64,
                            "text": "PRIVATE-SOURCE",
                            "text_digest": sha256(b"PRIVATE-SOURCE").hexdigest(),
                            "event": None,
                        }
                    ],
                },
            }
        ],
        "inventory": [address(1, "A"), address(2, "A"), address(3, "B")],
        "allowed": [address(1, "A")],
        "acceptance": None,
        "events": [],
        "extension": {
            "action": "price",
            "starts": hour(5),
            "until": hour(20),
            "reviews": [],
        },
    }
    key = scope_binding(Case.model_validate(args))
    args["acceptance"] = {
        "at": hour(2),
        "epoch": 1,
        "member": uid(5),
        "registration": args["registration"],
        "binding": key,
    }
    temporary = extension_binding(Case.model_validate(args), key)
    args["extension"]["reviews"] = [
        {"reviewer": uid(i), "epoch": 1, "at": hour(i - 5), "binding": temporary}
        for i in (8, 9)
    ]
    for n, (kind, actor, version) in enumerate(
        [
            ("attach", 8, 1),
            ("ack", 5, 1),
            ("attach", 8, 2),
            ("dispute", 5, 2),
            ("review", 9, 2),
            ("resolve", 8, 2),
        ],
        start=6,
    ):
        args["events"].append(
            {
                "id": uid(n + 15),
                "kind": kind,
                "actor": uid(actor),
                "epoch": 1,
                "at": hour(n),
                "binding": key,
                "link": uid(14),
                "file_digest": str(version) * 64,
                "version": version,
                "internal_note": "PRIVATE-EVENT",
                "evidence": "d" * 64 if kind in ("review", "resolve") else None,
                "outcome": "uphold" if kind == "resolve" else None,
            }
        )
    return args
