"""Preview proposed proof, price and clause follow-up from explicit local exports."""

import json
import sys
from datetime import UTC, datetime
from uuid import UUID

from amendment_impact import ImpactPlan, evaluate, sha, stamp
from clauses import digest
from forecast_io import Parser, load
from notices_source import Invalid
from quotes import example as quote_example


def uid(n):
    return str(UUID(int=n))


def fixture():
    texts = ["A-1 | commercial schedule", "TECH-09 | performance certificate"]
    basis = digest(["offline"])
    part = {
        "part": 1,
        "start": 1,
        "end": 2,
        "count": 2,
        "readable": True,
        "status": "done",
        "version": "volume-1/test",
        "digest": digest(texts),
    }
    rows = [
        {
            "part": 1,
            "line": i,
            "page": i,
            "text": t,
            "ref": digest([basis, uid(1), part["digest"], part["version"], i]),
            "owner": uid(i + 1),
            "status": "approved",
            "needs_proof": i == 2,
        }
        for i, t in enumerate(texts, 1)
    ]
    rows[1].update(
        response={"actor": uid(3), "proofs": [uid(4)]},
        review={"actor": uid(5), "approve": True},
        check={
            "usable": True,
            "manual": False,
            "errors": {},
            "gaps": [],
            "match": [[uid(4)]],
        },
    )
    scope = {"bidder": "sample", "issuer": "lab", "product": "sample"}
    original = "2026-12-01T00:00:00Z"
    vol = {
        "id": uid(1),
        "lot": "A",
        "basis": basis,
        "total": 2,
        "parts": [part],
        "rows": rows,
        "missing": [],
        "manifest_missing": [],
        "block": None,
        "invalid_prior": [],
        **scope,
        "delegated": False,
        "deadline": original,
        "opening": "2026-12-12T00:00:00Z",
        "performance": "2027-01-15T00:00:00Z",
    }
    proof = {
        **scope,
        "id": uid(4),
        "chain": uid(4),
        "lots": ["A"],
        "delegate": False,
        "digest": "c" * 64,
        "start": "2026-11-30",
        "end": "2027-01-31",
    }
    view = {
        "basis": basis,
        "revision": 1,
        "roles": ["sa"],
        "lot_access": {"restricted": False},
        "as_of": "2026-10-01T00:00:00Z",
        "volumes": [vol],
        "proofs": [proof],
    }
    ledger = {
        "basis": basis,
        "revision": 1,
        "entries": [
            {
                "id": uid(6),
                "volume": uid(1),
                "lot": "A",
                "ref": rows[1]["ref"],
                "proof": uid(4),
                "digest": proof["digest"],
                "reviewer": uid(5),
                "decision": "confirm",
                "expires": "2027-01-31T12:00:00Z",
            }
        ],
    }
    books = {"items": [{"volume": uid(1), "lot": "A", "sheet": quote_example("ok")}]}
    identity = {
        "buyer": "buyer-A",
        "buyer_identifier": "org-A",
        "project_number": "demo",
    }
    src = {"id": uid(7), "signal_id": uid(8), "revision_id": uid(9)}
    text = "采购人答复：标包：A，调整 A-1 与 TECH-09，递交截止：2027-02-01T00:00:00Z，开标时间：2027-02-05T00:00:00Z，履约时间：2027-03-10T00:00:00Z。"
    answers = {
        "items": [
            {
                **src,
                "status": "matched",
                "identity": {**identity, "package_number": "A"},
                "spans": [{"id": uid(10), "text": text}],
            }
        ]
    }
    pin = {
        **src,
        "volume": uid(1),
        "lot": "A",
        "span_id": uid(10),
        "answer_sha256": sha(text),
        "delay": {
            "previous_deadline": original,
            "deadline": "2027-02-01T00:00:00Z",
            "opening": "2027-02-05T00:00:00Z",
            "performance": "2027-03-10T00:00:00Z",
        },
        "targets": [
            {
                "ref": r["ref"],
                "text_sha256": sha(r["text"]),
                "anchor": r["text"].split()[0],
                "kind": "quotation" if i == 0 else "technical",
                "action": "review",
                "sheet_digest": digest(books["items"][0]["sheet"]) if i == 0 else None,
            }
            for i, r in enumerate(rows)
        ],
    }
    plan = {
        "basis": basis,
        "revision": 1,
        **identity,
        "answers": [pin],
        "owners": [
            {
                "actor": uid(i),
                "role": role,
                "active": True,
                "expires": "2027-04-01T00:00:00Z",
            }
            for i, role in [(2, "finance"), (3, "sa")]
        ],
    }
    return {
        "view": view,
        "ledger": ledger,
        "answers": answers,
        "plan": plan,
        "books": books,
    }


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="mode", required=True)
    example = actions.add_parser("example")
    example.add_argument("part", choices=("view", "ledger", "answers", "books", "plan"))
    cmd = actions.add_parser("review", allow_abbrev=False)
    for k in ("view", "ledger", "answers", "plan"):
        cmd.add_argument("--" + k, required=True)
    cmd.add_argument("--books")
    cmd.add_argument("--simulate-at")
    args = parser.parse_args()
    if args.mode == "example":
        return fixture()[args.part]
    now = stamp(args.simulate_at) if args.simulate_at is not None else datetime.now(UTC)
    result = evaluate(
        load(args.view),
        load(args.ledger),
        load(args.answers),
        ImpactPlan.model_validate(load(args.plan)),
        now,
        load(args.books) if args.books else None,
    )
    return {
        **result,
        "as_of": now.isoformat(),
        "simulation": args.simulate_at is not None,
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main(), indent=2))
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        KeyError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        print(
            json.dumps(
                {
                    "error": str(exc)
                    if isinstance(exc, Invalid)
                    else "invalid_or_out_of_scope",
                    "sent": 0,
                }
            )
        )
        sys.exit(2)
