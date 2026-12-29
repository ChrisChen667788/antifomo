"""Server checks for the authenticated desk. Browser interactions live in enterprise_desk_trial.mjs."""

from copy import deepcopy

import enterprise_crm
import enterprise_desk as desk
import enterprise_ops
import pytest


@pytest.fixture
def ctx():
    return {
        "project": "d8186387-f36d-4c62-a833-cba8533dfafe",
        "space": "8de4d527-ca2f-450c-892c-6e71b2203c17",
        "region": "SG",
        "actor": "a",
        "admins": ["a"],
        "rev": 0,
        "editors": ["a", "b"],
        "_tickets": {"a": "private-a", "b": "private-b"},
        "_source": {
            "title": "Synthetic",
            "next_action": "Confirm scope",
            "stage": "lead",
            "revision": 1,
        },
        "now": "2026-12-29T01:05:00Z",
        "_related": {},
    }


def save(row, **changes):
    return {
        "action": "save_review",
        "id": row["id"],
        "basis": row["basis"],
        "changes": changes,
        "before": {k: row["fields"][k] for k in changes},
    }


def add_accounts(ctx):
    crm = {}
    for action in ("inspect", "map", "owners"):
        cmd = next(
            v["cmd"]
            for v in enterprise_crm.examples(ctx, crm)
            if v["cmd"]["action"] == action
        )
        enterprise_crm.run(ctx, crm, cmd)
        ctx["rev"] += 1
    ctx["_related"]["crm"] = crm


def test_620_pane_preferences_cannot_pollute_project_data(ctx):
    state = {}
    view = desk.visible(ctx, state)
    assert view["scope"] != desk.visible({**ctx, "actor": "b"}, state)["scope"]
    assert "private-a" not in str(view)
    for bad in [
        {"action": "layout", "left": 40},
        save(view["rows"][0], next="note") | {"width": 52},
    ]:
        with pytest.raises(ValueError):
            desk.run(ctx, state, bad)
        assert not state


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("region", "GB"),
        ("space", "t"),
        ("project", "g"),
        ("_tickets", {"a": "changed"}),
    ],
)
def test_621_snapshot_requires_same_user_grant_and_source(ctx, field, value):
    state = {}
    old = desk.visible(ctx, state)
    assert old["scope"] != desk.visible({**ctx, field: value}, state)["scope"]
    row = old["rows"][0]
    desk.run(ctx, state, save(row, review="Superseded text"))
    ctx["_source"]["revision"] += 1
    now = desk.visible(ctx, state)
    assert now["rows"][0]["stale"] and "Superseded" not in str(now)
    with pytest.raises(ValueError):
        desk.run(ctx, state, save(row, review="Try again"))


def test_622_row_identity_survives_sort_and_revoked_owner(ctx):
    add_accounts(ctx)
    rows = desk.visible(ctx, {})["rows"]
    customer = next(r for r in rows if r["owner"] == "a")
    assert customer["kind"] == "customer"
    assert len({r["id"] for r in rows}) == len(rows)
    ctx["editors"] = ["b"]
    now = desk.visible({**ctx, "actor": "b"}, {})
    assert next(r for r in now["rows"] if r["id"] == customer["id"])["owner"] is None


def test_623_source_customer_quote_links_and_sensitive_fields(ctx):
    add_accounts(ctx)
    quote = {
        "quote_id": 1,
        "policy": 1,
        "finance": "b",
        "checks": [],
        "draft": {
            "contract": "C30",
            "currency": "USD",
            "promises": ["standard"],
            "terms_days": 30,
            "lines": [{"quantity": 2, "unit_minor": 4500, "cost": "private-cost"}],
        },
    }
    ctx["_related"]["commerce"] = {"quotes": [quote], "policies": [{}]}
    view = desk.visible(ctx, {})
    rows = {r["id"]: r for r in view["rows"]}
    price = view["prices"][0]
    assert price["amount"] == 9000
    assert rows[price["id"]]["kind"] == "quote"
    assert any(price["contract"] in a["contracts"] for a in view["accounts"])
    assert "private-cost" not in str(view)


