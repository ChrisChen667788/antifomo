"""Target 111–120 contract and recovery checks. Synthetic project and closed mirror."""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from uuid import uuid4

import enterprise_crm as crm
import pytest


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.delenv(crm.MIRROR, raising=False)
    monkeypatch.delenv(crm.MIRROR_REGION, raising=False)
    return {
        "space": str(uuid4()),
        "project": str(uuid4()),
        "actor": "ops",
        "admins": ["ops"],
        "editors": ["ops", "seller", "other"],
        "rev": 0,
        "now": "2026-12-29T02:00:00Z",
    }


def sample(ctx, state, action, pick=0):
    return [v["cmd"] for v in crm.examples(ctx, state) if v["cmd"]["action"] == action][
        pick
    ]


def progress(ctx, *actions):
    state = {}
    for action in actions:
        result = crm.run(ctx, state, sample(ctx, state, action))
        assert result["external_write"] is False
        ctx["rev"] += 1
        state = json.loads(json.dumps(state))
    return state


def reject(ctx, state, cmd):
    before = deepcopy(state)
    with pytest.raises(ValueError, match="^crm_review_invalid$"):
        crm.run(ctx, state, cmd)
    assert state == before


def test_510_mergers_trace_names_contracts_and_revisions(ctx):
    state = progress(ctx, "inspect", "map")
    renamed = dict(
        state["accounts"]["org-A"], external_revision=2, name="北港新称", aliases=[]
    )
    merged = dict(state["accounts"]["org-B"], external_revision=2, merged_into="org-A")
    cmd = {"action": "map", "accounts": [renamed, merged]}
    result = crm.run(ctx, state, cmd)
    assert result["masters"]["org-A"][0]["aliases"] == [
        "北港新称",
        "北港机械",
        "演练 · 北港制造",
    ]
    assert result["masters"]["org-A"][1]["path"] == ["org-B", "org-A"]
    assert result["masters"]["org-A"][1]["paid"] == {"CNY": "780.00"}
    assert result["masters"]["org-C"][0]["contracts"] == ["C30"]
    assert crm.run(ctx, state, cmd) == result
    for patch in (
        {"external_revision": 1},
        {"contracts": [], "external_revision": 3},
        {"name": "changed"},
    ):
        reject(ctx, state, {"action": "map", "accounts": [renamed | patch]})


def test_511_shapes_mask_sample_values_and_malformed_inputs(ctx):
    state = {}
    cmd = sample(ctx, state, "inspect")
    cmd["profile"]["samples"][0]["owner"] = ["confidential"]
    result = crm.run(ctx, state, cmd)
    assert "confidential" not in str((state, result))
    assert {x["risk"] for x in result["samples"][0]["issues"]} == {
        "missing",
        "type_change",
        "multi_overwrite",
    }
    del cmd["profile"]["samples"][0]["updated_at"]
    reject(ctx, state, cmd)


@pytest.mark.parametrize(
    "field,value",
    [
        ("permissions", ["account_write"]),
        ("permissions", ["account_lookup"]),
        ("endpoint", "https://example.invalid"),
        ("token", "do-not-echo"),
    ],
)
def test_512_no_credentials_or_extra_permissions(ctx, field, value):
    cmd = sample(ctx, {}, "inspect")
    cmd["profile"][field] = value
    reject(ctx, {}, cmd)


def test_512_cannot_redirect_or_access_another_project(ctx):
    state = progress(ctx, "inspect")
    inspect = sample(ctx, state, "inspect")
    reject(ctx, state, dict(inspect, system="another"))
    reject(ctx, state, dict(inspect, environment="loopback"))
    for patch in (
        {"project": str(uuid4())},
        {"space": str(uuid4())},
        {"actor": "disabled"},
    ):
        reject(ctx | patch, state, inspect)


