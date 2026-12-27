"""Migrate a disposable DB. Use real Word snapshots and deterministic converter barriers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, Lock
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.api.commercial_service_pack import PreviewJob
from app.db.session import configure_sqlite_connection
from app.models.commercial_identity import CommercialCredential
from app.services import commercial_pdf_queue as queue
from app.services.commercial_identity import Principal, authenticate, bootstrap_identity
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def make_pack(basis, number=0):
    call, people, url, data, _ = basis
    base = url.rsplit("/",1)[0] + "/service-packs"
    pack = call("admin", "POST", base, {
        "delivery_id":data["delivery_id"], "delivery_revision":data["delivery_revision"],
        "purpose":"service", "rollback":"恢复演练环境 " + str(number), "idempotency_key":str(uuid4()),
    })
    return base+"/"+pack["id"]


def request_data():
    return {"request_id":str(uuid4()), "revision":1, "document":"operations"}


def test_http_shared_conversion_cancel_failure_retry_late_completion_and_expiry(
    team, service_basis, monkeypatch, tmp_path,
):
    call = service_basis[0]
    req, _ = team
    pack = make_pack(service_basis)
    base = pack+"/pdf-jobs"
    monkeypatch.setattr(queue, "kick", lambda engine: None)
    a, b = request_data(), request_data()
    first = call("admin","POST",base,a,202)
    assert call("admin","POST",base,a,202) == first
    second = call("editor","POST",base,b,202)
    assert first["position"] == second["position"] == 1
    left, right = base+"/"+a["request_id"], base+"/"+b["request_id"]
    assert req("editor","GET",left).status_code == 404
    assert req("editor","GET",right+"/file").status_code == 409
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    event.listen(engine, "connect", configure_sqlite_connection)
    try:
        token, word = queue.claim(engine)
        fallback = req("editor","GET",pack+"/export?document=operations&format=docx&revision=1")
        assert fallback.content == word and fallback.headers["X-Content-Digest"] == first["content_digest"]
        assert call("admin","POST",left+"/cancel")["status"] == "cancelled"
        assert queue.finish(engine, token, None, "converter_timeout")
        assert call("editor","GET",right)["reason"] == "converter_timeout"
        retry = request_data()
        call("editor","POST",base,retry,202)
        new = base+"/"+retry["request_id"]
        second, _ = queue.claim(engine)
        with Session(engine) as db:
            db.get(queue.Job, second[0]).until = queue.now()-timedelta(seconds=1)
            db.commit()
        third, current = queue.claim(engine)
        assert current == word and third[1] == second[1]+1
        assert not queue.finish(engine, second, b"%PDF-OLD", None)
        assert queue.finish(engine, third, b"%PDF-CURRENT", None)
        assert req("editor","GET",new+"/file").content == b"%PDF-CURRENT"
        assert req("admin","GET",left+"/file").status_code == 410
        assert req("editor","GET",right+"/file").status_code == 410
        with Session(engine) as db:
            db.get(queue.Job, third[0]).until = queue.now()-timedelta(seconds=1)
            db.commit()
        assert call("editor","GET",new)["status"] == "expired"
        assert req("editor","GET",new+"/file").status_code == 410
        with Session(engine) as db:
            assert db.get(queue.Job, third[0]).result is None
    finally:
        engine.dispose()


def test_eight_applicants_two_seats_six_waiting(service_basis, monkeypatch, tmp_path):
    sid = UUID(service_basis[1]["space"])
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    event.listen(engine, "connect", configure_sqlite_connection)
    users, packs = [], []
    for i in range(8):
        path = make_pack(service_basis, i)
        packs.append(UUID(path.rsplit("/",1)[1]))
        with Session(engine) as db:
            name, password = "synthetic.r15."+str(i), token_urlsafe(24)
            user,_ = bootstrap_identity(db, username=name,password=password,name="演练"+str(i),space_id=sid,role="editor")
            _, session = authenticate(db, name,password)
            users.append(Principal(user.id,session.id))
    oid = UUID(path.split("/")[4])
    ids = [uuid4() for _ in users]
    monkeypatch.setattr(queue, "kick", lambda engine: None)

    def enqueue(i):
        with Session(engine) as db:
            return queue.submit(db, users[i], oid, packs[i], PreviewJob(
                request_id=ids[i], document="solution", revision=1))

    ready, go, lock = Event(), Event(), Lock()
    active = peak = 0
    times = []
    def converter(body):
        nonlocal active, peak
        assert body.startswith(b"PK")
        with lock:
            active += 1
            peak = max(peak,active)
            if active == 2:
                ready.set()
        assert go.wait(25)
        with lock:
            active -= 1
        return b"%PDF-test"
    monkeypatch.setattr(queue, "render_pdf", converter)
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(enqueue, range(8)))
            assert len(set(r["content_digest"] for r in results)) == 8
            start = perf_counter()
            workers = [pool.submit(queue.drain,engine) for _ in range(2)]
            try:
                assert ready.wait(15)
                with Session(engine) as db:
                    waiting = list(db.scalars(select(queue.Ticket).join(
                        queue.Job,queue.Ticket.job_key==queue.Job.key
                    ).where(queue.Job.state=="queued")))
                    assert len(waiting) == 6
                    cancel, revoke = (ids.index(t.id) for t in waiting[:2])
                    queue.inspect_ticket(db, users[cancel], oid, packs[cancel], ids[cancel],"cancel")
                    db.get(CommercialCredential,users[revoke].user_id).is_active = False
                    db.commit()
            finally:
                go.set()
            for job in workers:
                job.result(timeout=30)
        assert peak == 2
        with Session(engine) as db:
            for ticket in db.scalars(select(queue.Ticket)):
                job = db.get(queue.Job, ticket.job_key)
                status = ticket.final or job.state
                times.append({"status":status,"attempt":job.attempt,
                    "queue_ms":round((job.started-job.queued).total_seconds()*1000,2) if job.started else None,
                    "elapsed_ms":round((job.until-queue.TTL-job.queued).total_seconds()*1000,2)})
                assert (job.result is not None) == (status == "ready")
            assert sorted(t["status"] for t in times) == sorted(["ready"]*6+["revoked","cancelled"])
        if out := os.getenv("R15_QUEUE_OUTPUT"):
            Path(out).write_text(json.dumps({"converter":"controlled barrier, synthetic bytes","peak":peak,
                "batch_ms":round((perf_counter()-start)*1000,2),"tickets":times},indent=2)+"\n")
    finally:
        engine.dispose()


def test_worker_actually_drains_and_rechecks_after_render(team, service_basis, monkeypatch):
    from time import monotonic, sleep
    req, people = team
    call = service_basis[0]
    base = make_pack(service_basis,10)+"/pdf-jobs"
    doc = request_data()
    def generate(word):
        assert word.startswith(b"PK")
        return b"%PDF-job"
    monkeypatch.setattr(queue, "render_pdf", generate)
    path = base+"/"+doc["request_id"]
    call("editor","POST",base,doc,202)
    deadline = monotonic()+15
    while monotonic() < deadline:
        result = call("editor","GET",path)
        if result["status"] not in ("running", "queued"):
            break
        sleep(.1)
    assert result["status"] == "ready"
    assert req("editor","GET",path+"/file").content == b"%PDF-job"
    assert req("admin","GET",path+"/file").status_code == 404
    from fastapi import HTTPException
    def refused(*_):
        raise HTTPException(403)
    monkeypatch.setattr(queue,"authorize",refused)
    assert req("editor","GET",path+"/file").status_code == 403