def test_624_compare_fields_exactly_preserve_unrelated_edits(ctx):
    state = {}
    first = desk.visible(ctx, state)["rows"][0]
    desk.run(ctx, state, save(first, review="A"))
    other = {**ctx, "actor": "b"}
    before = deepcopy(state)
    with pytest.raises(ValueError):
        desk.run(other, state, save(first, review="B", next="C"))
    assert state == before
    desk.run(other, state, save(first, next="C"))
    final = desk.visible(ctx, state)["rows"][0]
    assert final["fields"] == {"review": "A", "next": "C"}
    assert not final["pending"]
    assert final["editor"] == "b"
    desk.run(ctx, state, save(final, review="B", next="D"))
    assert desk.visible(ctx, state)["rows"][0]["fields"] == {"review": "B", "next": "D"}


def test_625_one_node_projection_includes_parent_and_duplicate_risk(ctx):
    add_accounts(ctx)
    view = desk.visible(ctx, {})
    rows = {r["id"]: r for r in view["rows"] if r["kind"] == "customer"}
    assert set(rows) == {a["id"] for a in view["accounts"]}
    assert len(rows) == 3
    assert sum(r["risk"] == "duplicate" for r in rows.values()) == 2
    assert any(a["parent"] == "org-A" for a in view["accounts"])


def test_626_dissent_preserves_people_time_and_duplicate_opinions(ctx):
    state = {}
    cmd = {
        "action": "add_opinion",
        "clause": "T4",
        "message": "Clarify",
        "decision": "clarify",
    }
    desk.run(ctx, state, cmd)
    later = {**ctx, "actor": "b", "now": "2026-12-29T01:10:00Z"}
    desk.run(later, state, cmd)
    desk.run(later, state, {**cmd, "decision": "return"})
    desk.run(ctx, state, {**cmd, "clause": "T5"})
    timeline = desk.visible(ctx, state)["timeline"]
    assert len(timeline) == 2 and timeline[0]["split"]
    entries = next(
        g["entries"] for g in timeline[0]["groups"] if g["decision"] == "clarify"
    )
    assert entries == [
        {"actor": "b", "at": later["now"]},
        {"actor": "a", "at": ctx["now"]},
    ]
    for bad in [
        cmd | {"actor": "b"},
        cmd | {"decision": "approve"},
        cmd | {"message": "    "},
    ]:
        with pytest.raises(ValueError):
            desk.run(ctx, state, bad)


def test_627_segmented_reading_keeps_exact_full_source_and_no_attachment(ctx):
    text = "Warranty\n" * 3000
    ctx["_related"]["ops"] = {
        "documents": {"T": enterprise_ops.document("T", text, "SGVsbG8=")}
    }
    view = desk.visible(ctx, {})
    row = view["rows"][1]
    assert row["text"] == text and "SGVsbG8=" not in str(view)
    state = {}
    desk.run(ctx, state, save(row, next="Confirm"))
    ctx["_related"]["ops"]["documents"].clear()
    assert "Confirm" not in [
        r["fields"]["next"] for r in desk.visible(ctx, state)["rows"]
    ]
    with pytest.raises(ValueError):
        desk.run(ctx, state, save(row, next="stale"))


def test_628_table_and_list_share_unicode_without_markup_or_coercion(ctx):
    state = {}
    row = desk.visible(ctx, state)["rows"][0]
    text = "核查 · status 🖋️ <review> "
    desk.run(ctx, state, save(row, review=text))
    assert desk.visible(ctx, state)["rows"][0]["fields"]["review"] == text
    with pytest.raises(ValueError):
        desk.run(ctx, state, save(row, next="X" * 1201))


def test_629_errors_and_identical_retry_do_not_duplicate_changes(ctx):
    row = desk.visible(ctx, {})["rows"][0]
    state = {}
    cmd = save(row, next="Review")
    for denied in (ctx | {"actor": "x"}, ctx | {"readonly": True}):
        with pytest.raises(ValueError):
            desk.run(denied, state, cmd)
        assert state == {}
    assert desk.run(ctx, state, cmd)["review_only"]
    with pytest.raises(ValueError):
        desk.run(ctx, state, cmd)
    assert len(state["reviews"]) == 1