def test_513_restore_replay_verify_entire_page_and_cursor(ctx):
    state = progress(ctx, "inspect", "map")
    cmd = sample(ctx, state, "pull")
    result = crm.run(ctx, state, cmd)
    assert result["status"] == "advanced"
    checkpoint = json.dumps(state, sort_keys=True)
    # Resume against only persisted data after a lost success response.
    resumed = json.loads(checkpoint)
    replay = crm.run(ctx, resumed, cmd)
    assert replay["status"] == "replay" and replay["events"] == []
    assert json.dumps(resumed, sort_keys=True) == checkpoint
    for patch in (
        {"cursor": "wrong"},
        {"issued": {"D1": ["extra"]}},
        {"issued": {}},
        {"changes": []},
        {"state": {}},
    ):
        reject(ctx, resumed, cmd | patch)
    next_page = sample(ctx, resumed, "pull")
    for patch in ({"lot_id": "B"}, {"account_ref": "org-B"}, {"account_ref": "absent"}):
        reject(ctx, resumed, dict(next_page, changes=[next_page["changes"][0] | patch]))
    assert crm.run(ctx, resumed, next_page)["events"] == [
        {"project": result["events"][0]["project"], "action": "update"}
    ]


def test_514_quarantine_does_not_erase_original_links_or_restore_deleted_record(ctx):
    state = progress(ctx, "inspect", "map", "pull", "owners", "propose")
    old = sample(ctx, state, "pull")
    delete = sample(ctx, state, "pull", 1)
    result = crm.run(ctx, state, delete)
    assert result["quarantine"] == [{"external_id": "D1", "issued": ["proof-D1"]}]
    assert state["proposals"]["D1"]["state"] == "quarantined"
    reject(
        ctx,
        state,
        dict(
            old,
            cursor=result["cursor"],
            after="p4",
            changes=[dict(old["changes"][0], external_revision=3)],
        ),
    )
    assert state["sync"]["issued"]["D1"] == ["proof-D1"]


def test_515_confirmation_requires_specific_live_version_and_another_owner(ctx):
    state = progress(ctx, "inspect", "map", "pull", "owners", "propose")
    draft = state["proposals"]["D1"]
    assert draft["state"] == "preview"
    assert [d["direction"] for d in draft["diffs"]] == ["inbound", "outbound"]
    second = ctx | {"actor": "seller"}
    confirm = sample(second, state, "confirm")
    reject(ctx, state, confirm)
    reject(ctx | {"actor": "other"}, state, confirm)
    reject(second, state, dict(confirm, confirmation="0" * 64))
    reject(second | {"editors": ["seller"]}, state, confirm)
    for action in ("map", "pull", "owners"):
        changed = deepcopy(state)
        cmd = sample(ctx, state, action)
        if action == "map":
            cmd["accounts"] = [
                dict(cmd["accounts"][0], name="新公司名", external_revision=2)
            ]
        if action == "owners":
            cmd["remote"] = "other"
        crm.run(ctx, changed, cmd)
        reject(second, changed, confirm)
    accepted = crm.run(second, state, confirm)
    assert (
        accepted["state"] == "reviewed"
        and accepted["reviewer"] == "seller"
        and not accepted["external_write"]
    )
    reject(second, state, confirm)


def test_516_conflict_surfaces_both_responsible_editors(ctx):
    state = progress(ctx, "inspect", "map", "pull")
    assign = sample(ctx, state, "owners")
    reject(ctx | {"actor": "seller"}, state, assign)
    for invalid in ("ops", "missing"):
        reject(ctx, state, dict(assign, remote=invalid))
    crm.run(ctx, state, assign)
    cmd = sample(ctx, state, "propose")
    cmd["remote"]["currency"] = "USD"
    outcome = crm.run(ctx, state, cmd)
    assert outcome["state"] == "resolve" and not outcome["confirmation"]
    conflict = outcome["diffs"][1]
    assert conflict["owners"] == {"local": "ops", "remote": "seller"}
    assert conflict["direction"] == "conflict"
    reject(
        ctx | {"actor": "seller"},
        state,
        {"action": "confirm", "confirmation": None, "external_id": "D1"},
    )


