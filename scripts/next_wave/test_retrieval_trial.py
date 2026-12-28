"""End-to-end fixed holdout against fresh projects, never an existing account."""

import json
from pathlib import Path

import pytest
import retrieval_trial as trial
from fastapi import HTTPException


@pytest.fixture(scope="module")
def snapshot():
    return trial.run()


def test_native_scoring_with_independent_labels(snapshot):
    data = snapshot["authorized_snapshot"]
    assert data["synthetic"] and data["methods_used"] == 1 and data["semantic_model"]
    assert data["visible_pages"] == 12 and data["n"] == len(trial.HOLDOUT)
    assert len(data["queries"]) == 17
    assert data["threshold"] == 0.8
    for lane, target in (
        ("keyword", 7),
        ("semantic", 5),
        ("experience", 4),
        ("fusion", 13),
    ):
        metrics = data["lanes"][lane]
        assert metrics["hits"] == target
        assert metrics["hit_at_5"] == target / 17
        assert metrics["relevant"] == 26
        assert 0 <= metrics["mrr_at_5"] <= 1
        count = 0
        for (q, gold), row in zip(trial.HOLDOUT, data["queries"], strict=True):
            assert q == row["query"] and list(gold) == list(row["expected_pages"])
            found = row["lanes"][lane]
            assert len(found) <= 5 and len({r["ref"] for r in found}) == len(found)
            count += any(r["page"] in gold for r in found)
            for hit in found:
                assert len(hit["ref"]) == 64
                assert hit["reasons"]
                if lane != "fusion":
                    assert set(hit["reasons"]) == {lane}
                if "experience" in hit["reasons"]:
                    assert len(hit["method"]["method"]) == 64
                    assert len(hit["method"]["shared_terms"]) >= 2
                else:
                    assert "method" not in hit
        assert count == target


def test_explains_fusion_and_bounds_top_five(snapshot):
    q = {
        row["query"]: row["lanes"] for row in snapshot["authorized_snapshot"]["queries"]
    }
    assert q["funding"]["fusion"][0]["page"] == 1
    assert set(q["funding"]["fusion"][0]["reasons"]) == {"experience", "semantic"}
    assert not q["appropriation"]["keyword"] and not q["appropriation"]["semantic"]
    assert q["appropriation"]["experience"]
    assert not q["工期"]["keyword"] and q["工期"]["semantic"][0]["page"] == 5
    assert not q["验收"]["fusion"]
    assert len(q["project"]["fusion"]) == 5


def test_controls_revoke_method_without_suppressing_readable_evidence(snapshot):
    for name in (
        "draft",
        "other_actor",
        "other_region",
        "mentor_revoked",
        "mentor_regranted",
        "source_replaced",
    ):
        control = snapshot["controls"][name]
        assert control["methods"] == 0
        assert control["hits"] == {
            "keyword": 7,
            "semantic": 5,
            "experience": 0,
            "fusion": 10,
        }
    no_vectors = snapshot["controls"]["keyword_and_experience"]["hits"]
    assert no_vectors == {"keyword": 7, "semantic": 0, "experience": 4, "fusion": 11}
    assert snapshot["controls"]["outside_project_status"] == 403
    assert all(
        not any(row["returned"].values())
        for row in snapshot["authorized_snapshot"]["negative_controls"]
    )
    raw = json.dumps(snapshot)
    for value in [
        *trial.PAGES,
        "Restrictedannex describes funding",
        "Stop when authority remains unclear",
        "Validation service",
    ]:
        assert value not in raw


def test_forged_package_and_inflight_withdrawal_block_results(monkeypatch):
    with trial.sandbox() as t:
        t.publish()
        model = Path(trial.os.environ["AF_DOCUMENT_EMBEDDINGS"])
        before = model.read_bytes()
        model.write_bytes(before + b" ")
        with pytest.raises(ValueError, match="trial_invariant"):
            trial.calibration(t)
        model.write_bytes(before)
        measure = trial.score

        def withdraw(*args):
            report = measure(*args)
            assert report["lanes"]["experience"]["hits"] > 0
            t.withdraw()
            return report

        monkeypatch.setattr(trial, "score", withdraw)
        with pytest.raises(HTTPException) as exc:
            trial.calibration(t)
        assert exc.value.status_code == 409
        monkeypatch.setattr(trial, "score", measure)
        assert trial.summary(t)["methods"] == 0
