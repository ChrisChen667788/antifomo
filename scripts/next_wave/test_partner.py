import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from partner import audit, binding, exposure, invalid
from partner_example import example, hour, uid


def invitation(raw):
    return raw["view"]["invitations"][raw["invite"]]


def test_migration_blocks_delta_by_project_lot_and_reference():
    raw = example()
    result = exposure(raw)
    assert result["inventory_count"] == 3
    assert result["explicit_candidates"] == 1
    assert [row["lot"] for row in result["exposed"]] == ["A", "B"]
    assert not result["space_inheritance"] and not result["access_granted"]
    raw["acceptance"] = None
    assert len(exposure(raw)["exposed"]) == 3
    raw["allowed"].append(raw["inventory"][2])
    with pytest.raises(ValueError):
        exposure(raw)
    raw = example()
    raw["inventory"][1]["space_id"] = uid(50)
    with pytest.raises(ValueError):
        exposure(raw)
    raw = example()
    raw["view"]["role"] = "partner"
    with pytest.raises(ValueError):
        exposure(raw)


@pytest.mark.parametrize(
    "key",
    [
        "space_id",
        "organization",
        "project",
        "invite",
        "recipient",
        "registration",
        "lot",
        "schema_version",
        "subjects",
    ],
)
def test_legacy_scope_rejected(key):
    raw = example()
    del raw[key]
    with pytest.raises(ValueError):
        audit(raw, "partner")


@pytest.mark.parametrize(
    "bad",
    [
        "late",
        "forward",
        "revoke",
        "agreement",
        "epoch",
        "person",
        "registration",
        "evidence",
        "project",
        "subject",
        "stale",
        "inactive",
        "conflict",
        "paused",
        "wrong_lot",
        "different_scope",
        "revision",
        "expiry",
        "before",
        "transfer",
        "reuse",
        "source",
        "cutoff",
    ],
)
def test_redacted_revocation_and_binding(bad):
    raw = example()
    inv = invitation(raw)
    view = raw["view"]
    member = view["members"][raw["recipient"]]
    match bad:
        case "late":
            raw["as_of"] = inv["until"]
        case "before":
            raw["acceptance"]["at"] = hour(0)
        case "forward":
            raw["acceptance"]["member"] = uid(10)
        case "revoke":
            inv["revoked"] = hour(2)
        case "agreement":
            view["agreements"][uid(10)]["revoked"] = hour(3)
        case "expiry":
            view["agreements"][uid(10)]["until"] = hour(18)
        case "person":
            member["active"] = False
        case "transfer":
            member["role"] = "manager"
        case "reuse":
            member["epoch"] = inv["epoch"] = 2
        case "epoch":
            member["epoch"] += 1
        case "registration":
            raw["acceptance"]["registration"] = "GB:000"
        case "evidence":
            raw["allowed"][0]["document"] = "9" * 64
        case "project":
            inv["project"] = uid(4)
        case "subject":
            raw["subjects"][uid(5)] = "a" * 64
        case "stale":
            view["stale"] = True
        case "inactive":
            inv["active"] = False
        case "conflict":
            inv["conflict"] = True
        case "paused":
            view["paused"] = True
        case "wrong_lot":
            inv["lot"] = "B"
        case "different_scope":
            inv["actions"].remove("supply")
        case "revision":
            inv["reference"] = {**inv["reference"], "revision": 3}
        case "source":
            view["projects"][raw["project"]]["source"] = uid(88)
        case "cutoff":
            inv["cutoff"] = hour(18)
    assert audit(raw, "partner") == invalid()


@pytest.mark.parametrize(
    "change", ["duplicate", "host", "partner", "missing", "name", "unverified"]
)
def test_registered_identity_not_display_name(change):
    raw = example()
    assert binding(raw)["decision"] == "ready"
    host, partner = raw["registry"]
    assert host["name"] == partner["name"]
    match change:
        case "duplicate":
            partner["registration"] = host["registration"]
        case "host":
            host["code"] = uid(89)
        case "partner":
            partner["registration"] = "GB:2222"
        case "missing":
            partner["code"] = "unrelated"
        case "name":
            partner["name"] = "another"
        case "unverified":
            host["verified"] = False
    assert audit(raw, "partner") == invalid()
    assert audit(raw, "host")["decision"] == "registry_review"


def test_template_change_requires_confirmation_and_never_broadens_invitation():
    raw = example()
    assert "price" in audit(raw, "partner")["candidate_actions"]
    raw["template"] = "subcontract"
    raw["events"] = []
    assert audit(raw, "partner") == invalid()
    raw["acceptance"]["binding"] = binding(raw)["binding"]
    assert audit(raw, "partner")["candidate_actions"] == ["read", "report"]
    invitation(raw)["actions"] = ["read", "claim"]
    raw["acceptance"]["binding"] = binding(raw)["binding"]
    result = audit(raw, "partner")
    assert (
        result["candidate_actions"] == ["read"]
        and result["temporary"] == "outside_scope"
    )
    assert not result["applied"] and not result["external_delivery"]