def test_517_read_only_mirror_rechecks_lost_receipt_and_scopes_keys(
    ctx, tmp_path, monkeypatch
):
    path = tmp_path / "mirror.sqlite"
    manual = progress(ctx, "inspect", "map")
    request = sample(ctx, manual, "lost")
    payload = request["request"]
    profile = sample(ctx, manual, "inspect")["profile"]
    page = sample(ctx, manual, "pull")
    del page["action"]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(crm.DDL)
        for kind, ref, blob in (
            ("profile", "current", profile),
            ("page", "start", page),
            (
                "receipt",
                payload["request_id"],
                {**payload, "receipt_id": "ref-01", "status": "applied"},
            ),
        ):
            db.execute(
                "INSERT INTO crm_exports VALUES (?,?,?,?,?,?)",
                (ctx["space"], ctx["project"], "fixture", kind, ref, json.dumps(blob)),
            )
    before = path.read_bytes()
    monkeypatch.setenv(crm.MIRROR, str(path))
    state = {}
    inspect = sample(ctx, state, "inspect", 1)
    reject(ctx | {"project": str(uuid4())}, state, inspect)
    reject(ctx, state, dict(inspect, profile=profile))
    crm.run(ctx, state, inspect)
    crm.run(ctx, state, sample(ctx, state, "map"))
    reject(ctx, state, dict(page, action="pull"))
    assert crm.run(ctx, state, sample(ctx, state, "pull"))["cursor"] == "p2"
    assert crm.run(ctx, state, request)["action"] == "query_original"
    reject(ctx, state, request)
    query = sample(ctx, state, "lookup")
    reject(
        ctx,
        state,
        dict(query, receipt={**payload, "receipt_id": "forged", "status": "applied"}),
    )
    result = crm.run(ctx, state, query)
    assert result["action"] == "settled" and not result["automatic_retry"]
    assert result["receipt_id"] == "ref-01"
    reject(ctx, state, query)
    assert path.read_bytes() == before


def test_517_exported_evidence_alone_cannot_authorize_resubmission(ctx):
    state = progress(ctx, "inspect", "lost")
    lookup = sample(ctx, state, "lookup")
    request = state["receipts"][lookup["request_id"]]["request"]
    for update, action in (
        ({}, "unknown"),
        ({"receipt_id": "x", "value": "wrong"}, "mismatch"),
        ({**request, "receipt_id": "z", "status": "applied"}, "unverified_file"),
    ):
        result = crm.run(ctx, state, dict(lookup, receipt=update))
        assert result["action"] == action and not result["automatic_retry"]


def test_518_decision_record_leaves_parent_and_contracts_untouched(ctx):
    state = progress(ctx, "inspect", "map")
    cmd = sample(ctx, state, "dedupe")
    before = deepcopy(state["directory"])
    assert before["possible_duplicates"] == [["org-A", "org-B"]]
    assert crm.run(ctx, state, cmd)["decision"] == "independent"
    assert crm.run(ctx, state, dict(cmd, decision="request_merge"))["revisions"] == [
        1,
        1,
    ]
    reject(ctx, state, dict(cmd, decision="request_merge", b="org-C"))
    assert state["directory"] == before


def test_519_currency_stage_and_missing_rows_with_offsetting_differences(ctx):
    state = progress(ctx, "inspect")
    cmd = sample(ctx, state, "balance")
    row = cmd["local"][0]
    cmd["local"] += [
        dict(row, external_id="D2", amount="100"),
        dict(row, external_id="D3", currency="USD"),
    ]
    cmd["remote"] = [
        dict(row, amount="3400"),
        dict(row, external_id="D2", amount="200"),
        dict(row, external_id="D4", stage="立项"),
    ]
    result = crm.run(ctx, state, cmd)
    assert result["only_local"] == ["D3"] and result["only_remote"] == ["D4"]
    assert [item["external_id"] for item in result["mismatch"]] == ["D1", "D2"]
    cny = next(
        r for r in result["stages"] if r["currency"] == "CNY" and r["stage"] == "评审"
    )
    assert cny["delta_local_minus_remote"] == "0.00" and cny["local"]["count"] == 2
    reject(ctx, state, dict(cmd, local=[row, row]))
    reject(ctx, state, dict(cmd, remote=[dict(row, amount="2.001")]))


