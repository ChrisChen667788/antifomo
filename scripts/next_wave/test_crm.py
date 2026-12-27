import json
import sys
from uuid import uuid4

import pytest
from crm import execute, main

S = {"space_id": str(uuid4()), "environment": "loopback", "system": "fixture"}
ACCOUNT = {
    "name": "采购中心",
    "external_id": "a",
    "identifier_scheme": "enterprise",
    "identifier_value": "enterprise-a",
    "branch": False,
    "external_revision": 1,
}
CHANGE = {
    "external_id": "deal",
    "account_ref": "a",
    "lot_id": "A",
    "external_revision": 2,
    "action": "upsert",
}
PAGE = {"scope": S, "cursor": "start", "after": "p2", "changes": [CHANGE]}
DEAL = {
    "external_id": "deal",
    "account_ref": "a",
    "lot_id": "A",
    "amount": "20",
    "currency": "CNY",
    "stage": "proposal",
}
REQUEST = {
    "space_id": S["space_id"],
    "external_id": "test-ticket",
    "request_id": "request-1",
    "field": "case_status",
    "value": "waiting",
    "expected_revision": "1",
}


def call(mode, **kw):
    result = execute(mode, {"scope": S, **kw})
    assert not result["connected"] and not result["written"]
    return result


def test_merge_chain_keeps_related_organizations_independent_and_traceable():
    head = {**ACCOUNT, "contracts": [{"id": "c", "paid": "100.99", "currency": "CNY"}]}
    previous = {
        **ACCOUNT,
        "external_id": "b",
        "merged_into": "a",
        "name": "采购总办",
        "aliases": ["经营部"],
    }
    earliest = {
        **ACCOUNT,
        "external_id": "c",
        "merged_into": "b",
        "contracts": [{"id": "d", "paid": "1", "currency": "EUR"}],
    }
    subsidiary = {
        **ACCOUNT,
        "external_id": "branch",
        "parent": "a",
        "branch": True,
        "contracts": [{"id": "e", "paid": "2", "currency": "CNY"}],
    }
    possible = {**ACCOUNT, "external_id": "other"}
    result = call("map", accounts=[head, previous, earliest, subsidiary, possible])
    assert result["possible_duplicates"] == [["a", "other"]]
    items = result["masters"]
    assert set(items) == {"a", "branch", "other"}
    assert items["a"][1]["aliases"] == ["采购总办", "经营部"]
    assert items["a"][2]["path"] == ["c", "b", "a"]
    assert items["a"][2]["paid"] == {"EUR": "1.00"}
    assert items["branch"][0]["contracts"] == ["e"]
    assert items["branch"][0]["paid"] == {"CNY": "2.00"}
    assert items["a"][0]["paid"] == {"CNY": "100.99"}


@pytest.mark.parametrize(
    "extra", [{"merged_into": "a"}, {"parent": "missing"}, {"external_id": "a"}]
)
def test_unverified_customer_graph(extra):
    with pytest.raises(ValueError):
        call(
            "map",
            accounts=[
                ACCOUNT,
                {
                    **ACCOUNT,
                    "identifier_value": "b",
                    "external_id": "b",
                    "parent": "b",
                    "branch": True,
                    **extra,
                },
            ],
        )


@pytest.mark.parametrize(
    "attr", ["identifier_scheme", "identifier_value", "branch", "parent"]
)
def test_never_merge_across_legal_boundaries(attr):
    patch = {
        "identifier_scheme": "other",
        "identifier_value": "other",
        "branch": True,
        "parent": "a",
    }
    with pytest.raises(ValueError):
        call(
            "map",
            accounts=[
                ACCOUNT,
                {**ACCOUNT, "external_id": "b", "merged_into": "a", attr: patch[attr]},
            ],
        )


def test_read_scope_masks_data_and_classifies_per_field():
    sample = {
        "object_type": "account",
        "updated_at": "2026-11-30T01:30:00Z",
        "external_revision": 1,
        "external_id": "private",
        "name": "sensitive",
        "contact": ["private", "other"],
        "quantity": True,
    }
    request = {
        "object_type": "account",
        "permissions": ["account_lookup"],
        "expected": {
            "name": "text",
            "contact": "text",
            "quantity": "number",
            "phone": "text",
        },
        "samples": [sample],
    }
    result = call("inspect", **request)
    assert "private" not in str(result) and "sensitive" not in str(result)
    assert [i["risk"] for i in result["samples"][0]["issues"]] == [
        "multi_overwrite",
        "type_change",
        "missing",
    ]
    for change in [
        {"permissions": ["account_lookup", "write"]},
        {"permissions": ["opportunity_lookup"]},
        {"scope": {**S, "environment": "production"}},
        {"probe": True},
        {"url": "hidden"},
    ]:
        with pytest.raises(ValueError):
            call("inspect", **{**request, **change})


