from hashlib import sha256
from uuid import uuid4

import pytest
from references import plan, resolve


def sample():
    key = {"space_id": str(uuid4()), "project_id": str(uuid4())}
    legacy = {**key, "lot": "L", "document": "d" * 64}
    row = {
        "lot": "L",
        "document": "d" * 64,
        "ref": "c" * 64,
        "text": "do not disclose",
        "text_digest": sha256(b"do not disclose").hexdigest(),
        "event": None,
    }
    ledger = {
        "index_verified": True,
        "can_rebuild": True,
        "snapshot": "e" * 64,
        "entries": [row],
    }
    return {"projects": [{**key, "ledger": ledger}], "legacy": [legacy]}


def test_bare_id_never_resolves_across_scopes():
    one, two = sample(), sample()
    two["projects"][0]["ledger"]["entries"][0]["ref"] = "a" * 64
    data = {k: one[k] + two[k] for k in one}
    report = plan(data)
    assert "do not disclose" not in str(report) and not report["applied"]
    assert [r["address"]["ref"] for r in report["rows"]] == ["c" * 64, "a" * 64]
    for r in report["rows"]:
        assert not resolve(data["projects"], r["address"], 0, 1)["access_granted"]
    data["legacy"][0]["lot"] = "other"
    assert plan(data)["rows"][0]["state"] == "unavailable"


@pytest.mark.parametrize(
    "field",
    [
        "revision",
        "ref",
        "lot",
        "expected_text",
        "project_id",
        "space_id",
        "document",
        "schema_version",
    ],
)
def test_every_scope_field_is_mandatory(field):
    data = sample()
    address = plan(data)["rows"][0]["address"]
    del address[field]
    with pytest.raises(ValueError):
        resolve(data["projects"], address, 0, 4)


def test_prior_address_stale_and_revoked_or_duplicate_candidates_excluded():
    data = sample()
    info = data["projects"][0]["ledger"]
    address = plan(data)["rows"][0]["address"]
    for a, b in ((-1, 4), (True, 2), (3, 3), (2, 9000)):
        with pytest.raises(ValueError):
            resolve(data["projects"], address, a, b)
    info["snapshot"] = "b" * 64
    with pytest.raises(ValueError):
        resolve(data["projects"], address, 0, 4)
    entry = info["entries"][0]
    info["entries"].append(entry)
    assert plan(data)["rows"][0]["state"] == "ambiguous"
    info["entries"].pop()
    entry["event"] = {"action": "withdraw"}
    assert plan(data)["rows"][0]["state"] == "held"
    entry["event"] = None
    entry["text"] = "changed"
    assert plan(data)["rows"][0]["state"] == "source_changed"
    info["index_verified"] = False
    assert plan(data)["blocked"] == 1
