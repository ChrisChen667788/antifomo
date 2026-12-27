"""Synthetic training fixtures. No external requests or real participants."""

from uuid import UUID

from kickoff_cards import version
from kickoff_plan import Plan, bind, exceptions
from release_archive import seal


def uid(n):
    return str(UUID(int=n))


def example(case):
    def section(key):
        return {"section": key, "wording_digest": seal(key)}

    frozen = {
        "schema": "af.delivery.1",
        "requires_manual_review": True,
        "basis": seal("demo"),
        "manifest": seal("manifest"),
        "terms": {
            "scope": [section("install")],
            "exclusions": [section("extra")],
            "acceptance": [section("tests")],
        },
    }
    release = {
        "scope": frozen,
        "snapshot": seal(frozen),
        "files": 7,
        "package_digest": seal("demo zip"),
        "delivery_allowed": False,
    }
    scope = {
        "space": uid(10),
        "project": uid(11),
        "lot": "A",
        "expected": release["snapshot"],
    }
    request = {
        "id": "x1",
        "request_digest": seal("outside"),
        "requester_id": uid(12),
        "minutes": 75,
        "exclusion": "extra",
    }
    card = {
        "id": "c1",
        "section": "tests",
        "environment": seal("build1"),
        "steps": [
            {"id": s, "procedure": seal("do" + s), "expected": seal("expect" + s)}
            for s in ["a", "b"]
        ],
        "current_proofs": {},
    }
    raw = {
        "space_id": scope["space"],
        "opportunity_id": scope["project"],
        "lot": "A",
        "snapshot": release["snapshot"],
        "delivery_owner_id": uid(12),
        "acceptor_id": uid(13),
        "captured_at": "2026-04-15T12:00:00Z",
        "prerequisites": [
            {
                "id": "network",
                "section": "install",
                "by": uid(14),
                "state": "verified",
                "verified_at": "2026-04-09T12:00:00Z",
                "proof": seal("network"),
            }
        ],
        "exceptions": [request],
        "start": "2026-04-10T09:00:00+08:00",
        "deadline": "2026-04-10T11:00:00+08:00",
        "zone": "Asia/Shanghai",
        "tasks": [
            {"id": key, "minutes": minutes, "section": "install", "after": deps}
            for key, minutes, deps in [
                ("a", 45, []),
                ("b", 60, []),
                ("c", 60, ["a", "b"]),
            ]
        ],
        "cards": [card],
        "attempts": [],
    }
    model = Plan.model_validate(raw)
    terms, anchor = bind(release, model, **scope)
    if case == "blocked":
        raw.update(acceptor_id=None, prerequisites=[])
        request["minutes"] = None
    elif case != "exception":
        request["confirmation"] = {
            "basis": exceptions(model, terms, anchor)["items"][0]["basis"],
            "by": uid(13),
            "at": "2026-04-09T10:00:00Z",
            "decision": "decline",
            "receipt": seal("decline"),
        }
        if case == "cycle":
            raw["tasks"][0]["after"] = ["c"]
        else:

            def attempt(number, items):
                runs = raw["attempts"]
                results = []
                for step, outcome in items:
                    proof = seal([step, number])
                    card["current_proofs"][step] = proof
                    results.append({"step": step, "result": outcome, "proof": proof})
                runs.append(
                    {
                        "number": number,
                        "card": "c1",
                        "version": version(anchor, model.cards[0]),
                        "previous": seal(runs[-1]) if runs else None,
                        "tested_by": uid(12),
                        "checked_by": uid(13),
                        "at": f"2026-04-1{number}T12:00:00Z",
                        "results": results,
                    }
                )

            attempt(1, [("a", "pass"), ("b", "fail")])
            if case != "failed":
                attempt(2, [("b", "pass")])
            if case in ("changed", "rechecked"):
                card["current_proofs"]["a"] = seal("replaced")
            if case == "rechecked":
                attempt(3, [("a", "pass")])
    return release, raw, scope
