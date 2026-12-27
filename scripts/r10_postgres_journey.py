"""Run signed-in commercial HTTP journeys on a disposable Unix-socket PostgreSQL cluster."""
import argparse
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TEMP_PREFIX = "af-r10-pg-"
CHILD = "R10_TEMPORARY_PG_CHILD"
TEMP_ROOT = "R10_TEMPORARY_PG_ROOT"
JOURNEYS = ("handoff", "review", "subscription")
R12 = ("title-scope", "cycle", "cycle-recovery", "response-book", "response-recovery", "success")
R11 = ("coverage", "coverage-runs", "hypothesis", "options", "bid", "exchange", "forecast", "acceptance", "archive")


def validate_socket(url, expected_root):
    """Refuse ambient DSNs before importing the application or running migrations."""
    if not expected_root:
        raise ValueError("A disposable cluster directory is required")
    url = make_url(url)
    root = Path(expected_root)
    if (
        not root.is_absolute()
        or root.is_symlink()
        or root.resolve().parent != Path("/tmp").resolve()
        or not root.name.startswith(TEMP_PREFIX)
        or not root.is_dir()
        or root.stat().st_uid != os.getuid()
        or stat.S_IMODE(root.stat().st_mode) != 0o700
        or url.drivername != "postgresql+pg8000"
        or url.host is not None
        or url.port is not None
        or url.username != "r5_actor"
        or url.password is not None
        or url.database != "postgres"
        or set(url.query) != {"unix_sock"}
        or not isinstance(url.query["unix_sock"], str)
    ):
        raise ValueError("Only the private temporary R10 Unix-socket cluster is allowed")
    sock = Path(url.query["unix_sock"])
    if (
        not sock.is_absolute()
        or sock.name != ".s.PGSQL.55493"
        or sock.parent.resolve() != root.resolve()
        or sock.is_symlink()
        or not sock.is_socket()
    ):
        raise ValueError("The database socket must belong to the disposable cluster")
    return root.resolve()


def team_session(client, engine, label):
    from app.services.commercial_identity import bootstrap_identity
    from sqlalchemy.orm import Session

    password = secrets.token_urlsafe(24)
    members = (
        ("admin", "项目管理员", "sales", "owner"),
        ("editor", "方案负责人", "sa", "editor"),
        ("external", "其他空间", "sales", "owner"),
    )
    headers, ids = {}, {}
    space_id = None
    with Session(engine) as db:
        for role, display_name, persona, permission in members:
            username = f"pg-{label}-{role}"
            joining = role == "editor"
            actor, space = bootstrap_identity(
                db, username=username, password=password, name=display_name, persona=persona,
                role=permission, space_id=space_id if joining else None,
                space_name=None if joining else f"临时空间-{label}-{role}",
            )
            ids[role] = str(actor.id)
            if role == "admin":
                space_id = space.id
                ids["space"] = str(space.id)
            signed = client.post("/api/commercial/auth/login", json={"username": username, "password": password})
            signed.raise_for_status()
            headers[role] = {"Authorization": "Bearer " + signed.json()["access_token"]}

    def request(role, method, path, body=None):
        return client.request(method, path, json=body, headers=headers[role])

    return request, ids


