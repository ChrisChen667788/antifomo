"""One fresh native business journey, macOS sandbox only. No live systems."""

import argparse
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SANDBOX = Path("/usr/bin/sandbox-exec")
ARTIFACT = "scripts/next_wave/check_offline.py"
FIXTURES = (
    "r15_bid_fixture",
    "r15_handoff_journey",
    "test_commercial_r7_radar",
    "test_r5_commercial_journey",
    "test_commercial_bid_publication",
)
STEPS = (
    "claim",
    "check_lot",
    "create_card",
    "independent_review",
    "issue_word_pdf",
    "delivery_accept",
    "service_first_response",
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def isolate(destination):
    sources = [
        "backend/alembic.ini",
        "scripts/r15_handoff_store.py",
        "scripts/r15_handoff_worker.py",
        ARTIFACT,
    ]
    sources.extend("backend/tests/" + s + ".py" for s in FIXTURES)
    for name in ("app", "alembic"):
        sources.extend(
            str(f.relative_to(ROOT)) for f in (ROOT / "backend" / name).rglob("*.py")
        )
    stamp = sha256()
    for rel in sorted(sources):
        f = ROOT / rel
        check(f.resolve() == f and f.is_file(), "unsafe_source")
        b = f.read_bytes()
        stamp.update(rel.encode() + b"\0" + sha256(b).digest())
        copy = destination / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        with copy.open("xb") as out:
            out.write(b)
    return {"count": len(sources), "sha256": stamp.hexdigest()}


def environment(folder):
    fonts = folder / "fonts"
    fonts.mkdir()
    for face in ("REGULAR", "BOLD"):
        name = f"NOTOSANSHANS-{face}.OTF"
        source = Path.home() / "Library" / "Fonts" / name
        if source.is_file() and not source.is_symlink():
            shutil.copyfile(source, fonts / name)
    binaries = []
    for name in ("pdftotext", "pdffonts", "pdftoppm", "soffice", "fc-match"):
        path = shutil.which(name)
        check(path and Path(path).is_absolute(), "missing_binary_" + name)
        binaries.append(str(Path(path).parent))
    path = os.pathsep.join(
        dict.fromkeys([*binaries, "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    )
    return {
        "AF_OFFLINE_VISIT": "1" if os.environ.get("AF_OFFLINE_VISIT") == "1" else "0",
        "HOME": str(folder),
        "CFFIXED_USER_HOME": str(folder),
        "TMPDIR": str(folder),
        "XDG_CACHE_HOME": str(folder / "cache"),
        "PATH": path,
        "LANG": "en_US.UTF-8",
        "DATABASE_URL": "sqlite:///" + str(folder / "business.sqlite"),
        "COMMERCIAL_TEAM_MODE": "true",
        "COMMERCIAL_MEMORY_CONFIG_PATH": "",
        "COMMERCIAL_LOCAL_MODEL": "",
        "COMMERCIAL_LOCAL_DIGEST": "",
        "AF_R15_REAL_PDF": "1",
        "LLM_PROVIDER": "mock",
        "STRATEGY_LLM_PROVIDER": "mock",
        "OCR_PROVIDER": "mock",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
        "RESEARCH_JOB_WORKER_ENABLED": "false",
        "PENDING_ITEM_RECOVERY_ENABLED": "false",
        "WECHAT_AGENT_AUTO_START": "false",
        "WECHAT_URL_SEARCH_ENABLED": "false",
        "COMMERCIAL_PDF_FONT_DIR": str(fonts) if any(fonts.iterdir()) else "",
    }


def validate(data):
    check(
        data["schema"] == "af-640-offline/1"
        and data["synthetic"] is True
        and data["production_accepted"] is False
        and data["real_model_exit"] is False
        and data["fresh_dependency_install"] is False,
        "wrong_scope",
    )
    check(
        data["sandbox"] == "macOS deny network*"
        and type(data["network_probe_errno"]) is int
        and data["network_probe_errno"] in (errno.EPERM, errno.EACCES)
        and all(
            type(data[k]) is int and data[k] == 0
            for k in (
                "network_connects",
                "provider_attempts",
                "memory_requests",
                "revoked_downloads",
            )
        )
        and data["wechat_enabled"] is False,
        "missing_isolation",
    )
    db = data["database"]
    check(
        db["engine"] == "sqlite"
        and db["integrity"] == "ok"
        and db["read_only_reopen"] is True
        and db["empty_to_head"],
        "invalid_db_receipt",
    )
    check(
        tuple(x["step_id"] for x in data["steps"]) == STEPS
        and all(x["result"] == "passed" for x in data["steps"])
        and tuple(x["operator_role"] for x in data["steps"])
        == ("sales", "sa", "sa", "sales", "sa+sales", "delivery", "service"),
        "incomplete_journey",
    )
    check(
        {"soffice", "pdftotext", "pdffonts", "pdftoppm"} <= set(data["programs"])
        and data["approved_downloads"] == 2
        and len(data["revoked_statuses"]) == 2
        and all(i in (403, 404) for i in data["revoked_statuses"])
        and data["pdf_pages"] > 0
        and data["visible_chinese_word_boxes"] > 0
        and data["signed_source_verified"] is True
        and data["duplicates_blocked"]
        == data["accepted_items"]
        == data["response_count"]
        == 1
        and data["self_approval_denied"] is True
        and data["separate_sources"] is True,
        "missing_controls",
    )


def first_visit(team, lot):
    """Use the real sales session to hand one sourced question to presales."""
    req, ids = team
    oid = lot["deal"]["id"]
    endpoint = "/api/commercial/opportunities/" + oid
    bid_id = lot["url"].rsplit("/", 1)[-1]
    row_id = lot["read"]()["rows"][0]["id"]
    url = endpoint + "/coaching/first-visits"
    query = f"?role=sales&bid_id={bid_id}&row_id={row_id}"

    def call(actor, method, path, body=None):
        answer = req(actor, method, path, body)
        check(
            answer.status_code in (200, 201),
            "first_visit_" + method.lower() + "_" + str(answer.status_code),
        )
        return answer.json()

    guide = call("admin", "GET", url + query)
    check(guide["questions"] and not guide["items"], "visit_guide_missing")
    cmd = {
        "bid_id": bid_id,
        "row_id": row_id,
        "bid_revision": guide["revision"],
        "role": "sales",
        "working_note": "隔离首访记录",
        "question": guide["questions"][0],
        "next_action": "复核审计报告覆盖范围",
        "due_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        "owner_id": ids["editor"],
        "idempotency_key": "offline-first-visit",
    }
    saved = call("admin", "POST", url, cmd)
    check(saved == call("admin", "POST", url, cmd), "first_visit_retry")
    pin = saved["data"]["bid_context_ref"]
    linked = call("admin", "GET", url + query)["items"]
    tasks = call("editor", "GET", endpoint + "/assignments")["items"]
    assigned = [t for t in tasks if t["origin_key"] == "first-visit:" + saved["id"]]
    check(
        len(linked) == len(assigned) == 1
        and linked[0]["id"] == saved["id"]
        and pin["row_id"] == row_id
        and pin["id"] == bid_id
        and pin["revision"] == guide["revision"]
        and assigned[0]["owner_id"] == ids["editor"]
        and assigned[0]["id"] == saved["data"]["assignment_id"],
        "first_visit_assignment",
    )
    return {
        "operator": "sales",
        "assignee": "sa",
        "same_project": True,
        "source_pinned": True,
        "visit_count": len(linked),
        "assignment_count": len(assigned),
        "retry_equal": True,
    }


def validate_visit(data):
    check(
        data.get("first_visit")
        == {
            "operator": "sales",
            "assignee": "sa",
            "same_project": True,
            "source_pinned": True,
            "visit_count": 1,
            "assignment_count": 1,
            "retry_equal": True,
        },
        "first_visit_incomplete",
    )


def worker():
    folder = ROOT.parent
    database = folder / "business.sqlite"
    check(
        sys.flags.isolated and sys.flags.dont_write_bytecode and __debug__,
        "isolated_interpreter_required",
    )
    check(
        folder.name.startswith("af640-")
        and ROOT.name == "candidate"
        and not database.exists()
        and os.environ.get("DATABASE_URL") == "sqlite:///" + str(database)
        and Path.cwd() == ROOT / "backend"
        and os.environ.get("HOME") == str(folder),
        "unsafe_workspace",
    )
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        denied = sock.connect_ex(("127.0.0.1", 1))
    check(denied in (errno.EPERM, errno.EACCES), "network_not_denied")
    connections = []
    programs = []

    def audit(event, args):
        if event == "subprocess.Popen":
            program = Path(args[0]).name
            check(
                program in ("pdftotext", "pdffonts", "pdftoppm", "soffice", "fc-match"),
                "unexpected_subprocess",
            )
            programs.append(program)
        if event == "socket.connect" and args[0].family in (
            socket.AF_INET,
            socket.AF_INET6,
        ):
            connections.append(event)
            raise PermissionError("external_connection")

    sys.addaudithook(audit)
    sys.path[:0] = [str(ROOT / p) for p in ("scripts", "backend", "backend/tests")]
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from r15_handoff_store import reader, revision, verify_case
    from r15_handoff_worker import upgrade

    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    check(head, "no_migration_head")
    upgrade(database, folder, head)
    from app.core.config import get_settings
    from app.services.llm_provider_router import LLMProviderRouter
    from app.services.mock_llm_provider import MockLLMService

    settings = get_settings()
    check(
        settings.commercial_team_mode
        and settings.database_url == os.environ["DATABASE_URL"]
        and settings.llm_provider == settings.strategy_llm_provider == "mock"
        and not any(
            (
                settings.commercial_local_model,
                settings.commercial_memory_config_path,
                settings.wechat_agent_auto_start,
                settings.wechat_url_search_enabled,
                settings.pending_item_recovery_enabled,
                settings.research_job_worker_enabled,
            )
        ),
        "unsafe_settings",
    )
    import r15_handoff_journey as handoff

    receipt = {}
    offers = handoff.offers

    def with_visit(team, *args, **kwargs):
        lots = offers(team, *args, **kwargs)
        receipt["first_visit"] = first_visit(team, lots[0])
        return lots

    include_visit = os.environ.get("AF_OFFLINE_VISIT") == "1"
    visit_scope = (
        patch.object(handoff, "offers", with_visit) if include_visit else nullcontext()
    )

    out = folder / "issued"
    out.mkdir()
    with (
        visit_scope,
        patch.object(
            LLMProviderRouter, "build", side_effect=RuntimeError("models disabled")
        ) as provider,
        patch.object(
            MockLLMService, "run_prompt", side_effect=RuntimeError("mock disabled")
        ) as mock,
        patch.object(
            MockLLMService,
            "run_prompt_result",
            side_effect=RuntimeError("mock disabled"),
        ) as mock_result,
    ):
        result = handoff.run_case(database, out, run_id="empty")
        if include_visit:
            validate_visit(receipt)
        calls = provider.call_count + mock.call_count + mock_result.call_count
    with reader(database) as db:
        check(
            revision(db) == head
            and db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
            "invalid_database",
        )
        proof = verify_case(db, result)
    check(
        calls
        == len(connections)
        == result["memory_requests"]
        == result["revoked_downloads"]
        == 0,
        "unexpected_activity",
    )
    check(
        result["approved_downloads"] == 2
        and proof["book_revision"] == result["issued_version"],
        "issue_mismatch",
    )
    steps = result["steps"]
    check(tuple(x["step_id"] for x in steps) == STEPS, "journey_order")
    register = []
    for s in steps:
        check(
            s["actual_digest"] == s["expected_digest"]
            and len(s["actual_digest"]) == 64
            and s["help_count"] == s["manual_repairs"] == 0
            and s["result"] == "passed",
            "verification_failure",
        )
        register.append(
            {k: s[k] for k in ("step_id", "operator_role", "result", "elapsed_ms")}
        )
    for fmt, key in (("docx", "word_sha256"), ("pdf", "pdf_sha256")):
        check(
            sha256((out / ("issued." + fmt)).read_bytes()).hexdigest() == result[key],
            "publication_changed",
        )
    info = {
        **receipt,
        "schema": "af-640-offline/1",
        "captured_utc": datetime.now(UTC).isoformat(),
        "synthetic": True,
        "programs": sorted(set(programs)),
        "sandbox": "macOS deny network*",
        "network_probe_errno": denied,
        "network_connects": len(connections),
        "provider_attempts": calls,
        "memory_requests": result["memory_requests"],
        "wechat_enabled": False,
        "database": {
            "engine": "sqlite",
            "empty_to_head": head,
            "read_only_reopen": True,
            "integrity": "ok",
        },
        "steps": register,
        "duplicates_blocked": steps[0]["duplicates_blocked"],
        "separate_sources": steps[1]["separate_sources"],
        "self_approval_denied": steps[3]["self_approval_denied"],
        "accepted_items": steps[5]["accepted_items"],
        "response_count": steps[6]["response_count"],
        "approved_downloads": result["approved_downloads"],
        "revoked_downloads": result["revoked_downloads"],
        "revoked_statuses": steps[4]["revoked_statuses"],
        "pdf_pages": steps[4]["pages"],
        "visible_chinese_word_boxes": steps[4]["visible_chinese_word_boxes"],
        "signed_source_verified": steps[-1]["signed_source_verified"],
        "fresh_dependency_install": False,
        "real_model_exit": False,
        "production_accepted": False,
    }
    with (folder / "receipt.json").open("x") as fp:
        json.dump(info, fp, ensure_ascii=False, indent=2)


def execute():
    check(sys.platform == "darwin" and SANDBOX.is_file(), "requires_macos_sandbox")
    base = Path(os.getenv("AF_OFFLINE_TMP", "/private/tmp")).resolve(strict=True)
    check(
        base.is_dir()
        and not any(c in str(base) for c in ('"', chr(92), chr(10), chr(13))),
        "invalid_offline_root",
    )
    # Large cold imports on removable media can exceed five minutes. Keep individual
    # business timeouts untouched and bound the overall worker separately.
    timeout = int(os.environ.get("AF_OFFLINE_TIMEOUT", "300"))
    check(300 <= timeout <= 1800, "invalid_offline_timeout")
    with TemporaryDirectory(prefix="af640-", dir=base) as tmp:
        folder = Path(tmp).resolve()
        candidate = folder / "candidate"
        source = isolate(candidate)
        policy = f'(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath "{folder}") (literal "/dev/null"))'
        run = subprocess.run(
            [
                str(SANDBOX),
                "-p",
                policy,
                sys.executable,
                "-I",
                "-B",
                str(candidate / ARTIFACT),
                "--worker",
            ],
            cwd=candidate / "backend",
            env=environment(folder),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if run.returncode:
            # Never echo application logs or synthetic authentication data.
            raise ValueError("isolated_run_failed")
        data = json.loads((folder / "receipt.json").read_text())
        validate(data)
        if os.environ.get("AF_OFFLINE_VISIT") == "1":
            validate_visit(data)
        return {**data, "source": source}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker()
        return
    if args.output and args.output.exists():
        parser.error("output exists")
    data = execute()
    if args.output:
        with args.output.open("x") as fp:
            json.dump(data, fp, ensure_ascii=False, indent=2)
    else:
        print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
