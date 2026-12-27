from pathlib import Path

import pytest
import readiness as check

DOC = Path(__file__).resolve().parents[2] / "docs/acceptance/evidence"


def test_real_regression_receipt_and_rejected_partial_copy():
    report = check.load(DOC / "volume-restricted.json")
    assert check.volume(report)["restricted_lot_writes"] == 1200
    assert not check.volume(report)["reopened_verified"]
    receipt = dict(
        report, reopened_approved=600, reopened_revision=report["final_revision"]
    )
    assert check.volume(receipt)["reopened_verified"]
    with pytest.raises(ValueError):
        check.volume(dict(receipt, reopened_approved=599))
    for field, value in [
        ("verified_commits", 1199),
        ("failed_writes", 1),
        ("stale_checksum", 200),
        ("restricted_lots", False),
    ]:
        with pytest.raises(ValueError):
            check.volume({**report, field: value})


def test_no_substitution_of_browsers_or_generated_people():
    sample = {
        "candidate": "b" * 40,
        "devices": [
            {
                "device": "mac",
                "system_version": "test",
                "action": "safari",
                "physical": False,
                "passed": True,
                "proof": "a" * 64,
            }
        ],
        "pilot": {
            "origin": "simulated",
            "minimum_group": 5,
            "cohorts": [
                {
                    "role": "销售",
                    "participants": 50,
                    "pass_rate": 1.0,
                    "median_seconds": 10,
                }
            ],
        },
    }
    result = check.matrix(sample)
    assert ["mac", "safari"] in result["missing_device_checks"]
    assert len(result["missing_roles"]) == 4 and not result["production_approved"]
    sample["pilot"]["origin"] = "participants"
    sample["devices"][0]["physical"] = True
    assert len(check.matrix(sample)["missing_roles"]) == 3
    sample["pilot"]["cohorts"][0]["participants"] = 4
    with pytest.raises(ValueError):
        check.matrix(sample)


def test_office_same_source_required_and_no_titles_in_result():
    first = {
        "engine": "WPS",
        "source": "a" * 64,
        "version": "sample",
        "pages": 6,
        "proof": "b" * 64,
        "toc": {"private heading": 3},
    }
    second = dict(first, engine="LibreOffice", proof="d" * 64, pages=8)
    report = {"candidate": "a" * 40, "documents": [first, second]}
    record = check.matrix(report)
    assert record["render_disagreement"][0]["page_delta"] == 2
    assert "private heading" not in str(record)
    second["source"] = "e" * 64
    with pytest.raises(ValueError):
        check.matrix(report)


def test_both_databases_and_full_history_required():
    with pytest.raises(ValueError):
        check.upgrade({"synthetic": True, "result": "passed", "cases": []})


def test_account_for_undecided_and_unselected_notices():
    stage = {
        "total": 4,
        "excluded": 1,
        "selected": 2,
        "selected_excluded": 1,
        "tp": 1,
        "fp": 0,
        "fn": 1,
        "tn": 1,
        "estimated_cny": "2.00",
    }
    data = {
        "all": {
            "first": stage,
            "first_and_rescue": dict(
                stage, selected=3, tp=2, fn=0, estimated_cny="3.00"
            ),
        },
        "estimated": True,
        "assumptions": {
            "seconds_per_selected": 60,
            "labor_fen_per_hour": 6000,
            "collection_fen_per_observed": 0,
        },
    }
    assert check.value(data)["added_valid"] == 1
    stage["total"] = 5
    with pytest.raises(ValueError):
        check.value(data)


def test_gate_requires_reopened_database_evidence():
    report = check.load(DOC / "volume-reopened.json")
    assert check.reopened_volume(report)["reopened_verified"] is True
    with pytest.raises(ValueError):
        check.reopened_volume(check.load(DOC / "volume-restricted.json"))
    for k, v in [
        ("reopened_approved", 600.0),
        ("reopened_revision", 1213),
        ("setup_revisions", False),
        ("failed_writes", False),
    ]:
        with pytest.raises(ValueError):
            check.reopened_volume({**report, k: v})


@pytest.mark.parametrize(
    "field,value",
    [
        ("old_application", {}),
        ("reupgraded_revision", "20261118_0048"),
        ("restored", {}),
        ("old_application_verified", False),
        ("head_only_write_absent", 1),
    ],
)
def test_rollback_requires_pre_upgrade_evidence_and_old_binary(field, value):
    report = check.load(DOC / "upgrade-rollback.json")
    assert check.rollback(report)["cold_restore_paths"] == 4
    proof = report["cases"][2]["rollback"]
    proof[field] = value
    with pytest.raises(ValueError):
        check.rollback(report)
    del report["cases"][2]["rollback"]
    with pytest.raises(ValueError):
        check.rollback(report)
