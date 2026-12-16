"""Per-path subprocess. Run inside a verified extracted candidate with Python -IB."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend"), str(ROOT / "backend/tests")]
from r15_handoff_store import digest, reader, require, revision, verify_case

requests = []
STEPS = (
    "claim",
    "check_lot",
    "create_card",
    "independent_review",
    "issue_word_pdf",
    "delivery_accept",
    "service_first_response",
)


def fixture_checks():
    trial = json.loads((ROOT / "scripts/fixtures/r15_pilot_pairs.json").read_text())
    roles = {"sales", "sa", "delivery", "service"}
    require(trial["provenance"] == "synthetic" and set(trial["roles"]) == roles, "wrong_fixture_scope")
    require(
        len(trial["pairs"]) == 12
        and all(
            len(p["variants"]) == 2 and p["deliverable"] == trial["roles"][p["role"]]
            for p in trial["pairs"]
        ),
        "incomplete_trial",
    )
    require(
        {role: sum(p["role"] == role for p in trial["pairs"]) for role in roles} == dict.fromkeys(roles, 3),
        "incomplete_roles",
    )
    return {"version": trial["version"], "role_deliverables": trial["roles"], "pairs": len(trial["pairs"])}


def deny_network(event, args):
    if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
        requests.append(event)
        raise PermissionError("No internet transport is allowed in a handoff rehearsal")


def dependencies():
    require(
        sys.prefix != sys.base_prefix and sys.flags.isolated and sys.flags.dont_write_bytecode,
        "unsafe_python",
    )
    packages = re.findall(
        r"^([a-zA-Z0-9._-]+)==([^\s]+)", (ROOT / "backend/requirements-r15.lock").read_text(), re.MULTILINE
    )
    require(packages and all(metadata.version(k) == v for k, v in packages), "lock_mismatch")
    for name in ("memos", "mem-os", "torch", "sentence-transformers", "transformers"):
        try:
            metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
        raise ValueError("unexpected_optional_dependency")
    return {"python": sys.version.split()[0], "locked_packages": len(packages), "optional_components": []}


def upgrade(path, stage, head, fault=False):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config("alembic.ini")
    require(ScriptDirectory.from_config(cfg).get_current_head() == head, "wrong_migration_head")
    if not fault:
        require(not path.exists(), "nonempty_database")
        command.upgrade(cfg, "head")
        return
    # Stage the next, deliberately broken, revision away from the verified application.
    scripts = stage / "fault-only"
    shutil.copytree(ROOT / "backend/alembic", scripts)
    cfg.set_main_option("script_location", str(scripts))
    (scripts / "versions/interrupted_rehearsal.py").write_text(
        "from alembic import op\nrevision = 'synthetic_interrupted'\n"
        f"down_revision = {head!r}\n"
        "def upgrade():\n"
        "    op.execute('CREATE TABLE failed_candidate_probe (key TEXT)')\n"
        "    raise RuntimeError('injected_interruption')\n"
    )
    try:
        command.upgrade(cfg, "head")
    except RuntimeError as exc:
        require(str(exc) == "injected_interruption", "unexpected_failure")
        return
    raise ValueError("migration_was_not_interrupted")


def read_back(path, previous):
    from types import SimpleNamespace
    from uuid import UUID

    from app.models.decision_studio_entities import KnowledgeSpace
    from app.services.commercial_bid_publication import file
    from app.services.commercial_business import _opportunity
    from app.services.commercial_identity import Principal
    from app.services.commercial_signed_handoff import current_options
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    proof = previous["issued"]
    cmd = SimpleNamespace(
        receipt_id=proof["receipt_id"], document=proof["template"], revision=proof["book_revision"]
    )
    engine = create_engine("sqlite:///" + str(path))
    try:
        with Session(engine) as db:
            space = db.get(KnowledgeSpace, UUID(previous["space_id"]))
            owner = Principal(space.owner_user_id)
            former = Principal(UUID(previous["member_id"]))
            oid = UUID(previous["opportunity_id"])
            bid_id = UUID(proof["bid_id"])
            opp = _opportunity(db, owner, oid, "editor")
            choices = list(current_options(db, owner, opp, bid_id).values())
            require(
                opp.stage == "won"
                and choices
                and all(
                    item["source"]["receipt_id"] == proof["receipt_id"]
                    and item["source"]["book_revision"] == proof["book_revision"]
                    and item["sha256"] == proof["business_sha256"]
                    for item in choices
                ),
                "restored_handoff_drift",
            )
            # A won opportunity cannot submit a second bid. Validate the originals
            # against the authorized handoff instead of weakening the submit gate.
            for ext, key in (("docx", "word_sha256"), ("pdf", "pdf_sha256")):
                params = (oid, bid_id, cmd, ext, False)
                require(
                    digest((path.parent / ("issued." + ext)).read_bytes()) == previous[key],
                    "restored_file_drift",
                )
                try:
                    file(db, owner, *params)
                except HTTPException as exc:
                    require(exc.status_code == 409, "unexpected_closed_bid")
                else:
                    raise ValueError("won_bid_reopened")
                try:
                    file(db, former, *params)
                except HTTPException as exc:
                    require(exc.status_code in (403, 404), "unexpected_acl_error")
                else:
                    raise ValueError("revoked_member_read_file")
    finally:
        engine.dispose()
    return {
        "verified_archived_files": 2,
        "signed_items": len(choices),
        "closed_bid_download_status": 409,
        "revoked_downloads": 0,
        "checked_version": proof["book_revision"],
    }


def run(action, head):
    stage = ROOT.parent
    path = stage / "business.sqlite"
    require(
        os.environ["DATABASE_URL"] == "sqlite:///" + str(path) and stage.name == action,
        "untrusted_destination",
    )
    sys.addaudithook(deny_network)
    env = dependencies()
    env["fixture"] = fixture_checks()
    if action in ("empty", "interruption"):
        upgrade(path, stage, head, action == "interruption")
    if action == "interruption":
        return {"upgraded": False, "reason": "injected_interruption", "must_isolate": True}
    with reader(path) as db:
        require(revision(db) == head, "incorrect_schema")
        require(
            not db.execute("SELECT 1 FROM sqlite_master WHERE name='failed_candidate_probe'").fetchone(),
            "partially_upgraded",
        )
    previous = (
        None if action == "empty" else read_back(path, json.loads((stage / "previous.json").read_text()))
    )
    from r15_handoff_journey import run_case

    artifacts = stage / "issued"
    artifacts.mkdir(mode=0o700)
    before = digest(path.read_bytes())
    result = run_case(path, artifacts, run_id=action)
    require(
        tuple(s["step_id"] for s in result["steps"]) == STEPS
        and all(
            s["result"] == "passed"
            and s["help_count"] == s["manual_repairs"] == 0
            and s["expected_digest"] == s["actual_digest"]
            and len(s["actual_digest"]) == 64
            for s in result["steps"]
        ),
        "incomplete_journey",
    )
    require(
        result["memory_requests"] == result["revoked_downloads"] == len(requests) == 0
        and result["approved_downloads"] >= 2,
        "unexpected_access",
    )
    with reader(path) as db:
        require(revision(db) == head, "post_journey_schema_drift")
        proof = verify_case(db, result)
    for file, expected in (("issued.docx", "word_sha256"), ("issued.pdf", "pdf_sha256")):
        require(digest((artifacts / file).read_bytes()) == result[expected], "published_bytes_mismatch")
    return {
        **result,
        "previous_files": previous,
        "path": action,
        "operator_role": "synthetic_engineering",
        "environment": env,
        "schema_revision": head,
        "issued": proof,
        "database_before": before,
        "network_connects": len(requests),
    }


if __name__ == "__main__":
    report = run(*sys.argv[1:])
    (ROOT.parent / "receipt.json").write_text(json.dumps(report, ensure_ascii=False, default=str))
