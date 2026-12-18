"""Isolated queue read exercise. Run with backend/.venv311/bin/python."""

import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

from pytest import MonkeyPatch
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2] / "backend"


def exercise(url, patch, sellers=1):
    from app.services.commercial_identity import bootstrap_identity
    from app.models.commercial_business import CommercialAccount, CommercialOpportunity
    from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
    from app.services.commercial_pursuit import KIND
    from r19_sales_fixture import scenario, when
    from test_commercial_r7_radar import capture, ok, restrict, source
    from test_r5_commercial_journey import migrated_team

    with contextmanager(migrated_team)(url, patch) as team:
        req, ids = team
        w = scenario(team)
        w["facts"]()
        first = w["send"]("pool", **{k: v for k, v in w["slot"].items() if k != "assignee"})
        restricted = source(team, "company")
        private = capture(req, restricted, "隔离单位通知", "closed", "合成采购人更新验收流程。")
        sid, uid = UUID(ids["space"]), UUID(ids["admin"])
        own = {w["deal"]["id"]}
        expected = {w["deal"]["id"]: "live"}
        # Replicate the HTTP-created slot to measure reads, not 100 full sales journeys.
        engine = create_engine(url)
        with Session(engine) as db:
            sales = [uid]
            for j in range(1, sellers):
                person, _ = bootstrap_identity(
                    db,
                    username=f"synthetic.rep{j}",
                    name=f"合成销售{j}",
                    password=str(uuid4()),
                    persona="sales",
                    space_id=sid,
                    role="editor",
                )
                sales.append(person.id)
            for i in range(1, 100):
                aid, oid, rid = uuid4(), uuid4(), uuid4()
                key = str(oid)
                kind = expected[key] = "live" if i < 80 else "private" if i < 90 else "expired"
                linked = [private["id"]] if kind == "private" else []
                # Vary live requesters, keeping restricted and expired samples with the original requester.
                author = sales[i % sellers] if kind == "live" else uid
                if author == uid:
                    own.add(key)
                db.add(
                    CommercialAccount(
                        id=aid,
                        space_id=sid,
                        name=f"合成单位{i}",
                        owner_id=author,
                        signal_ids=linked,
                        idempotency_key=key,
                        request_digest=key,
                    )
                )
                db.flush()
                db.add(
                    CommercialOpportunity(
                        id=oid,
                        account_id=aid,
                        space_id=sid,
                        owner_id=author,
                        signal_id=UUID(w["notice"]["id"]),
                        title=f"合成联访{i}",
                        deadline=datetime.now(UTC),
                        next_action="核对记录",
                        idempotency_key=key,
                        request_digest=key,
                    )
                )
                db.flush()
                db.add(
                    WorkRecord(
                        id=rid,
                        space_id=sid,
                        opportunity_id=oid,
                        kind=KIND,
                        object_key=key,
                        revision=1,
                    )
                )
                db.flush()
                offset = {"live": 120, "private": -45, "expired": -360}[kind] + i
                slot = dict(first["slot"], requester=str(author), start=when(offset), end=when(offset + 60))
                db.add(
                    WorkRecordRevision(
                        record_id=rid,
                        actor_id=author,
                        revision=1,
                        request_key=key,
                        request_digest=key,
                        data={"slot": slot, "facts": slot["basis"]},
                    )
                )
            db.commit()
        engine.dispose()
        restrict(req, restricted)
        endpoint = f"/api/commercial/spaces/{sid}/pursuit-requests"
        result = {
            "environment": "temporary SQLite, FastAPI TestClient, sequential GETs, one run alongside other work",
            "seed": {"live": 80, "private_account_source": 10, "expired": 10},
        }
        if sellers > 1:
            result["live_requesters"] = sellers
        count = 0

        def selects(conn, cursor, statement, *args):
            nonlocal count
            count += int(statement.lstrip().upper().startswith("SELECT"))

        event.listen(Engine, "before_cursor_execute", selects)
        try:
            for actor, role in (("admin", "requester"), ("editor", "sa")):
                target = own if actor == "admin" else {k for k, v in expected.items() if v == "live"}
                valid = sum(expected[k] == "live" for k in target)
                seen, pages = [], []
                for number in range(1, 6):
                    count = 0
                    start = perf_counter()
                    page = ok(req(actor, "GET", endpoint + f"?page={number}"))
                    elapsed = round((perf_counter() - start) * 1000, 1)
                    items = page["items"]
                    assert len(items) == min(len(target) - len(seen), 20)
                    for row in items:
                        oid = row["opportunity_id"]
                        kind = expected[oid]
                        assert oid in target and oid not in seen
                        assert (kind == "live") == (len(seen) < valid)
                        assert row["expired"] == (kind == "expired")
                        assert row["stale"] == (kind == "private")
                        assert row["kind"] == ("mine" if actor == "admin" else "pool")
                        seen.append(oid)
                    assert page["more"] == (len(seen) < len(target))
                    pages.append(
                        {
                            "page": number,
                            "rows": len(items),
                            "ms": elapsed,
                            "selects": count,
                        }
                    )
                    if not page["more"]:
                        break
                assert set(seen) == target
                result[role] = {
                    "unique": len(seen),
                    "missing": 0,
                    "duplicates": 0,
                    "unexpected": 0,
                    "pages": pages,
                }
            denied = req("external", "GET", endpoint)
            assert denied.status_code == 403 and "合成联访" not in denied.text
            result["other_space_http"] = denied.status_code
        finally:
            event.remove(Engine, "before_cursor_execute", selects)
        return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
    with TemporaryDirectory() as tmp, MonkeyPatch.context() as patch:
        patch.chdir(tmp)
        url = f"sqlite:///{tmp}/queue.sqlite"
        patch.setenv("DATABASE_URL", f"sqlite:///{tmp}/boot.sqlite")
        patch.setenv("WECHAT_AGENT_AUTO_START", "false")
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        many = "--team" in sys.argv
        report = exercise(url, patch, 10 if many else 1)
    encoded = json.dumps(report, indent=2) + "\n"
    HERE.joinpath("team.json" if many else "capacity.json").write_text(encoded, encoding="utf-8")
    print(encoded)
