"""Offline verification against real, synthetic PDF and UTF-8 files."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import lot_audit as audit
import pytest
from pypdf import PdfReader


@pytest.fixture
def pack(tmp_path):
    d = tmp_path / "sealed"
    audit.example(d)
    return d


def edit(directory, name, action):
    path = directory / (name + ".json")
    raw = json.loads(path.read_text())
    action(raw)
    path.write_text(json.dumps(raw))


def inventory(folder):
    return {
        (p.relative_to(folder), sha256(p.read_bytes()).hexdigest())
        for p in folder.rglob("*")
        if p.is_file()
    }


def test_reopen_pdf_recover_and_minimise(pack):
    sig = inventory(pack)
    source = next((pack / "originals").glob("*.bin"))
    assert "Synthetic bid" in PdfReader(str(source)).pages[0].extract_text()
    report = audit.inspect(pack)
    assert report["decision"] == "freeze" and not report["can_delete"]
    assert report["sample"]["verified"] and report["sample"]["lines"] == [1, 2]
    assert report["restore"]["matches"] and report["restore"]["counts"]["bid"] == {
        "expected": 2,
        "restored": 2,
    }
    assert report["copies"] == {"invalidate": 1} and report["dependencies"] == {
        "contract": 1
    }
    note = report["admin_queue"][0]
    assert not note["sent"] and "policy_conflict" in note["reasons"]
    serial = json.dumps(report)
    assert all(
        token not in serial
        for token in (
            "Synthetic bid",
            "L1",
            "00000000-0000",
            source.stem,
            "Service period",
        )
    )
    assert audit.inspect(pack, 1)["sample"]["checked"] == 1
    assert inventory(pack) == sig


def test_native_board_response_matches_scope(pack):
    def original(d):
        rows = d.pop("rows")
        vol = {
            "parts": [
                {
                    "part": 1,
                    "start": 1,
                    "end": 1,
                    "digest": rows[0]["document"],
                    "readable": True,
                }
            ],
            "lot": "L1",
            "rows": [{**r, "response": {"proofs": ["a"]}} for r in rows],
            "block": False,
            "frozen": False,
        }
        d["board"] = {"basis": d.pop("basis"), "volumes": [vol]}

    edit(pack, "reference", original)
    edit(
        pack,
        "manifest",
        lambda d: (
            d.update(manifest=dict(d)),
            [d.pop(k) for k in list(d) if k != "manifest"],
        ),
    )
    assert audit.inspect(pack)["restore"]["matches"]


@pytest.mark.parametrize(
    "change",
    [
        "scope",
        "revision",
        "address",
        "digest",
        "repeated",
        "missing",
        "proofs",
        "text",
        "duplicate",
        "reordered",
        "otherlot",
        "policy",
        "invalid",
    ],
)
def test_fail_closed(pack, change):
    if change in {
        "scope",
        "revision",
        "address",
        "digest",
        "repeated",
        "missing",
        "proofs",
    }:

        def mutate(d):
            match change:
                case "scope":
                    d["scope"]["lot"] = "Z"
                case "revision":
                    d["scope"]["revision"] = "0" * 64
                case "address":
                    d["citations"][0]["document"] = "0" * 64
                case "digest":
                    d["hashes"][d["citations"][0]["ref"]] = "0" * 64
                case "repeated":
                    d["citations"].append(d["citations"][0])
                case "missing":
                    d["citations"].pop()
                case "proofs":
                    d["impact"]["proof_links"] = 0

        edit(pack, "manifest", mutate)
    elif change == "policy":
        edit(pack, "policy", lambda d: d["reviews"].clear())
    elif change == "invalid":
        (pack / "policy.json").write_text('{"x":1,"x":2}')
    else:

        def mutate_source(d):
            match change:
                case "text":
                    d["rows"][0]["text"] = "Edited"
                case "duplicate":
                    d["rows"].append(d["rows"][0])
                case "reordered":
                    d["rows"].reverse()
                case "otherlot":
                    d["scope"]["lot"] = "Z"

        edit(pack, "reference", mutate_source)
    with pytest.raises(ValueError):
        audit.inspect(pack)


@pytest.mark.parametrize(
    "mode", ["missing", "expired", "different_subject", "wrong_address", "wrong_link"]
)
def test_missing_access_precedes_storage_checks(pack, mode):
    def mutation(d):
        r = d["reviews"][0]
        match mode:
            case "missing":
                r["grant"] = None
            case "expired":
                r["grant"]["expires_at"] = r["as_of"]
            case "different_subject":
                r["grant"]["subject"] = r["address"]["space_id"]
            case "wrong_address":
                r["grant"]["address"]["revision"] = "0" * 64
            case "wrong_link":
                r["links"][0]["address"]["ref"] = "0" * 64

    edit(pack, "policy", mutation)
    (pack / "backup.json").unlink()
    assert audit.inspect(pack) == audit.retention.denied()


@pytest.mark.parametrize("area", ["originals", "replica"])
@pytest.mark.parametrize("suffix", ["txt", "bin"])
@pytest.mark.parametrize("event", ["changed", "symlink", "missing", "hardlink"])
def test_real_storage_damage_blocks_copies(pack, area, suffix, event):
    path = next((pack / area).glob("*." + suffix))
    other = pack / ("originals" if area == "replica" else "replica") / path.name
    path.unlink()
    if event == "symlink":
        path.symlink_to(other)
    if event == "hardlink":
        os.link(other, path)
    if event == "changed":
        path.write_bytes(b"edited")
    report = audit.inspect(pack)
    assert not report["sample"]["verified"] and report["sample"]["failures"]
    assert report["copy_action"] == "invalidate_all"
    assert "file_check_failed" in report["admin_queue"][0]["reasons"]


def test_unrelated_metadata_change_in_backup_detected(pack):
    edit(pack, "backup", lambda d: d["rows"][0].update(status="changed"))
    result = audit.inspect(pack)
    assert result["restore"]["changed"] == 1 and not result["restore"]["matches"]
    assert not result["restore"]["production_modified"]
    assert "backup_mismatch" in result["admin_queue"][0]["reasons"]


def test_never_use_live_tree_as_backup(pack):
    (pack / "replica").rename(pack / "outside")
    (pack / "replica").symlink_to(pack / "originals")
    with pytest.raises(ValueError):
        audit.inspect(pack)


def test_cli_masks_bad_input_and_refuses_existing_folder(pack):
    command = [sys.executable, "-B", str(Path(audit.__file__))]
    before = inventory(pack)
    for args in (["example", str(pack)], ["inspect", str(pack), "--sample", "501"]):
        res = subprocess.run(
            [*command, *args], text=True, capture_output=True, check=False
        )
        assert res.returncode == 2 and json.loads(res.stdout) == {
            "error": "invalid_or_out_of_scope"
        }
        assert not res.stderr
    assert inventory(pack) == before


# Opt-in only. Default CLI tests must never start the application or its workers.
if os.environ.get("AF_RUN_LOT_AUDIT_HTTP") == "1":
    from test_commercial_v3_volumes import (  # noqa: F401
        channel,
        desk,
        part,
        pdf,
        reader,
        team,
    )

    def test_authentic_volume_and_manifest_responses(reader, tmp_path):  # noqa: F811
        data = pdf("Primary offer", "Renewable coverage")
        reader.register([part(data, 1, 2)])
        reader.parse(data)
        reader.send("assign", start=1, end=2, owner=reader.member)
        url = reader.desk.url.replace("/bidroom", "/review-lab/evidence")
        revision = reader.desk.req("admin", "GET", url).json()["lots"][0]["revision"]
        payload = reader.desk.req(
            "admin",
            "POST",
            url,
            {"action": "manifest", "lot": "A", "revision": revision},
        ).json()
        scope = payload["manifest"]["scope"]
        fields = {k: v for k, v in scope.items() if k != "revision"}
        source = {"board": reader.read(), "scope": fields}
        manifest, _ = audit.bind(payload, source)
        assert len(manifest.citations) == 2
        policy = audit.retention.example()
        policy.pop("projects")
        policy["address"] = policy["grant"]["address"] = manifest.citations[
            0
        ].model_dump()
        for key in ["links", "rules", "copies"]:
            for r in policy[key]:
                r["address"] = manifest.citations[1].model_dump()
        for k, v in (
            ("manifest", payload),
            ("reference", source),
            ("backup", source),
            ("policy", {"reviews": [policy]}),
        ):
            (tmp_path / (k + ".json")).write_text(json.dumps(v))
        for sub in ("originals", "replica"):
            f = tmp_path / sub
            f.mkdir()
            (f / (sha256(data).hexdigest() + ".bin")).write_bytes(data)
            for row in reader.rows:
                txt = row["text"].encode()
                (f / (sha256(txt).hexdigest() + ".txt")).write_bytes(txt)
        report = audit.inspect(tmp_path)
        assert report["restore"]["matches"] and report["sample"]["verified"]
