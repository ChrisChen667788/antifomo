import json
import subprocess
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from amendment import fixture, uid
from amendment_impact import ImpactPlan, evaluate, sha
from clauses import digest
from notices_source import Invalid

NOW = datetime(2026, 10, 2, tzinfo=UTC)


def run(d):
    return evaluate(
        d["view"],
        d["ledger"],
        d["answers"],
        ImpactPlan.model_validate(d["plan"]),
        NOW,
        d["books"],
    )


def change(d, old, new):
    span = d["answers"]["items"][0]["spans"][0]
    assert old in span["text"]
    span["text"] = span["text"].replace(old, new)
    d["plan"]["answers"][0]["answer_sha256"] = sha(span["text"])


def test_owner_queue_is_read_only_and_marked_as_manual():
    d = fixture()
    source = deepcopy(d)
    result = run(d)
    assert d == source
    assert (
        not result["written"] and not result["sent"] and not result["authority_granted"]
    )
    assert [t["kind"] for t in result["targets"]] == ["quotation", "technical"]
    assert result["targets"][0]["quote_row"] == 1
    assert result["targets"][1]["line"] == 2
    assert [p["role"] for p in result["pending_notifications"]] == ["finance", "sa"]
    assert len(result["pending_notifications"][1]["items"]) == 2
    preview = result["extensions"][0]["rows"][0]
    assert preview["issues"] == ["recheck_validity", "renew_ack"]
    assert preview["periods"][0]["before"] == []
    assert "deadline" in preview["periods"][0]["new_gaps"]
    raw = json.dumps(result)
    for private in [
        uid(2),
        uid(3),
        "commercial schedule",
        "performance certificate",
        "143.01",
    ]:
        assert private not in raw


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("buyer", "other"),
        ("buyer_identifier", "other"),
        ("project_number", "other"),
        ("package_number", "B"),
        ("package_number", ""),
    ],
)
def test_package_identity_never_inferred(field, value):
    d = fixture()
    d["answers"]["items"][0]["identity"][field] = value
    with pytest.raises(Invalid, match="identity"):
        run(d)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("标包：A", "标包：B", "explicit_lot_required"),
        ("标包：A", "标包：A，标包：B", "explicit_lot_required"),
        ("标包：A", "标包：A，适用于全部包", "explicit_lot_required"),
        ("采购人答复", "客户来函", "answer_locator"),
        ("A-1", "A-10", "anchor"),
        ("TECH-09", "TECH-090", "anchor"),
        ("TECH-09", "TECH-09 与 TECH-09", "anchor"),
        ("2027-02-01", "2027-02-02", "date_anchor"),
        ("调整", "暂定", "manual_date_review"),
    ],
)
def test_anchors_must_be_exact_and_affirmative(old, new, error):
    d = fixture()
    change(d, old, new)
    with pytest.raises(Invalid, match=error):
        run(d)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", "historical"),
        ("status", "manual_review"),
        ("revision_id", uid(61)),
        ("signal_id", uid(62)),
    ],
)
def test_stale_or_unmatched_answers(field, value):
    d = fixture()
    d["answers"]["items"][0][field] = value
    with pytest.raises(Invalid):
        run(d)


def test_deadline_impact_cannot_be_omitted():
    d = fixture()
    d["plan"]["answers"][0]["delay"] = None
    with pytest.raises(Invalid, match="time_review_required"):
        run(d)


def test_new_deadline_requires_other_milestones_to_be_reconfirmed():
    d = fixture()
    change(d, "，开标时间：2027-02-05T00:00:00Z，履约时间：2027-03-10T00:00:00Z", "")
    delay = d["plan"]["answers"][0]["delay"]
    del delay["opening"], delay["performance"]
    diff = run(d)["extensions"][0]
    assert diff["time_order_review"]
    assert "reconfirm_opening_and_performance" in diff["rows"][0]["periods"][0]["after"]


def test_no_unrelated_lot_or_proof_lookup():
    d = fixture()
    vol = deepcopy(d["view"]["volumes"][0])
    vol.update(lot="B", id=uid(44), rows=[], block="hidden")
    d["view"]["volumes"].append(vol)
    assert [r["lot"] for r in run(d)["extensions"]] == ["A"]
    d["plan"]["answers"][0]["volume"] = uid(44)
    with pytest.raises(Invalid, match="package_mismatch"):
        run(d)


@pytest.mark.parametrize(
    ("test", "code"),
    [
        ("revoked", "proof_out_of_scope"),
        ("scope", "proof_out_of_scope"),
        ("ack", "ack_expired"),
        ("absent", "missing_lot_ack"),
        ("review", "independent_review"),
    ],
)
def test_original_proof_gates_still_apply(test, code):
    d = fixture()
    if test == "revoked":
        d["view"]["proofs"][0]["revoked"] = True
    if test == "scope":
        d["view"]["proofs"][0]["lots"] = ["B"]
    if test == "ack":
        d["ledger"]["entries"][0]["expires"] = NOW.isoformat()
    if test == "absent":
        d["ledger"]["entries"] = []
    if test == "review":
        d["view"]["volumes"][0]["rows"][1]["review"]["actor"] = uid(3)
    row = run(d)["extensions"][0]["rows"][0]
    assert row["issues"] == [code] and not row["periods"]


def test_coverage_and_approval_lifetimes_are_distinct():
    d = fixture()
    d["view"]["proofs"][0]["end"] = "2027-03-10"
    row = run(d)["extensions"][0]["rows"][0]
    assert row["issues"] == ["renew_ack"] and not row["periods"][0]["new_gaps"]
    d["ledger"]["entries"][0]["expires"] = "2027-02-01T00:00:01Z"
    assert not run(d)["extensions"][0]["rows"][0]["issues"]


def test_unassigned_or_stale_people_not_notified():
    d = fixture()
    d["plan"]["owners"][0]["active"] = False
    d["plan"]["owners"][1]["expires"] = NOW.isoformat()
    result = run(d)
    assert not result["pending_notifications"]
    assert all(r["issue"] == "reassign" for r in result["targets"])


def test_revision_and_price_fingerprints():
    d = fixture()
    d["plan"]["revision"] += 1
    with pytest.raises(Invalid, match="snapshot_changed"):
        run(d)
    d = fixture()
    sheet = d["books"]["items"][0]["sheet"]
    sheet["rows"][0]["subtotal"] = "0.00"
    with pytest.raises(Invalid, match="quote_version"):
        run(d)
    d["plan"]["answers"][0]["targets"][0]["sheet_digest"] = digest(sheet)
    assert run(d)["targets"][0]["arithmetic_issues"]
    d["books"]["items"][0]["lot"] = "B"
    with pytest.raises(Invalid, match="sheet_scope"):
        run(d)


def test_local_cli_no_mutation_or_sensitive_output(tmp_path):
    args = []
    for name, content in fixture().items():
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(content))
        args.extend(["--" + name, str(path)])

    def cli():
        return subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("amendment.py")),
                "review",
                *args,
                "--simulate-at",
                NOW.isoformat(),
            ],
            check=False,
            capture_output=True,
            timeout=15,
        )

    initial = {p: p.read_bytes() for p in tmp_path.iterdir()}
    result = cli()
    assert result.returncode == 0 and json.loads(result.stdout)["simulation"]
    assert initial == {p: p.read_bytes() for p in tmp_path.iterdir()}
    (tmp_path / "plan.json").write_text('{"NeverPrint":1}')
    error = cli()
    assert error.returncode == 2 and b"NeverPrint" not in error.stdout + error.stderr