def exercise(selected):
    root = validate_socket(os.environ.get("DATABASE_URL", ""), os.environ.get(TEMP_ROOT))
    from sqlalchemy import text
    from app.db.session import engine, get_db

    validate_socket(engine.url, root)
    with engine.connect() as connection:
        directory = Path(connection.scalar(text("SHOW data_directory"))).resolve()
        if directory != root / "pg" or connection.scalar(text("SHOW listen_addresses")):
            raise RuntimeError("The connected database is not the isolated R10 cluster")
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))

    from app.main import app
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from test_commercial_r10_work import (
        test_independent_reviews_views_and_package_scope,
        test_packages_revision_alert_handoff_and_inbox,
    )
    from test_r10_subscription_worker import test_real_queue_source_cursor_index_and_frozen_revisions

    cases = {
        "handoff": test_packages_revision_alert_handoff_and_inbox,
        "review": test_independent_reviews_views_and_package_scope,
        "subscription": test_real_queue_source_cursor_index_and_frozen_revisions,
    }
    if any(item in R11 for item in selected):
        from test_r11_coverage import (
            test_real_run_window_comparison_filters_old_sensitive_receipts,
            test_subscription_archive_exports_only_current_authorized_operating_configuration,
            test_trial_identifies_changed_documents_rechecks_evidence_and_publishes,
        )
        from test_r11_pursuit import (
            test_277_278_counterevidence_and_buyer_interview, test_279_280_tradeoffs_and_rebuttal_signoff,
            test_281_282_go_gates_and_deadline_sequence, test_283_284_clarification_ranking_and_exchange_floor,
            test_285_286_sealed_forecasts_and_crm_result,
        )
        from test_commercial_r11_delivery import test_acceptance_lot_to_field_lesson
        cases.update({
            "coverage": test_trial_identifies_changed_documents_rechecks_evidence_and_publishes,
            "coverage-runs": test_real_run_window_comparison_filters_old_sensitive_receipts,
            "hypothesis": test_277_278_counterevidence_and_buyer_interview,
            "options": test_279_280_tradeoffs_and_rebuttal_signoff,
            "bid": test_281_282_go_gates_and_deadline_sequence,
            "exchange": test_283_284_clarification_ranking_and_exchange_floor,
            "forecast": test_285_286_sealed_forecasts_and_crm_result,
            "acceptance": test_acceptance_lot_to_field_lesson,
            "archive": test_subscription_archive_exports_only_current_authorized_operating_configuration,
        })
    if "title-scope" in selected:
        from test_r12_title_scope import test_title_exclusion_trial_publication_and_legacy_editor
        cases["title-scope"] = test_title_exclusion_trial_publication_and_legacy_editor
    if "cycle" in selected:
        from test_r12_radar import test_resumable_real_rounds_with_independent_stratified_review
        cases["cycle"] = test_resumable_real_rounds_with_independent_stratified_review
    if "cycle-recovery" in selected:
        from test_r12_radar import test_recover_preallocated_round_without_touching_live_lease_or_losing_terminal_receipt
        cases["cycle-recovery"] = test_recover_preallocated_round_without_touching_live_lease_or_losing_terminal_receipt
    if "response-recovery" in selected:
        from test_commercial_r12_bid import build_workflow, test_withdrawn_knowledge_seals_old_book_and_restarts_from_authorized_package
        cases["response-recovery"] = test_withdrawn_knowledge_seals_old_book_and_restarts_from_authorized_package
    if "response-book" in selected:
        from test_commercial_r12_bid import build_workflow, test_clause_gap_clarification_paragraphs_order_and_signed_bytes
        cases["response-book"] = test_clause_gap_clarification_paragraphs_order_and_signed_bytes
    if "success" in selected:
        from test_commercial_r12_success import journey as customer_success_journey
        cases["success"] = customer_success_journey
    if {"acceptance", "success"}.intersection(selected):
        from contextlib import closing
        from test_commercial_r8_revenue import signed_service_roles
        from test_commercial_service_cases import seed_service_basis
    passed, elapsed = [], {}
    with MonkeyPatch.context() as bindings, TestClient(app) as client:
        # The shared worker journey also needs the same session factory for its simulated restart.
        bindings.setitem(app.dependency_overrides, get_db, get_db)
        for label in selected:
            run = cases[label]
            team = team_session(client, engine, label)
            started = monotonic()
            with MonkeyPatch.context() as patch:
                if label in {"acceptance", "success"}:
                    with closing(signed_service_roles(seed_service_basis(team, engine), engine)) as roles:
                        if label == "success":
                            run(next(roles))
                        else:
                            run(next(roles), team)
                elif label in {"response-book", "response-recovery"}:
                    run(build_workflow(team))
                elif label in {"cycle", "cycle-recovery", "subscription", "coverage-runs"}:
                    run(team, patch)
                else:
                    run(team)
            passed.append(run.__name__)
            elapsed[label] = round(monotonic() - started, 3)
            print(f"PASS {label}: {run.__name__}", file=sys.stderr)
    return {"passed": passed, "elapsed_seconds": elapsed, "migration_revision": revision}


def rehearse(pg_bin, selected):
    from r5_migration_rehearsal import pg_rehearsal

    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX, dir="/tmp") as directory:
        def verify(url, _restore):
            validate_socket(url, directory)
            env = dict(
                os.environ, DATABASE_URL=url.render_as_string(hide_password=False),
                COMMERCIAL_TEAM_MODE="true", WECHAT_AGENT_AUTO_START="false",
                RESEARCH_JOB_WORKER_ENABLED="false", PENDING_ITEM_RECOVERY_ENABLED="false",
                LLM_PROVIDER="mock", STRATEGY_LLM_PROVIDER="mock",
                PYTHONPATH=os.pathsep.join([str(BACKEND), str(BACKEND / "tests")]),
                **{CHILD: "1", TEMP_ROOT: directory},
            )
            completed = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env,
                capture_output=True, text=True, timeout=240,
            )
            if completed.returncode:
                raise RuntimeError("Temporary PostgreSQL migration failed:\n" + completed.stderr[-5000:])
            worker = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), *selected],
                cwd=BACKEND, env=env, check=True, text=True, stdout=subprocess.PIPE, timeout=300,
            )
            result = json.loads(worker.stdout.strip().splitlines()[-1])
            return dict(
                result, db="disposable PostgreSQL", complete=set(selected) in (set(JOURNEYS), set(R11), set(R12)),
                synthetic=True, signed_in_roles=["admin", "editor", "external"] + (["delivery", "service"] if {"success", "acceptance"}.intersection(selected) else []),
            )

        return pg_rehearsal(Path(directory), pg_bin.resolve(), verify)


def main():
    if os.environ.get(CHILD) == "1":
        selected = sys.argv[1:] or list(JOURNEYS)
        if any(label not in JOURNEYS + R11 + R12 for label in selected):
            raise ValueError("Unrecognized temporary-cluster journey")
        print(json.dumps(exercise(selected)))
        return

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--r12", action="store_true", help="Exercise continuous monitoring, response editing, and customer success")
    parser.add_argument("--r11", action="store_true", help="Exercise coverage, pursuit, and delivery milestone workflows")
    parser.add_argument("--journey", action="append", choices=JOURNEYS + R11 + R12, help="Run a subset for diagnosis")
    args = parser.parse_args()
    selected = list(dict.fromkeys(args.journey or (R12 if args.r12 else R11 if args.r11 else JOURNEYS)))
    result = json.dumps(rehearse(args.pg_bin, selected), ensure_ascii=False, indent=2) + "\n"
    if args.receipt:
        args.receipt.write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
