"""Synthetic XML only, including an isolated CLI process."""

import json
import subprocess
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from defusedxml.common import DefusedXmlException
from notices import example
from notices_review import Plan, review
from notices_source import Invalid, clock
from pydantic import ValidationError

NOW = clock("2026-04-10T10:00:00Z")


def run(raw, plan, now=NOW):
    prepared = deepcopy(plan)
    for row in prepared["publications"]:
        row["source"]["xml_sha256"] = sha256(raw).hexdigest()
    return review(Plan.model_validate(prepared), [raw], now)


def change(n, old, new):
    raw, plan = example()
    chunks = raw.split(b"<ContractNotice>")
    assert old.encode() in chunks[n]
    chunks[n] = chunks[n].replace(old.encode(), new.encode(), 1)
    return run(b"<ContractNotice>".join(chunks), plan)


def test_only_one_lot_moves_raw_appointment_and_original_preserved():
    raw, plan = example()
    before = deepcopy(plan)
    result = run(raw, plan)
    assert before == plan
    assert result["status"] == "manual_review"
    assert not result["automatic_bid"] and not result["appointments_changed"]
    assert result["corrections"][0]["parent"] == "000001-2026"
    assert result["translations"][0]["title"] == "Synthetic example"
    assert result["originals"][0]["title"] == "Exemple fictif"
    first, second = result["lots"]
    assert first["checks"] == [
        {
            "task": "review",
            "appointment": "2026-05-10T12:00:00+02:00",
            "proposed": "2026-05-13T18:00:00+08:00",
            "state": "review_change",
        }
    ]
    assert second["checks"][0]["state"] == "unchanged"
    assert second["candidate_deadline"] == second["previous_deadline"]
    assert first["bidders"][0]["criteria"][0]["issues"] == ["coverage_gap"]
    assert first["bidders"][1]["criteria"][0]["issues"] == ["missing_evidence"]
    assert all(row["eligibility"] is None for row in first["bidders"])


@pytest.mark.parametrize(
    ("old", "new", "issue"),
    [
        ("DEMO-01", "DEMO-02", "branched_or_stale_reference"),
        ("DEMO-01", "NOT-FOUND", "unresolved_reference"),
        ("DEMO-01", "", "unresolved_reference"),
        ("BUYER-A", "BUYER-B", "buyer"),
        ("EXAMPLE-1", "OTHER", "procedure"),
        ("LOT-0001", "LOT-OTHER", "lot_scope"),
        ("LOT-0001", "LOT-0002", "unlisted_change"),
        ("2026-05-18", "2026-05-19", "unlisted_change"),
        ("<ReasonCode>correction", "<ReasonCode>cancel", "not_active_correction"),
        (
            "<ReasonCode>correction",
            "<ReasonCode>cancel-intent",
            "not_active_correction",
        ),
    ],
)
def test_no_revision_by_proximity_or_same_title(old, new, issue):
    r = change(3, old, new)
    assert issue in r["corrections"][0]["issues"]
    assert r["corrections"][0]["parent"] is None
    assert r["status"] == "blocked" and all(
        not lot["candidate_deadline"] for lot in r["lots"]
    )
    assert r["lots"][0]["checks"][0]["proposed"] is None


def test_exact_publication_number_reference():
    r = change(3, "DEMO-01", "000001-2026")
    assert not r["blockers"]


@pytest.mark.parametrize(
    ("old", "new", "issue"),
    [
        ("BUYER-A", "OTHER", "buyer"),
        ("EXAMPLE-1", "OTHER", "procedure"),
        ("LOT-0001", "OTHER", "lots"),
        ("DEMO", "NEW", "id"),
        ("01</VersionID>", "09</VersionID>", "version"),
        ("2026-05-12", "2026-05-13", "lot_fields"),
        ("CERT-A", "CERT-B", "lot_fields"),
    ],
)
def test_language_mismatch_never_replaces_source(old, new, issue):
    r = change(2, old, new)
    assert issue in r["translations"][0]["fields"]
    assert r["blockers"] == ["translation_conflict"]
    assert r["lots"][0]["candidate_notice"] is None


def test_ambiguous_or_clipped_input():
    raw, plan = example()
    plan["publications"].pop()
    with pytest.raises(Invalid, match="unindexed"):
        run(raw, plan)
    with pytest.raises(Invalid, match="duplicate_lot"):
        change(1, "LOT-0002", "LOT-0001")
    with pytest.raises(Invalid, match="stable_buyer_required"):
        change(1, "BUYER-A", "ORG-0001")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("original", "https://example.org/000001-2026"),
        ("language", "eng"),
        ("primary", False),
        ("number", "100000-2026"),
    ],
)
def test_citation_cannot_be_replaced(field, value):
    raw, plan = example()
    plan["publications"][0][field] = value
    with pytest.raises(Invalid):
        run(raw, plan)


def test_no_external_entities_or_stale_bytes():
    raw, plan = example()
    with pytest.raises(DefusedXmlException):
        run(b'<!DOCTYPE Notices [<!ENTITY note "unsafe">]>' + raw, plan)
    with pytest.raises(Invalid, match="source_pointer"):
        review(Plan.model_validate(plan), [raw + b" "], NOW)


