import json
import subprocess
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from retention import denied, example, restore, review


def scenario():
    return json.loads(json.dumps(example()))


def ledger(raw):
    return raw["projects"][0]["ledger"]


@pytest.mark.parametrize(
    "change",
    [
        "subject",
        "missing",
        "expired",
        "early",
        "withdrawn",
        "unverified",
        "absent",
        "duplicate",
        "stale",
        "content",
        "hidden_other_ref",
    ],
)
def test_unavailable_never_returns_metadata(change):
    raw = scenario()
    data = ledger(raw)
    entry = data["entries"][0]
    entry["title"] = "never include this"
    match change:
        case "subject":
            raw["subject"] = str(uuid4())
        case "missing":
            raw["grant"] = None
        case "expired":
            raw["grant"]["expires_at"] = raw["as_of"]
        case "early":
            raw["grant"]["valid_from"] = "2027-01-03T00:00:00Z"
        case "withdrawn":
            entry["event"] = {"action": "withdraw"}
        case "unverified":
            data["index_verified"] = False
        case "absent":
            raw["projects"] = []
        case "duplicate":
            data["entries"].append(entry)
        case "stale":
            data["snapshot"] = "0" * 64
        case "content":
            entry["text"] = "new content"
        case "hidden_other_ref":
            data["entries"].append(
                {**entry, "ref": "f" * 64, "event": {"action": "withdraw"}}
            )
    assert review(raw) == denied()
    assert set(denied()) == {"decision", "copy_action", "access_granted", "can_delete"}


@pytest.mark.parametrize("collection", ["rules", "links", "copies", "grant"])
@pytest.mark.parametrize(
    "key",
    ["space_id", "project_id", "document", "ref", "lot", "expected_text", "revision"],
)
def test_cross_scope_or_revision_rejected(collection, key):
    data = scenario()
    item = data["grant"] if collection == "grant" else data[collection][0]
    item["address"][key] = str(uuid4()) if key.endswith("_id") else "f" * 64
    assert review(data) == denied()


def test_dependent_record_on_other_excerpt_is_included():
    data = scenario()
    rows = ledger(data)["entries"]
    rows.append({**rows[0], "ref": "f" * 64})
    alt = {**data["address"], "ref": "f" * 64}
    for kind in ("knowledge", "issue"):
        data["links"].append({"kind": kind, "item_id": str(uuid4()), "address": alt})
    result = review(data)
    assert [e["kind"] for e in result["dependencies"]] == [
        "contract",
        "issue",
        "knowledge",
    ]
    assert not result["can_delete"] and result["admin_queue"][0]["sent"] is False
    assert (
        "policy_conflict" in result["reasons"]
        and result["copies"][0]["action"] == "invalidate"
    )
    rows.append({**rows[0], "ref": "d" * 64, "lot": "private"})
    result = review(data)
    assert "shared_source_review" in result["reasons"] and "private" not in str(result)


def test_policy_intersection_timezone_boundaries_and_expiry():
    data = scenario()
    low, high = data["rules"]
    low["at"] = "2027-01-04T08:00:00+08:00"
    assert "policy_conflict" not in review(data)["reasons"]
    assert review(data)["copies"][0]["action"] == "reauthorize"
    data["as_of"] = "2027-01-03T08:00:00+08:00"
    assert review(data)["copies"][0]["action"] == "invalidate"
    data["as_of"] = high["at"]
    reasons = review(data)["reasons"]
    assert "deadline_reached" in reasons and "minimum_retention" not in reasons
    low["kind"] = "hold"
    del low["at"]
    result = review(data)
    assert {"hold", "policy_conflict"} <= set(result["reasons"])
    data["rules"] = []
    assert "missing_policy" in review(data)["reasons"]
    data["links"] = []
    data["as_of"] = "2027-01-02T00:00:00Z"
    data["rules"] = [high]
    result = review(data)
    assert result["decision"] == "needs_manual_approval" and not result["can_delete"]
    del data["coverage"]["knowledge"]
    assert "incomplete_inventory" in review(data)["reasons"]


