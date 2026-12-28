"""One real isolated package projection, with synthetic test data."""

import os
from hashlib import sha256

import pytest

if (
    os.getenv("AF_KICKOFF_EXPORT_TEST") != "1"
    or os.getenv("AF_ARCHIVE_EXPORT_TEST") != "1"
):
    pytest.skip("requires isolated backend export fixtures", allow_module_level=True)
import test_release_archive_export as original
from kickoff import review
from kickoff_demo import example
from release_archive import seal
from test_r5_commercial_journey import team  # noqa:F401


def test_accept_verified_archive_without_manufacturing_auto_receipt(
    team, monkeypatch, tmp_path  # noqa: F811
):
    observations = {}
    restore = original.restore
    download = original.delivery.download

    def capture(package, view, terms, manifest_digest, expected_snapshot, now):
        frozen, exact = restore(
            package, view, terms, manifest_digest, expected_snapshot, now
        )
        observations.update(
            lot=terms["lot"],
            release={
                "scope": frozen,
                "files": 7,
                "snapshot": seal(frozen),
                "package_digest": sha256(exact).hexdigest(),
                "delivery_allowed": False,
            },
        )
        return frozen, exact

    def bind_project(db, actor, oid, bid_id, cmd):
        observations["project"] = str(oid)
        return download(db, actor, oid, bid_id, cmd)

    monkeypatch.setattr(original, "restore", capture)
    monkeypatch.setattr(original.delivery, "download", bind_project)
    original.test_delivery_rebuilt_from_native_office_files(team, monkeypatch, tmp_path)
    release = observations["release"]
    terms = release["scope"]["terms"]
    _, raw, _ = example("exception")
    raw.update(
        lot=observations["lot"],
        opportunity_id=observations["project"],
        space_id=team[1]["space"],
        snapshot=release["snapshot"],
        exceptions=[],
    )
    for item in raw["prerequisites"] + raw["tasks"]:
        item["section"] = terms["scope"][0]["section"]
    raw["cards"][0]["section"] = terms["acceptance"][0]["section"]
    scope = {
        "space": raw["space_id"],
        "project": raw["opportunity_id"],
        "lot": raw["lot"],
        "expected": release["snapshot"],
    }
    data = review(release, raw, **scope)
    assert (
        data["kickoff_reviewable"]
        and not data["delivery_allowed"]
        and not data["automatic_acceptance"]
    )
    assert data["acceptance"]["cards"][0]["retest_rows"] == [1, 2]
    raw["acceptor_id"] = None
    assert not review(release, raw, **scope)["kickoff_reviewable"]