@pytest.mark.parametrize(
    "stamp", ["10:00:00", "10:00:00-00:00", "10:00:00+15:00", "25:00:00Z", ""]
)
def test_unknown_time_does_not_inherit_old_deadline(stamp):
    r = change(3, "10:00:00+02:00", stamp)
    assert r["lots"][0]["checks"][0]["state"] == "deadline_unresolved"
    assert not r["lots"][0]["candidate_deadline"]
    assert r["lots"][1]["candidate_deadline"]


def test_completed_and_elapsed_change_proposals():
    raw, plan = example()
    checks = plan["lots"][0]["checks"]
    checks.append(dict(checks[0], task="done", done=True))
    checks.append(dict(checks[0], task="late", appointment="2026-05-14T01:00:00Z"))
    r = run(raw, plan, clock("2026-05-14T00:00:00Z"))
    assert {x["state"] for x in r["lots"][0]["checks"]} == {
        "past_proposal",
        "completed",
        "original_after_deadline",
    }
    r = run(raw, plan, clock("2026-05-15T08:00:00Z"))
    assert "submission_closed" in r["lots"][0]["issues"]
    assert all(not x["proposed"] for x in r["lots"][0]["checks"])


@pytest.mark.parametrize(
    ("patch", "issue"),
    [
        ({"issuer": "different"}, "issuer"),
        ({"product": "different"}, "product"),
        ({"reviewed": False}, "not_reviewed"),
        ({"revoked": True}, "revoked"),
        ({"lots": ["LOT-0002"]}, "lot"),
    ],
)
def test_evidence_cannot_cross_scope(patch, issue):
    raw, plan = example()
    plan["proofs"][0].update(patch)
    details = run(raw, plan)["lots"][0]["bidders"][0]["criteria"][0]
    assert details["issues"] == ["missing_evidence"]
    assert details["excluded"][0]["issues"] == [issue]


def test_delegated_bidder_needs_extra_authority():
    raw, plan = example()
    plan["proofs"][0]["bidder"] = "firm-B"
    r = run(raw, plan)["lots"][0]["bidders"]
    assert r[0]["criteria"][0]["issues"] == ["missing_evidence"]
    assert r[1]["criteria"][0]["excluded"][0]["issues"] == ["delegate"]


@pytest.mark.parametrize(
    ("start", "chain", "expected"),
    [
        ("2026-05-21", "group-1", []),
        ("2026-05-22", "group-1", ["coverage_gap"]),
        ("2026-05-21", "another", ["coverage_gap"]),
    ],
)
def test_coverage_requires_continuity_in_one_chain(start, chain, expected):
    raw, plan = example()
    proof = plan["proofs"][0]
    proof["end"] = "2026-05-20"
    plan["proofs"].append(
        dict(
            proof,
            digest="b" * 64,
            serial="proof-2",
            chain=chain,
            start=start,
            end="2026-06-30",
        )
    )
    row = run(raw, plan)["lots"][0]["bidders"][0]
    assert row["criteria"][0]["issues"] == expected
    assert row["eligibility"] is None


def test_mapped_version_and_unlisted_requirements_stay_visible():
    raw, plan = example()
    plan["lots"][0]["reviewed_notice"] = "000001-2026"
    plan["lots"][0]["requirements"][0]["criterion"] = "UNLISTED"
    row = run(raw, plan)["lots"][0]
    assert set(row["issues"]) == {"criterion_mapping", "review_mapping_again"}
    assert row["bidders"][0]["criteria"][0]["chains"][0]["uncovered"] == [
        "milestones_unresolved"
    ]


def test_no_duplicate_proofs_or_arbitrary_extra_input():
    raw, plan = example()
    plan["proofs"] *= 2
    with pytest.raises(ValidationError):
        run(raw, plan)
    plan["proofs"].pop()
    plan["proofs"][0]["notes"] = "private"
    with pytest.raises(ValidationError):
        run(raw, plan)


def test_real_cli_read_only_and_generic_failure(tmp_path):
    raw, plan = example()
    source = tmp_path / "data.xml"
    index = tmp_path / "index.json"
    source.write_bytes(raw)
    index.write_text(json.dumps(plan))

    def execute(*args):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("notices.py")),
                "review",
                "--xml",
                str(source),
                "--plan",
                str(index),
                "--simulate-at",
                NOW.isoformat(),
                *args,
            ],
            check=False,
            capture_output=True,
            timeout=15,
        )

    before = {x: x.read_bytes() for x in tmp_path.iterdir()}
    assert "原截止" in execute().stdout.decode()
    assert json.loads(execute("--json").stdout)["simulation"]
    assert before == {x: x.read_bytes() for x in tmp_path.iterdir()}
    index.write_text('{"a":"PrivateData","a":2}')
    result = execute("--json")
    assert (
        result.returncode == 2 and b"PrivateData" not in result.stdout + result.stderr
    )