def test_512_read_permissions_checked_again_when_ledger_changes(
    ctx, tmp_path, monkeypatch
):
    path = tmp_path / "ledger.sqlite"
    manual = progress(ctx, "inspect")
    profile = sample(ctx, manual, "inspect")["profile"]

    def publish(blob):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(crm.DDL.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
            db.execute(
                "INSERT OR REPLACE INTO crm_exports VALUES (?,?,?,?,?,?)",
                (
                    ctx["space"],
                    ctx["project"],
                    "fixture",
                    "profile",
                    "current",
                    json.dumps(blob),
                ),
            )

    publish(profile)
    monkeypatch.setenv(crm.MIRROR, str(path))
    state = {}
    crm.run(ctx, state, sample(ctx, state, "inspect", 1))
    crm.run(ctx, state, sample(ctx, state, "lost"))
    lookup = sample(ctx, state, "lookup")
    assert crm.run(ctx, state, lookup)["action"] == "unknown"
    publish(dict(profile, permissions=["account_lookup"]))
    reject(ctx, state, lookup)
    publish(dict(profile, permissions=["account_lookup", "account_write"]))
    reject(ctx, state, lookup)


def test_515_reassignment_and_owner_restoration_do_not_resurrect_old_review(ctx):
    state = progress(ctx, "inspect", "map", "pull", "owners", "propose")
    second = ctx | {"actor": "seller"}
    previous = sample(second, state, "confirm")
    owner = sample(ctx, state, "owners")
    crm.run(ctx, state, dict(owner, remote="other"))
    crm.run(ctx, state, owner)
    reject(second, state, previous)
    ctx["rev"] += 2
    renewal = sample(ctx, state, "propose")
    renewal["local_revision"] = 1
    crm.run(ctx, state, renewal)
    reject(second, state, previous)
    crm.run(second, state, sample(second, state, "confirm"))
    assert state["review_history"][-1]["state"] == "stale"


def test_518_recheck_duplicate_when_source_revised(ctx):
    state = progress(ctx, "inspect", "map", "dedupe")
    assert "dedupe" not in [x["cmd"]["action"] for x in crm.examples(ctx, state)]
    crm.run(
        ctx,
        state,
        {
            "action": "map",
            "accounts": [dict(state["accounts"]["org-A"], external_revision=2)],
        },
    )
    assert sample(ctx, state, "dedupe")["b"] == "org-B"


@pytest.mark.parametrize("rejoined", ["ops", "seller"])
def test_516_same_user_id_with_new_membership_requires_fresh_assignment(ctx, rejoined):
    ctx["_tickets"] = {
        "ops": "ticket-owner",
        "seller": "ticket-seller",
        "other": "ticket-other",
    }
    state = progress(ctx, "inspect", "map", "pull")
    owners = sample(ctx, state, "owners")
    reject(ctx | {"_tickets": {"ops": "ticket-owner"}}, state, owners)
    crm.run(ctx, state, owners)
    proposal = sample(ctx, state, "propose")
    new_ctx = {**ctx, "_tickets": {**ctx["_tickets"], rejoined: "new-ticket"}}
    reject(new_ctx, state, proposal)
    crm.run(ctx, state, proposal)
    old = sample(ctx | {"actor": "seller"}, state, "confirm")
    assert "ticket-owner" not in str(state) and "ticket-seller" not in str(state)
    reviewer = new_ctx | {"actor": "seller"}
    reject(reviewer, state, old)
    suggestions = {row["cmd"]["action"] for row in crm.examples(reviewer, state)}
    assert not suggestions & {"propose", "confirm"}
    crm.run(new_ctx, state, owners)
    reject(reviewer, state, old)
    crm.run(new_ctx, state, proposal)
    reject(reviewer, state, old)
    fresh = sample(reviewer, state, "confirm")
    assert crm.run(reviewer, state, fresh)["state"] == "reviewed"


def test_512_nonlocal_mirror_requires_matching_region_on_every_read(
    ctx, tmp_path, monkeypatch
):
    ctx["region"] = "SG"
    path = tmp_path / "sg.sqlite"
    profile = sample(ctx, {}, "inspect")["profile"]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(crm.DDL)
        db.execute(
            "INSERT INTO crm_exports VALUES (?,?,?,?,?,?)",
            (
                ctx["space"],
                ctx["project"],
                "fixture",
                "profile",
                "current",
                json.dumps(profile),
            ),
        )
    monkeypatch.setenv(crm.MIRROR, str(path))
    inspect = {"action": "inspect", "system": "fixture", "environment": "loopback"}
    state = {}
    reject(ctx, state, inspect)
    monkeypatch.setenv(crm.MIRROR_REGION, "GB")
    reject(ctx, state, inspect)
    monkeypatch.setenv(crm.MIRROR_REGION, "SG")
    crm.run(ctx, state, inspect)
    crm.run(ctx, state, sample(ctx, state, "lost"))
    lookup = sample(ctx, state, "lookup")
    assert crm.run(ctx, state, lookup)["action"] == "unknown"
    monkeypatch.setenv(crm.MIRROR_REGION, "GB")
    reject(ctx, state, lookup)
    reject(ctx | {"region": "GB"}, state, lookup)
