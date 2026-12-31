"""Regression tests for offline workflows. All inputs are synthetic and process-local."""

import json
from hashlib import sha256
from uuid import UUID

import commerce
import crm
import pytest


def test_refunds_resolve_by_project_even_with_identical_receipts():
    files = commerce.example()
    sample = commerce.sample()
    plan, statement, fx = (json.loads(files[k]) for k in ("plan", "statement", "fx"))
    project = str(UUID(int=42))
    sample["balances"].append(dict(sample["balances"][0], project=project))
    for i, ref in enumerate(("B3", "B4")):
        plan["rows"].append(dict(plan["rows"][i], project=project, bank_reference=ref))
        statement["rows"].append(
            dict(
                statement["rows"][i],
                bank_reference=ref,
                reverse_reference="B3" if i else None,
            )
        )
        fx["rows"].append(dict(fx["rows"][i], bank_reference=ref))
    for key, rows in [("statement", statement), ("fx", fx)]:
        files[key] = json.dumps(rows).encode()
        plan[key + "_sha256"] = sha256(files[key]).hexdigest()
    files["plan"] = json.dumps(plan).encode()
    result = commerce.cash(sample, files)
    assert [row["reverse_line"] for row in result["handover"]] == [None, 1, None, 3]
    assert [row["projected_minor"] for row in result["balances"]] == [2500, 2500]
    assert not result["posted"] and not result["close_allowed"]


def test_optional_reversal_key_on_original_credit():
    files = commerce.example()
    plan = json.loads(files["plan"])
    del plan["rows"][0]["reverse"]
    files["plan"] = json.dumps(plan).encode()
    result = commerce.cash(commerce.sample(), files)
    assert result["handover"][0]["reverse_line"] is None
    assert result["handover"][1]["reverse_line"] == 1


def test_rejected_statement_identifies_case_variant_duplicates():
    files = commerce.example()
    statement = json.loads(files["statement"])
    statement["rows"][1]["bank_reference"] = "b1"
    files["statement"] = json.dumps(statement).encode()
    plan = json.loads(files["plan"])
    plan["statement_sha256"] = sha256(files["statement"]).hexdigest()
    files["plan"] = json.dumps(plan).encode()
    result = commerce.cash(commerce.sample(), files)
    assert result["status"] == "rejected"
    assert result["duplicate_statement_lines"] == [1, 2]


@pytest.fixture
def checkpoint():
    scope = {
        "system": "fixture",
        "space_id": str(UUID(int=1)),
        "environment": "sandbox",
    }
    event = {
        "external_id": "deal",
        "account_ref": "org",
        "lot_id": "A",
        "action": "upsert",
        "external_revision": 1,
    }
    page = {"scope": scope, "cursor": "start", "after": "next", "changes": [event]}
    start = crm.Pull(scope=scope, page=page, issued={"deal": ["contract"]})
    return crm.Pull(scope=scope, page=page, state=crm.pull(start)["state"])


@pytest.mark.parametrize("issued", [{"deal": ["added"]}, {"other": ["contract2"]}])
def test_replay_cannot_amend_issued_documents(checkpoint, issued):
    original = checkpoint.state.model_dump()
    checkpoint.issued = issued
    with pytest.raises(ValueError):
        crm.pull(checkpoint)
    assert checkpoint.state.model_dump() == original


def test_invalid_cursor_cannot_poison_retry(checkpoint):
    original = checkpoint.state.model_dump()
    checkpoint.issued = {"deal": ["addendum"]}
    checkpoint.page.cursor = "unknown"
    checkpoint.page.after = "third"
    with pytest.raises(ValueError):
        crm.pull(checkpoint)
    assert checkpoint.state.model_dump() == original
    checkpoint.page.cursor = "next"
    result = crm.pull(checkpoint)
    assert result["preserved"] == {"deal": ["contract", "addendum"]}
    assert checkpoint.state.model_dump() == original
    assert crm.pull(checkpoint) == result


def test_unknown_deal_cannot_claim_materials_on_new_page(checkpoint):
    checkpoint.page.cursor, checkpoint.page.after = "next", "third"
    checkpoint.issued = {"other": ["addendum"]}
    with pytest.raises(ValueError):
        crm.pull(checkpoint)


def test_replay_with_or_without_existing_material_is_idempotent(checkpoint):
    original = checkpoint.state.model_dump()
    for issued in ({}, {"deal": ["contract"]}):
        checkpoint.issued = issued
        replay = crm.pull(checkpoint)
        assert replay["state"] == original
        assert replay["status"] == "replay" and not replay["events"]


