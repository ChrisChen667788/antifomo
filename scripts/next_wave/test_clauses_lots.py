import pytest
from clauses_lots import audit
from test_clauses import NOW, fixture, uid


def pair():
    view, _ = fixture(["test"], "A", 10)
    view["volumes"].append(fixture(["test"], "B", 11)[0]["volumes"][0])
    proof = {
        "id": uid(30),
        "digest": "c" * 64,
        "lots": ["A", "B"],
        "issuer": "X",
        "product": "Y",
        "bidder": "Z",
        "delegate": True,
    }
    view["proofs"] = [proof]
    ledger = {"basis": view["basis"], "revision": view["revision"], "entries": []}
    for i, vol in enumerate(view["volumes"]):
        vol.update(issuer="X", product="Y", bidder="Z", delegated=True)
        row = vol["rows"][0]
        row.update(
            status="approved",
            needs_proof=True,
            owner=uid(i + 41),
            response={"actor": uid(i + 41), "proofs": [uid(30)]},
            review={"actor": uid(21), "approve": True},
            check={
                "match": [[uid(30)]],
                "usable": True,
                "manual": False,
                "errors": {},
                "gaps": [],
            },
        )
        ledger["entries"].append(
            {
                "id": uid(71 + i),
                "lot": vol["lot"],
                "volume": vol["id"],
                "ref": row["ref"],
                "proof": uid(30),
                "digest": proof["digest"],
                "reviewer": uid(21),
                "expires": "2027-01-01T00:00:00Z",
                "decision": "confirm",
            }
        )
    return view, ledger


def test_two_independent_lots_do_not_inherit_approval():
    view, ledger = pair()
    assert audit(view, ledger, now=NOW)["counts"] == {"matched": 2}
    ledger["entries"].pop()
    result = audit(view, ledger, now=NOW)
    assert result["counts"] == {"matched": 1, "needs_review": 1}
    assert result["items"][1]["issues"] == ["missing_lot_ack"]
    assert [i["owner_index"] for i in result["items"]] == [1, 2]
    assert uid(41) not in str(result)


@pytest.mark.parametrize(
    "change",
    [
        {"id": uid(71)},
        {"volume": uid(10)},
        {"lot": "A"},
        {"digest": "b" * 64},
        {"ref": "a" * 64},
    ],
)
def test_replayed_or_stale_grants(change):
    view, ledger = pair()
    ledger["entries"][1].update(change)
    with pytest.raises(ValueError):
        audit(view, ledger, now=NOW)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"reviewer": uid(5)}, "reviewer_changed"),
        ({"decision": "revoke"}, "ack_revoked"),
        ({"expires": "2026-12-01T08:00:00+08:00"}, "ack_expired"),
    ],
)
def test_narrow_failure(change, reason):
    view, ledger = pair()
    ledger["entries"][1].update(change)
    result = audit(view, ledger, now=NOW)
    assert result["items"][0]["issues"] == [] and result["items"][1]["issues"] == [
        reason
    ]


@pytest.mark.parametrize(
    "what,code",
    [
        ("revoke", "proof_out_of_scope"),
        ("role", "independent_review"),
        ("owner", "assign_owner"),
        ("scope", "scope_review"),
        ("usable", "repair_proof"),
    ],
)
def test_no_local_override_of_server(what, code):
    view, ledger = pair()
    row = view["volumes"][0]["rows"][0]
    if what == "revoke":
        view["proofs"][0]["revoked"] = {"actor": uid(99)}
    if what == "role":
        row["review"]["actor"] = row["owner"]
    if what == "owner":
        row["owner"] = None
    if what == "scope":
        row["status"] = "scope"
    if what == "usable":
        row["check"]["usable"] = False
    assert audit(view, ledger, now=NOW)["items"][0]["issues"] == [code]