@pytest.mark.parametrize(
    "bad",
    [
        "self",
        "same",
        "alias",
        "revoked",
        "stale",
        "expired",
        "later",
        "outside",
        "binding",
        "changed",
        "late_vote",
    ],
)
def test_temporary_review_requires_two_current_eligible_people(bad):
    raw = example()
    ext = raw["extension"]
    vote = ext["reviews"][0]
    match bad:
        case "self":
            vote["reviewer"] = uid(5)
        case "same":
            vote["reviewer"] = uid(9)
        case "alias":
            raw["subjects"][uid(9)] = raw["subjects"][uid(8)]
        case "revoked":
            raw["view"]["members"][uid(8)]["active"] = False
        case "stale":
            vote["epoch"] = 2
        case "expired":
            raw["as_of"] = hour(20)
        case "later":
            ext["starts"] = hour(19)
        case "outside":
            ext["until"] = hour(22)
        case "binding":
            vote["binding"] = "a" * 64
        case "changed":
            ext["until"] = hour(19)
        case "late_vote":
            vote["at"] = hour(10)
    raw["events"] = []
    assert "price" not in audit(raw, "partner")["candidate_actions"]


def test_dispute_order_receipt_invalidation_and_safe_projection():
    raw = example()
    events = raw["events"]

    def through(n):
        return audit({**raw, "events": events[:n]}, "partner")

    assert through(2)["files"][0]["acknowledged"]
    assert not through(3)["files"][0]["acknowledged"]
    assert through(4)["files"][0]["preview"] == "blocked"
    result = through(6)
    assert result["files"] == [
        {
            "link": uid(14),
            "version": 2,
            "acknowledged": False,
            "frozen": False,
            "preview": "recheck_source",
        }
    ]
    assert result["events"][-1]["outcome"] == "uphold"
    public = json.dumps(result)
    private = json.dumps(audit(raw, "host"))
    for term in [
        "PRIVATE",
        "internal_note",
        "Example",
        "GB:",
        "file_digest",
        uid(1),
        uid(3),
    ]:
        assert term not in public and term not in private
    assert uid(8) not in public and uid(8) in private
    assert "d" * 64 not in public and "d" * 64 in private
    events[-1]["outcome"] = "withdraw"
    assert not through(6)["files"]


@pytest.mark.parametrize(
    "bad",
    [
        "stale",
        "duplicate",
        "digest",
        "actor",
        "before",
        "resolve",
        "self",
        "frozen",
        "version",
        "binding",
        "unselected",
        "replace_withdrawn",
    ],
)
def test_ambiguous_or_replayed_attachment_rejects_whole_packet(bad):
    raw = example()
    events = raw["events"]
    match bad:
        case "stale":
            events.append({**events[1], "id": uid(65), "at": hour(15)})
        case "duplicate":
            events[1]["id"] = events[0]["id"]
        case "digest":
            events[1]["file_digest"] = "9" * 64
        case "actor":
            events[1]["actor"] = uid(8)
        case "before":
            events[0]["at"] = hour(0)
        case "resolve":
            events.pop(4)
        case "self":
            events[-1]["actor"] = uid(9)
        case "frozen":
            events.insert(4, {**events[2], "id": uid(82), "at": hour(9), "version": 3})
        case "version":
            events[2]["version"] = 3
        case "binding":
            events[0]["binding"] = "0" * 64
        case "unselected":
            invitation(raw)["selected"] = False
        case "replace_withdrawn":
            events[-1]["outcome"] = "withdraw"
            events.append({**events[2], "id": uid(80), "at": hour(12), "version": 3})
    assert audit(raw, "partner") == invalid()


def test_withdrawal_during_dispute_is_final():
    raw = example()
    row = deepcopy(raw["events"][2])
    row.update(kind="withdraw", at=hour(9), id=uid(64))
    raw["events"].insert(4, row)
    report = audit(raw, "partner")
    assert report["files"] == [] and len(report["events"]) == 7


def test_cli_never_echoes_input(tmp_path):
    def run(*args):
        proc = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("partner.py")), *args],
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        assert not proc.stderr
        return proc.returncode, json.loads(proc.stdout)

    code, raw = run("example")
    assert code == 0
    path = tmp_path / "case.json"
    path.write_text(json.dumps(raw))
    assert run("audit", "partner", path) == (0, audit(raw, "partner"))
    path.write_text('{"project":"secret","project":"secret2"}')
    assert run("audit", "partner", path) == (2, {"error": "invalid_or_out_of_scope"})


@pytest.mark.parametrize(
    "change", ["event", "text", "revision", "disappeared", "duplicate"]
)
def test_document_revocation_invalidates_live_invitation(change):
    raw = example()
    ledger = raw["current_sources"][0]["ledger"]
    row = ledger["entries"][0]
    match change:
        case "event":
            row["event"] = {"action": "withdraw"}
        case "text":
            row["text"] = "unseen replacement"
        case "revision":
            ledger["snapshot"] = "a" * 64
        case "disappeared":
            raw["current_sources"] = []
        case "duplicate":
            ledger["entries"].append(row)
    assert audit(raw, "partner") == invalid()
    assert exposure(raw)["explicit_candidates"] == 0
