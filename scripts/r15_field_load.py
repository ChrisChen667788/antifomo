"""Run the isolated four-account, five-endpoint rehearsal and restore in a disposable workspace."""

import json
import os
import resource
import secrets
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import UUID, uuid4
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
from r6_target_load_receipt import summarize


def clock():
    return datetime.now(UTC).isoformat()


def digest(value):
    return sha256(value).hexdigest()


def build():
    files = [
        *sorted((BACKEND / "app").rglob("*.py")),
        *sorted((BACKEND / "alembic/versions").glob("*.py")),
        Path(__file__),
        ROOT / "scripts/r6_target_load_receipt.py",
    ]
    return digest(
        b"".join(str(p.relative_to(ROOT)).encode() + sha256(p.read_bytes()).digest() for p in files)
    )


def collect(directory, destination, *, pg_bin=None):
    """Keep the SQLite restore drill intact and optionally run the identical waves on an isolated PG socket."""
    if pg_bin:
        from r5_migration_rehearsal import pg_rehearsal

        with TemporaryDirectory(prefix="af166-", dir="/tmp") as tmp:
            return pg_rehearsal(
                Path(tmp), pg_bin.resolve(),
                lambda url, _: _collect(directory, destination, str(url)),
            )
    return _collect(directory, destination)


