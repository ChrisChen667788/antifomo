"""Reproduce the handoff's authenticated PostgreSQL service-queue benchmark."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="Unpacked Anti-FOMO checkout")
    parser.add_argument(
        "--python",
        type=Path,
        required=True,
        help="Python interpreter in the project venv",
    )
    parser.add_argument(
        "--pg-bin",
        type=Path,
        required=True,
        help="Directory with PostgreSQL 16 server tools",
    )
    parser.add_argument("--output", type=Path, required=True, help="Parent for a new result directory")
    parser.add_argument(
        "--page-size",
        type=int,
        choices=range(1, 101),
        metavar="1..100",
        help="Time one page and verify full cursor traversal",
    )
    return parser.parse_args()


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(command, *, env=None, cwd=None, redactions=()):
    completed = subprocess.run(command, cwd=cwd, env=env, check=False, capture_output=True, text=True)
    if completed.returncode:
        diagnostic = completed.stderr or completed.stdout
        for secret in redactions:
            diagnostic = diagnostic.replace(secret, "[redacted]")
        raise RuntimeError(f"{Path(command[0]).name} exited {completed.returncode}\n{diagnostic[-3500:]}")
    return completed.stdout.strip()


def benchmark(args):
    from datetime import UTC, datetime

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    project = args.project.expanduser().resolve()
    backend = project / "backend"
    pg = args.pg_bin.expanduser().resolve()
    if (
        not (backend / "tests/test_commercial_service_cases.py").is_file()
        or not (backend / "alembic.ini").is_file()
    ):
        raise ValueError("Expected a complete Anti-FOMO project with backend tests and migrations")
    for executable in ["postgres", "pg_ctl", "initdb"]:
        if not os.access(pg / executable, os.X_OK):
            raise ValueError(f"Missing executable in --pg-bin: {executable}")
    pg_version = checked([pg / "postgres", "--version"])
    if not pg_version.split()[-1].startswith("16."):
        raise ValueError("Use PostgreSQL 16.x for this measurement")
    out = args.output.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="service-queue-", dir=out))
    scratch = Path(tempfile.mkdtemp(prefix="antifomo-pg-workload-"))
    stage, restored = scratch / "primary", scratch / "restored"
    key_file = scratch / "init-password"
    db_password, test_password = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    private_values = [db_password, test_password]
    active = None

    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    url = URL.create(
        "postgresql+pg8000",
        username="isolated",
        password=db_password,
        host="127.0.0.1",
        port=port,
        database="postgres",
    )
    db_names = (("bench_a", 1, 1), ("bench_b", 6, 4))
    environment = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONOPTIMIZE": "",
        "COMMERCIAL_TEAM_MODE": "true",
        "WECHAT_AGENT_AUTO_START": "false",
        "COMMERCIAL_MEMORY_CONFIG_PATH": "",
        "PYTHONPATH": os.pathsep.join(map(str, [backend, backend / "tests"])),
        "AF_BENCH_PASSWORD": test_password,
        "AF_BENCH_SCRATCH": str(scratch),
        "AF_BENCH_PAGE_SIZE": str(args.page_size or 0),
    }
    worker = Path(__file__).resolve().with_name("workload.py")

    def start(data):
        nonlocal active
        active = data
        checked(
            [
                pg / "pg_ctl",
                "-D",
                data,
                "-l",
                scratch / "postgres.log",
                "-o",
                f"-h 127.0.0.1 -k '' -p {port}",
                "-w",
                "start",
            ],
            redactions=private_values,
        )

    def stop():
        nonlocal active
        if active is None:
            return
        status = subprocess.run([pg / "pg_ctl", "-D", active, "status"], check=False, capture_output=True)
        if status.returncode == 0:
            checked(
                [pg / "pg_ctl", "-D", active, "-m", "fast", "-w", "stop"],
                redactions=private_values,
            )
        stopped = subprocess.run(
            [pg / "pg_ctl", "-D", active, "status"], check=False, capture_output=True
        ).returncode
        if stopped != 3 or (active / "postmaster.pid").exists():
            raise RuntimeError(f"Temporary cluster did not stop; inspect {active}")
        active = None

    def run_profiles(mode, data):
        for database, deals, revisions in db_names:
            env = {
                **environment,
                "AF_BENCH_DATABASE": database,
                "AF_BENCH_DATA": str(data),
                "DATABASE_URL": url.set(database=database).render_as_string(hide_password=False),
            }
            print(f"{mode} {deals} × {revisions} frozen revisions", flush=True)
            if mode == "measure":
                checked(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    env=env,
                    cwd=backend,
                    redactions=private_values,
                )
            checked(
                [sys.executable, worker, str(deals), str(revisions), mode],
                env=env,
                cwd=scratch,
                redactions=private_values,
            )

    try:
        key_file.touch(mode=0o600)
        key_file.write_text(db_password + "\n")
        checked(
            [
                pg / "initdb",
                "-D",
                stage,
                "-U",
                "isolated",
                "--auth-local=trust",
                "--auth-host=scram-sha-256",
                "--pwfile",
                key_file,
                "--no-locale",
                "-E",
                "UTF8",
            ],
            redactions=private_values,
        )
        key_file.unlink()
        start(stage)
        admin = create_engine(url, isolation_level="AUTOCOMMIT")
        try:
            with admin.connect() as connection:
                path = connection.scalar(text("select current_setting('data_directory')"))
                assert Path(path).resolve() == stage.resolve()
                for name, _, _ in db_names:
                    connection.exec_driver_sql("CREATE DATABASE " + name)
        finally:
            admin.dispose()
        run_profiles("measure", stage)
        stop()
        shutil.copytree(stage, restored)
        start(restored)
        run_profiles("restore", restored)
        stop()
        workloads = []
        for _, deals, revisions in db_names:
            profile = f"{deals}x{revisions}.json"
            item = json.loads((scratch / ("pg-" + profile)).read_text())
            item["verified_after_cold_restore"] = json.loads(
                (scratch / ("restored-" + profile)).read_text()
            )
            workloads.append(item)
        modules = ["commercial_service_cases.py", "commercial_delivery.py"]
        git_head = None
        if (project / ".git").exists() and shutil.which("git"):
            git_head = checked(["git", "-C", project, "rev-parse", "HEAD"])
        result = {
            "completed_at_utc": datetime.now(UTC).isoformat(),
            "source_commit": git_head,
            "service_module_sha256": {name: file_sha(backend / "app/services" / name) for name in modules},
            "postgres": pg_version,
            "python": sys.version.split()[0],
            "method": "120 synthetic cases per database; 12 authenticated HTTP reads per endpoint per concurrency mode; nearest-rank P95 is the largest of 12. Each four-reader wave verifies overlapping SQL intervals on four distinct PostgreSQL backends.",
            "timing": "Elapsed wall time includes local HTTP, authentication and JSON decode. Instrumented SQL excludes pool ping, connection startup and the pg_backend_pid probe.",
            "authorization": "First of the independently approved knowledge entries is revoked after measurement. All four users' next reads of both endpoints recheck order, scope, surviving IDs and counts.",
            "performance_requests": 96,
            "post_withdrawal_requests": 16,
            "post_cold_restore_requests": 16,
            "postgres_stopped": True,
            "workloads": workloads,
            "queue_page_size": args.page_size,
        }
        receipt = output / "postgres-capacity.json"
        with receipt.open("x") as file:
            json.dump(result, file, ensure_ascii=False, indent=2)
            file.write("\n")
        return receipt
    finally:
        key_file.unlink(missing_ok=True)
        stop()
        shutil.rmtree(scratch)
        if not any(output.iterdir()):
            output.rmdir()


def main():
    args = options()
    python = args.python.expanduser().absolute()
    if not os.access(python, os.X_OK):
        raise ValueError("--python must point to the installed backend interpreter")
    # Keep the venv executable path: resolving its symlink would select the base interpreter.
    if Path(sys.executable).absolute() != python or sys.flags.optimize:
        environment = {
            **os.environ,
            "PYTHONOPTIMIZE": "",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        os.execve(
            python,
            [str(python), "-B", str(Path(__file__).resolve()), *sys.argv[1:]],
            environment,
        )

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    print(benchmark(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