def test_pull_cursor_survives_restart_and_replay(tmp_path, monkeypatch):
    path = tmp_path / "in.json"
    path.write_text(
        json.dumps({"scope": S, "page": PAGE, "issued": {"deal": ["release-7"]}})
    )
    monkeypatch.setattr(sys, "argv", ["crm", "pull", str(path)])
    initial = main()
    assert initial["events"][0]["action"] == "create"
    state = json.loads(json.dumps(initial["state"]))
    replay = call("pull", page=PAGE, state=state)
    assert replay["events"] == [] and replay["state"] == state
    repeated = {
        **PAGE,
        "cursor": "p2",
        "after": "p3",
        "changes": [CHANGE, {**CHANGE, "external_revision": 3}],
    }
    updated = call("pull", page=repeated, state=state)
    assert updated["events"] == [
        {"project": initial["events"][0]["project"], "action": "update"}
    ]
    deleted = {
        **PAGE,
        "cursor": "p3",
        "after": "p4",
        "changes": [{**CHANGE, "external_revision": 4, "action": "delete"}],
    }
    held = call("pull", page=deleted, state=updated["state"])
    assert held["quarantine"] == [{"external_id": "deal", "issued": ["release-7"]}]
    assert held["preserved"] == {"deal": ["release-7"]}
    assert call("pull", page=PAGE, state=held["state"])["events"] == []
    with pytest.raises(ValueError):
        call(
            "pull",
            page={
                **PAGE,
                "cursor": "p4",
                "after": "p5",
                "changes": [{**CHANGE, "external_revision": 5}],
            },
            state=held["state"],
        )


@pytest.mark.parametrize(
    "patch",
    [
        {"external_revision": 1},
        {"action": "delete"},
        {"account_ref": "foreign", "external_revision": 3},
        {"lot_id": "B", "external_revision": 3},
    ],
)
def test_pull_rejects_regression_or_reuse(patch):
    state = call("pull", page=PAGE)["state"]
    page = {**PAGE, "cursor": "p2", "after": "p3", "changes": [{**CHANGE, **patch}]}
    with pytest.raises(ValueError):
        call("pull", page=page, state=state)


@pytest.mark.parametrize(
    "patch",
    [
        {"after": "edited"},
        {"cursor": "unknown"},
        {"changes": []},
        {"scope": {**S, "system": "other"}},
        {"scope": {**S, "space_id": str(uuid4())}},
    ],
)
def test_cursor_fork(patch):
    state = call("pull", page=PAGE)["state"]
    with pytest.raises(ValueError):
        call("pull", page={**PAGE, **patch}, state=state)


def proposal():
    return {
        "baseline": DEAL,
        "remote": {**DEAL, "amount": "20.10"},
        "local": {**DEAL, "stage": "won"},
        "local_revision": 2,
        "external_revision": 4,
        "owners": {"a": {"local": "local-owner", "remote": "sales-ops"}},
    }


def test_bidirectional_preview_requires_fresh_specific_confirmation():
    data = proposal()
    report = call("propose", **data)
    assert report["state"] == "preview"
    assert [d["direction"] for d in report["diffs"]] == ["outbound", "inbound"]
    assert (
        call("propose", **data, confirm=report["confirmation"])["state"] == "reviewed"
    )
    for patch in [
        {"external_revision": 5},
        {"local_revision": 3},
        {"owners": {}},
        {"remote": {**DEAL, "lot_id": "B"}},
    ]:
        with pytest.raises(ValueError):
            call("propose", **{**data, **patch}, confirm=report["confirmation"])


def test_related_price_currency_change_is_a_bilateral_conflict():
    data = {**proposal(), "local": {**DEAL, "currency": "USD"}}
    report = call("propose", **data)
    assert report["state"] == "resolve"
    assert report["diffs"][0]["owners"] == {
        "local": "local-owner",
        "remote": "sales-ops",
    }
    assert report["confirmation"] is None
    with pytest.raises(ValueError):
        call("propose", **data, confirm="a" * 64)


def test_reconciliation_by_request_not_by_success_text():
    assert call("retry", request=REQUEST)["action"] == "query_original"
    reply = {**REQUEST, "status": "applied", "receipt_id": "ok"}
    for extra, action in [
        ({}, "settled"),
        ({"receipt_id": " "}, "mismatch"),
        ({"status": "rejected"}, "reapprove_new_revision"),
        ({"status": "pending"}, "unknown"),
    ]:
        result = call(
            "retry", request=REQUEST, lookup={**reply, **extra}, lookup_scope=S
        )
        assert result["action"] == action and not result["automatic_retry"]
    assert (
        call(
            "retry",
            request=REQUEST,
            receipt_id="different",
            lookup=reply,
            lookup_scope=S,
        )["action"]
        == "mismatch"
    )
    for key in REQUEST:
        assert (
            call(
                "retry",
                request=REQUEST,
                lookup={**reply, key: "different"},
                lookup_scope=S,
            )["action"]
            == "mismatch"
        )
    with pytest.raises(ValueError):
        call(
            "retry",
            request=REQUEST,
            lookup=reply,
            lookup_scope={**S, "system": "other"},
        )


def test_balance_separates_stages_and_currency_and_exposes_equal_totals():
    moved = {**DEAL, "external_id": "two", "amount": "0.10"}
    remote = {**moved, "stage": "won", "currency": "USD"}
    report = call(
        "balance",
        local=[DEAL, moved],
        remote=[{**DEAL, "external_id": "three"}, remote],
    )
    assert report["only_local"] == ["deal"] and report["only_remote"] == ["three"]
    assert report["mismatch"] == [
        {"external_id": "two", "fields": ["stage", "currency"]}
    ]
    cny, usd = report["stages"]
    assert cny["local"] == {"count": 2, "amount": "20.10"}
    assert usd["delta_local_minus_remote"] == "-0.10"
    assert cny["delta_local_minus_remote"] == "0.10"
    with pytest.raises(ValueError):
        call("balance", local=[DEAL, DEAL], remote=[])


def test_partial_checkpoint_cannot_lose_issued_docs():
    state = call("pull", page=PAGE, issued={"deal": ["contract"]})["state"]
    state["issued"] = {}
    with pytest.raises(ValueError):
        call("pull", page=PAGE, state=state)