def _collect(directory, destination, private_pg=None):
    import pytest
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, delete, event
    from sqlalchemy.orm import Session
    from test_commercial_bid_publication import conversion, finalize, offers
    from test_commercial_memory_role_workflows import review_procedure
    from test_commercial_r7_radar import ok
    from test_commercial_service_cases import seed_service_basis
    from test_r5_commercial_journey import migrated_team
    from test_r12_radar import db_factory

    from app.db.session import configure_sqlite_connection, get_db
    from app.main import app
    from app.models.commercial_memory_entities import CommercialMemoryReceipt
    from app.models.decision_studio_entities import KnowledgeSpaceMembership
    from app.services import commercial_capacity_rehearsal as bench
    from app.services.commercial_identity import bootstrap_identity

    live = directory / "live.sqlite"
    with (
        pytest.MonkeyPatch.context() as patch,
        closing(migrated_team(private_pg or "sqlite:///" + str(live), patch)) as source,
    ):
        team = next(source)
        api, ids = team
        sid = ids["space"]
        base = "/api/commercial/spaces/" + sid
        factory = db_factory()
        call, _, path, inp, _ = seed_service_basis(team, factory.kw["bind"])
        case = call("editor", "POST", path, inp)["id"]
        book, _ = offers(team, 2)
        issued = finalize(book)
        command, state = conversion(book, issued, "bid_technical")
        export = book["url"] + "/formats/issued/"
        files = {ext: api("editor", "POST", export + ext, command).content for ext in ("docx", "pdf")}
        checks = {ext: state[ext + "_sha256"] for ext in files}
        assert checks == {k: digest(v) for k, v in files.items()}
        scope = "?project_id=" + book["deal"]["id"]
        mem = base + "/memories"
        notice = book["notice"]
        entry = {
            "content": "适用岗位：售前\n适用情形：核实授权审计报告\n停止或转人工的条件：缺少客户授权。\n办理步骤：核实授权后检查审计报告。\n交给下一岗的产物：审计报告和授权范围。",
            "idempotency_key": "local-experience",
            "audience": "project",
            "kind": "procedure",
            "source_refs": [
                {
                    "resource_type": "evidence",
                    "resource_id": notice["revision_id"],
                    "revision": notice["version"],
                    "content_digest": notice["content_sha256"],
                }
            ],
        }
        card = ok(api("admin", "POST", mem + "/candidates" + scope, entry))
        review_procedure(api, "admin", "editor", mem + "/" + card["id"], card, scope)
        unknown = ok(
            api(
                "admin",
                "POST",
                mem + "/candidates" + scope,
                dict(entry, destination="memos", idempotency_key="unknown"),
            )
        )
        with factory() as db:
            db.add(
                CommercialMemoryReceipt(
                    id=uuid4(),
                    memory_id=UUID(unknown["id"]),
                    provider="memos",
                    operation_key="pending-private",
                    binding_key="disconnected",
                    status="unknown",
                    remote_ids=[],
                )
            )
            db.commit()
        actors = ["admin", "editor", "delivery", "service"]
        auth = {}
        with TestClient(app) as client:
            for alias in actors[2:]:
                password = secrets.token_urlsafe(24)
                with factory() as db:
                    user, _ = bootstrap_identity(
                        db,
                        username="test." + alias,
                        password=password,
                        name=alias,
                        space_id=UUID(sid),
                        role="editor",
                        persona=alias,
                    )
                    ids[alias] = str(user.id)
                token = ok(
                    client.post(
                        "/api/commercial/auth/login",
                        json={"username": "test." + alias, "password": password},
                    )
                )["access_token"]
                auth[alias] = {"Authorization": "Bearer " + token}

            def request(user, method, path, data=None):
                if user not in auth:
                    return api(user, method, path, data)
                return client.request(method, path, headers=auth[user], json=data)

            def read(user, endpoint):
                if endpoint == "batch":
                    if os.environ.get("AF_R15_SPLIT") == "1":
                        responses = {ext: request(user, "POST", export + ext, command) for ext in files}
                        return max(r.status_code for r in responses.values()), all(
                            digest(r.content) == checks[k] for k, r in responses.items()
                        )
                    response = request(user, "POST", export + "zip", command)
                    if response.status_code != 200 or digest(response.content) != state["zip_sha256"]:
                        return response.status_code, False
                    with ZipFile(BytesIO(response.content)) as archive:
                        valid = len(archive.namelist()) == 2 and all(
                            digest(archive.read("issued." + k)) == checks[k] for k in files
                        )
                    return response.status_code, valid
                if endpoint == "search":
                    r = request(
                        user,
                        "POST",
                        mem + "/recall" + scope,
                        {"query": "核实授权审计报告", "use_providers": False},
                    )
                    return r.status_code, r.is_success and [item["id"] for item in r.json()["items"]] == [
                        card["id"]
                    ]
                r = request(user, "GET", base + "/" + endpoint)
                if not r.is_success:
                    return r.status_code, False
                data = r.json()
                if endpoint == "service-cases":
                    return r.status_code, [x["id"] for x in data["items"]] == [case]
                return r.status_code, data["service"]["cases"] == 1 and data["window_days"] == 90

            for actor in actors:
                for endpoint in ("service-cases", "quality", "search", "batch"):
                    res = read(actor, endpoint)
                    assert res == (200, True), (actor, endpoint, res)
            meta = dict(
                deployment_id="isolated-postgres-asgi" if private_pg else "isolated-sqlite-asgi",
                space_id=sid,
                pilot_id=str(uuid4()),
                environment="rehearsal",
                build_digest=build(),
            )
            registration = dict(
                **meta,
                batch_path="split" if os.environ.get("AF_R15_SPLIT") == "1" else "bundle",
                requested_concurrency=4,
                readers=actors,
                batch_files=2,
                requests_per_endpoint=20,
                budget_p95_ms=500,
                attachment_bytes=sum(len(v) for v in files.values()),
                rto_s=60,
                rpo_s=30,
                registered_at=clock(),
                until=(datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
            )
            out = {"scope": registration, "rounds": []}
            destination.mkdir(exist_ok=True, parents=True)

            def write(name, data):
                with (destination / name).open("x") as dest:
                    json.dump(data, dest, ensure_ascii=False, indent=2)

            write("registration.json", registration)
            print("scope frozen", flush=True)

            def measure(index):
                user = actors[index]
                part = (
                    endpoint
                    if endpoint != "mixed"
                    else ("service-cases", "quality", "search")[(index + batch) % 3]
                )
                barrier.wait(timeout=15)
                start = clock()
                status, valid = read(user, part)
                return dict(
                    endpoint=endpoint,
                    operation=part,
                    reader=user,
                    started_at=start,
                    finished_at=clock(),
                    request_id=str(uuid4()),
                    status_code=status,
                    scope_and_content_verified=valid,
                    file_count=2 if part == "batch" else 0,
                )

            def cpu():
                use = resource.getrusage(resource.RUSAGE_SELF)
                return use.ru_utime + use.ru_stime

            with ThreadPoolExecutor(4) as pool:
                for iteration in range(3):
                    observations = []
                    started = cpu()
                    for endpoint in bench.ENDPOINTS:
                        for batch in range(5):
                            barrier = Barrier(4)
                            observations.extend(pool.map(measure, range(4)))
                    run = dict(
                        **meta,
                        run_id=str(uuid4()),
                        observations=observations,
                        cpu_seconds=round(cpu() - started, 3),
                        rss_peak_mb=round(
                            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                            / (1024**2 if sys.platform == "darwin" else 1024),
                            1,
                        ),
                    )
                    out["rounds"].append(run)
                    legacy = summarize(
                        registration,
                        dict(
                            **meta,
                            observations=[r for r in observations if r["endpoint"] in bench.ENDPOINTS[:2]],
                        ),
                        "synthetic",
                    )
                    write(f"core-{iteration + 1}.json", legacy)
                    print(iteration + 1, legacy["p95_ms"], legacy["unexpected_failures"], flush=True)
            actor = ids["service"]

            def revoke(db):
                result = db.execute(
                    delete(KnowledgeSpaceMembership).where(
                        KnowledgeSpaceMembership.space_id == UUID(sid),
                        KnowledgeSpaceMembership.member_id == actor,
                    )
                )
                assert result.rowcount == 1
                db.commit()

            if private_pg:
                # Check cross-space denials separately. They must not lower measured latency.
                def denies(user):
                    checks = {key: read(user, key)[0] for key in ("service-cases", "quality", "search", "batch")}
                    checks.update({ext: request(user, "POST", export + ext, command).status_code for ext in files})
                    return checks

                with factory() as db:
                    revoke(db)
                out["access"] = {
                    "other_space": denies("external"),
                    "after_revocation": denies("service"),
                    "editor_after_revocation": {
                        key: read("editor", key) == (200, True)
                        for key in ("service-cases", "quality", "search", "batch")
                    },
                }
                if build() != registration["build_digest"]:
                    raise ValueError("source changed during trial")
                return out

            backup = directory / "copy.sqlite"
            restored = directory / "restored.sqlite"
            with closing(sqlite3.connect(live)) as origin, closing(sqlite3.connect(backup)) as copy:
                origin.backup(copy)
            for ext, value in files.items():
                (directory / ext).write_bytes(value)
            at = clock()
            with factory() as db:
                revoke(db)
            start = clock()
            assert all(
                request("service", "POST", export + ext, command).status_code in [403, 404] for ext in files
            )
            manifest = dict(
                space_id=sid, member=actor, at=at, backup=digest(backup.read_bytes()), files=checks
            )
            with factory() as db:
                assert (
                    not db.query(KnowledgeSpaceMembership)
                    .filter_by(space_id=UUID(sid), member_id=actor)
                    .count()
                )
            (directory / "acl-delta.json").write_text(json.dumps(manifest))
            from app.services.commercial_capacity_rehearsal import validate_restore

            try:
                validate_restore(manifest, None)
            except ValueError:
                blocked = True
            else:
                blocked = False
            validate_restore(
                json.loads((directory / "acl-delta.json").read_text()),
                dict(
                    space_id=sid,
                    member=actor,
                    at=at,
                    backup=digest(backup.read_bytes()),
                    files={ext: digest((directory / ext).read_bytes()) for ext in files},
                ),
            )
            with closing(sqlite3.connect(backup)) as origin, closing(sqlite3.connect(restored)) as copy:
                origin.backup(copy)
            mirror = create_engine("sqlite:///" + str(restored), connect_args={"check_same_thread": False})
            event.listen(mirror, "connect", configure_sqlite_connection)

            def restored_db():
                with Session(mirror) as db:
                    yield db

            attempts = []

            def forbidden(*args, **kwargs):
                attempts.append(1)
                raise AssertionError("unexpected provider request")

            from app.services.commercial_memory_transport import MemoryHTTPTransport

            patch.setattr(MemoryHTTPTransport, "__call__", forbidden)
            try:
                with Session(mirror) as db:
                    revoke(db)
                patch.setitem(app.dependency_overrides, get_db, restored_db)
                granted = {ext: request("editor", "POST", export + ext, command) for ext in files}
                denied = [request("service", "POST", export + ext, command) for ext in files]
                assert read("editor", "batch") == (200, True)
                assert request("service", "POST", export + "zip", command).status_code in (403, 404)
                proof = ok(request("admin", "POST", book["url"] + "/formats/inspect", command))
                with Session(mirror) as db:
                    pending = (
                        db.query(CommercialMemoryReceipt)
                        .filter_by(status="unknown", operation_key="pending-private")
                        .count()
                    )
                out["recovery"] = dict(
                    **meta,
                    backup_at=at,
                    last_consistent_at=at,
                    started_at=start,
                    verified_at=clock(),
                    acl_applied=all(r.status_code in (403, 404) for r in denied),
                    no_manifest_blocked=blocked,
                    digests_match=all(digest(r.content) == checks[k] for k, r in granted.items()),
                    revision_match=proof["manifest_sha256"] == state["manifest_sha256"],
                    readable=sum(r.is_success for r in granted.values()),
                    revoked_visible=sum(r.is_success for r in denied),
                    pending=pending,
                    resends=len(attempts),
                    file_sha256=checks,
                )
            finally:
                mirror.dispose()
            result = bench.evaluate(out)
            write("observations.json", out)
            write("summary.json", result)
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="r15-short-") as wd:
        os.environ.update(
            DATABASE_URL="sqlite:///" + wd + "/startup.db",
            WECHAT_AGENT_AUTO_START="false",
            COMMERCIAL_MEMORY_CONFIG_PATH="",
            RESEARCH_JOB_WORKER_ENABLED="false",
            PENDING_ITEM_RECOVERY_ENABLED="false",
            LANGCHAIN_TRACING_V2="false",
            LANGSMITH_TRACING="false",
        )
        collect(Path(wd), Path(sys.argv[1]))