@pytest.mark.parametrize("field", ["links", "copies", "rules"])
def test_duplicates_rejected(field):
    data = scenario()
    data[field].append(data[field][0])
    with pytest.raises(ValueError):
        review(data)


def export():
    raw = scenario()
    rows = ledger(raw)["entries"]
    for n, k in enumerate(
        ["notice_span", "notice_attachment", "formal_clause", "formal_proof"]
    ):
        rows.append({**rows[0], "ref": str(n) * 64, "lot": "", "kind": k})
    return {"projects": raw["projects"]}


def test_restore_compares_keys_payload_and_events_without_leaking_titles():
    data = export()
    copy = deepcopy(data)
    rows = ledger(copy)["entries"]
    rows.reverse()
    result = restore(data, copy)
    assert result["matches"] and len(result["counts"]) == 5
    assert all(r == {"expected": 1, "restored": 1} for r in result["counts"].values())
    rows[0]["event"] = {"action": "withdraw"}
    rows[1]["text"] = "private content"
    rows[1]["text_digest"] = sha256(b"private content").hexdigest()
    rows[2]["ref"] = "9" * 64
    result = restore(data, copy)
    assert not result["matches"] and result["changed"] == 2
    assert result["missing"] == result["extra"] == 1
    assert "private" not in str(result)
    rows[1]["text"] = "tampered"
    with pytest.raises(ValueError):
        restore(data, copy)


def test_scopes_and_snapshot_checked():
    data = export()
    copy = deepcopy(data)
    ledger(copy)["snapshot"] = "f" * 64
    result = restore(data, copy)
    assert not result["matches"] and not result["project_metadata_matches"]
    copy["projects"][0]["space_id"] = str(uuid4())
    with pytest.raises(ValueError):
        restore(data, copy)
    with pytest.raises(ValueError):
        restore({"projects": [*data["projects"], *data["projects"]]}, data)


def test_cli_read_only_same_inode_and_fail_closed(tmp_path):
    first = tmp_path / "a"
    second = tmp_path / "b"
    data = export()
    first.write_text(json.dumps(data))
    second.hardlink_to(first)

    def run(*args):
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("retention.py")),
                *args,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert not proc.stderr
        return proc.returncode, json.loads(proc.stdout)

    assert run("restore", first, second)[0] == 2
    third = tmp_path / "c"
    third.write_bytes(first.read_bytes())
    assert run("restore", first, third)[0] == 0
    ledger(data)["entries"].pop()
    third.write_text(json.dumps(data))
    code, report = run("restore", first, third)
    assert code == 1 and report["missing"] == 1
    third.write_text('{"grant": "do not echo", "grant": "secret"}')
    assert run("review", third) == (2, {"error": "invalid_or_out_of_scope"})
    assert first.read_text() == json.dumps(export())


def test_same_ref_in_distinct_projects_cannot_mask_lost_record():
    reference = export()
    alternative = deepcopy(reference["projects"][0])
    alternative["space_id"] = str(uuid4())
    reference["projects"].append(alternative)
    backup = deepcopy(reference)
    data = restore(reference, backup)
    assert data["matches"] and data["counts"]["bid"]["expected"] == 2
    ledger(backup)["entries"].pop(0)
    data = restore(reference, backup)
    assert not data["matches"] and data["counts"]["bid"]["restored"] == 1


def test_document_title_excluded_even_on_success_and_domain_queue_routed():
    data = scenario()
    ledger(data)["entries"][0]["title"] = "hidden title"
    report = review(data)
    assert "hidden title" not in str(report)
    assert report["admin_queue"][0]["space_id"] == data["address"]["space_id"]
    ledger(data)["entries"].append({**ledger(data)["entries"][0], "lot": "another"})
    assert review(data) == denied()


def test_backup_class_drift_without_count_change():
    raw = export()
    backup = deepcopy(raw)
    ledger(backup)["entries"][0]["kind"] = "notice_attachment"
    result = restore(raw, backup)
    assert result["counts"]["bid"] == {"expected": 1, "restored": 0}
    assert result["counts"]["notice_attachment"] == {"expected": 1, "restored": 2}
    assert result["changed"] == 1 and not result["matches"]
