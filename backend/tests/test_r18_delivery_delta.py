from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app.services.commercial_delivery_delta import compare


def test_218_1_groups_and_receipt():
    old = {
        "items": [{"id": "x", "status": "signed", "revision": 1, "owner_id": "a", "title": "old"}],
        "acceptance": {
            "x": {
                "tests": [{"item_revision": 1, "outcome": "pass"}],
                "active_confirmation": {"id": "restricted"},
            }
        },
    }
    head = {
        "items": [
            {"id": "x", "status": "accepted", "revision": 2, "owner_id": "b", "title": "new"},
            {
                "id": "t",
                "measurement": {"digest": "h"},
                "status": "accepted",
                "revision": 2,
                "site_checks": [{"plan_digest": "h", "item_revision": 1, "outcome": "pass"}],
            },
        ],
        "acceptance": {"x": {"tests": [{"item_revision": 2, "outcome": "pass"}]}},
    }
    result = compare(old, head)
    assert result["rows"][0]["changes"] == ["scope", "assignment", "progress", "confirmation"]
    assert result["totals"] == dict(visible=2, changed=2, scope=0, receipt=1, measure=1, checked=0)
    assert "restricted" not in str(result) and "old" not in str(result)
    assert compare(old, old)["totals"]["checked"] == 1


def test_218_2_version_and_revocation(service_basis):
    call, ids, path, inp, source = service_basis
    root = path.replace("service-cases", "delivery-projects") + "/" + inp["delivery_id"] + "/review-delta"
    rev = inp["delivery_revision"]
    query = root + f"?previous=1&expected={rev}"
    row = call("editor", "GET", query)
    assert row["rows"] == [dict(id=inp["item_id"], changes=["visible"], next="measure")]
    call("editor", "GET", root + f"?previous=1&expected={rev + 1}", code=409)
    call("editor", "GET", root + f"?previous={rev}&expected={rev}", code=422)
    brief = call("editor", "GET", query + "&summary_only=true")
    assert brief == {k: v for k, v in row.items() if k != "rows"}
    assert inp["item_id"] not in str(brief)
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["source_id"],
        {**info["config"], "expected_revision": info["revision"], "access_revoked": True},
    )
    for suffix in ("", "&summary_only=true"):
        withdrawn = call("editor", "GET", query + suffix, code=403)
        assert "totals" not in str(withdrawn)
        assert inp["item_id"] not in str(withdrawn)


def test_218_no_receipt_until_current_pass_even_without_plan():
    from app.services.commercial_delivery_delta import outstanding

    item = {"revision": 2, "status": "accepted"}
    test = {"id": "fresh", "item_revision": 2, "outcome": "pass", "plan_digest": "D"}
    for tests in ([], [dict(test, item_revision=1)], [test, dict(test, outcome="fail")]):
        assert outstanding(item, {"tests": tests}) == "measure"
    record = {"tests": [test]}
    assert outstanding(item, record) == "receipt"
    item.update(measurement={"digest": "D"}, site_checks=[dict(test, id="other")])
    assert outstanding(item, record) == "measure"
    item["site_checks"] = [test]
    assert outstanding(item, record) == "receipt"