@pytest.mark.parametrize(
    "invalid", [{"lots": "AB"}, {"delegate": "false"}, {"delegate": 1}]
)
def test_malformed_lot_scope_cannot_confirm_any_lot(invalid):
    import clauses_lots
    from test_clauses_lots import NOW, pair

    view, ledger = pair()
    view["proofs"][0].update(invalid)
    result = clauses_lots.audit(view, ledger, now=NOW)
    assert result["counts"] == {"needs_review": 2}
    assert all(r["issues"] == ["proof_out_of_scope"] for r in result["items"])


def test_missing_proof_in_one_lot_does_not_abort_the_other():
    import clauses_lots
    from test_clauses_lots import NOW, pair, uid

    view, ledger = pair()
    ledger["entries"].pop()
    row = view["volumes"][1]["rows"][0]
    row["response"]["proofs"] = [uid(80)]
    row["check"]["match"] = [[uid(80)]]
    report = clauses_lots.audit(view, ledger, now=NOW)
    assert report["counts"] == {"matched": 1, "needs_review": 1}
    assert report["items"][1]["issues"] == ["missing_proof"]


@pytest.mark.parametrize(
    "text",
    [
        "- CNY 123.45",
        "金额：−\tCNY 123.45。",
        "（CNY 123.45）",
        "( CNY 123.45 )",
        "CNY 123.45 -",
        "CNY 123.45 − 9.00",
    ],
)
def test_negative_or_accounting_amount_is_not_positive_evidence(text):
    import inference
    from references import plan
    from test_references import sample

    data = sample()
    entry = data["projects"][0]["ledger"]["entries"][0]
    entry["text"] = text
    entry["text_digest"] = sha256(text.encode()).hexdigest()
    start = text.index("CNY")
    item = {
        "address": plan(data)["rows"][0]["address"],
        "start": start,
        "end": start + len("CNY 123.45"),
        "currency": "CNY",
        "amount_minor": 12345,
    }
    report = inference.claims({"projects": data["projects"], "items": [item]})
    assert report["review"][0]["state"] == "amount_mismatch"
    assert not report["review"][0]["approved"]


@pytest.mark.parametrize("text", ["\u200b", "\u0308", "\u200e\ufeff"])
def test_invisible_language_pack_blocks_offline_proof(text, tmp_path):
    import lingua

    data = lingua.sample()
    data["source"]["label"] = "Owner"
    data["translations"]["label"] = text
    result = lingua.review(lingua.Packet.model_validate(data), tmp_path / "out")
    assert "language_pack" in result["blocked"]
    assert result["pack"]["issues"]["label"] == "missing"
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("An invitation to tenderness", None),
        ("Misrequest for quotation", None),
        ("a request for quotation.", "t2"),
        ("中英RFQ询价", "t2"),
    ],
)
def test_approved_multiword_terms_need_whole_word_boundaries(query, expected):
    import lingua

    packet = lingua.Packet.model_validate(lingua.sample())
    question = lingua.Query(
        id="new", expected=expected, versions={"zh": "询价", "en": query}
    )
    outcome = lingua.benchmark({t.id: t for t in packet.terms}, [question])
    assert outcome["en"]["runs"][0]["result"] == expected


@pytest.mark.parametrize(
    "phrase", ["Price request", "Request for quote", "quotation request"]
)
def test_procurement_suggestion_requires_approval(phrase):
    from copy import deepcopy

    from test_enterprise_region import approved, invoke

    state = approved()
    before = deepcopy(state)
    result = invoke(state, "lookup", term=phrase)
    assert not result["matches"] and not result["ambiguous"]
    assert [item["id"] for item in result["suggestions"]] == ["t2"]
    assert state == before
    form = deepcopy(state["form"])
    form["terms"][1]["aliases"].append(phrase)
    invoke(state, "prepare", form=form)
    invoke(state, "confirm_date")
    invoke(state, "publish", "owner")
    exact = invoke(state, "lookup", term=phrase)
    assert exact["matches"][0]["id"] == "t2"
    assert not exact["suggestions"]


@pytest.mark.parametrize(
    "phrase", ["price request denied", "price", "报价表", "pricerequest"]
)
def test_procurement_does_not_widen_ambiguous_terms(phrase):
    from test_enterprise_region import approved, invoke

    assert not invoke(approved(), "lookup", term=phrase)["suggestions"]
