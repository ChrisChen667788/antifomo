"""Database seats bound work across processes. Access is per login, never per shared cache key."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import HTTPException, Response
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.commercial_pdf_job import PdfJob as Job, PdfTicket as Ticket
from app.services.commercial_identity import Principal, utc
from app.services.commercial_pdf_preview import PreviewUnavailable, render_pdf
from app.services.commercial_runtime import digest

CAPACITY = 8
WORKERS = 2
LEASE = timedelta(minutes=4)
TTL = timedelta(minutes=15)
TEMPLATE = "service-pack-word-v1"
BID_DOCUMENTS = {"bid_summary", "bid_technical", "bid_sources"}
_pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="af-pdf")
_running = BoundedSemaphore(WORKERS)


def now():
    return datetime.now(UTC)


def identity(db, actor, oid, pack_id, revision, document):
    if document in BID_DOCUMENTS:
        from app.services.commercial_bid_publication import queue_input
        return queue_input(db, actor, oid, pack_id, revision, document)
    from app.api.commercial_service_pack import export
    from app.services.commercial_business import _opportunity
    sid = _opportunity(db, actor, oid).space_id
    word = export(oid, pack_id, revision, "docx", db, actor, document)
    checksum = word.headers["X-Content-Digest"]
    key = digest([str(sid), str(oid), str(pack_id), revision, document,
                  word.headers["X-Snapshot-Digest"], checksum, TEMPLATE])
    return key, checksum, word.body


def authorize(db, ticket):
    actor = Principal(ticket.actor_id, ticket.session_id)
    key, checksum, body = identity(db, actor, ticket.project_id, ticket.pack_id, ticket.revision, ticket.document)
    if key != ticket.job_key or checksum != ticket.content_digest:
        raise HTTPException(409, "文档依据已变化，请从当前版本重新生成")
    return body


def release(db, job, state, reason=None, body=None):
    job.state, job.reason, job.result = state, reason, body
    job.worker = job.seat = None
    job.until = now() + TTL
    if state != "ready":
        db.execute(update(Ticket).where(Ticket.job_key == job.key, Ticket.final.is_(None))
                   .values(final=state, reason=reason))


def sweep(db):
    for job in db.scalars(select(Job).where(
        Job.state.in_(["running", "ready", "queued"]), Job.until <= now()
    ).with_for_update(skip_locked=True)):
        if job.state == "running" and job.attempt < 3:
            job.state, job.worker, job.until = "queued", None, now() + TTL
        else:
            release(db, job, "expired", "lease_expired")
    db.flush()


def packet(db, ticket, job):
    status = ticket.final or job.state
    before = db.scalar(select(func.count()).select_from(Job).where(
        Job.state == "queued", Job.queued < job.queued,
    )) if status == "queued" else 0
    return dict(request_id=ticket.id, document=ticket.document, revision=ticket.revision,
                content_digest=ticket.content_digest, status=status, attempt=job.attempt,
                position=before+1 if status == "queued" else 0, reason=ticket.reason or job.reason)


def matches(ticket, actor, oid, pack_id):
    return ticket and (ticket.actor_id, ticket.session_id, ticket.project_id, ticket.pack_id) == (
        actor.user_id, actor.session_id, oid, pack_id)


def submit(db, actor, oid, pack_id, cmd):
    key, checksum, _ = identity(db, actor, oid, pack_id, cmd.revision, cmd.document)
    for _ in range(CAPACITY + 1):
        try:
            sweep(db)
            existing = db.get(Ticket, cmd.request_id)
            if existing:
                if not matches(existing, actor, oid, pack_id) or existing.job_key != key:
                    raise HTTPException(409, "请求编号已使用")
                return inspect_ticket(db, actor, oid, pack_id, cmd.request_id, bid=cmd.document in BID_DOCUMENTS)
            job = db.get(Job, key, with_for_update=True)
            if not job or job.state not in {"queued", "running", "ready"}:
                taken = set(db.scalars(select(Job.seat).where(Job.seat.is_not(None))))
                seat = next((i for i in range(CAPACITY) if i not in taken), None)
                if seat is None:
                    raise HTTPException(503, {"code":"commercial_pdf_unavailable", "reason":"queue_full"},
                                        headers={"Retry-After":"3"})
                if job is None:
                    job = Job(key=key, attempt=0)
                    db.add(job)
                job.queued, job.started, job.until = now(), None, now() + TTL
                job.seat, job.worker, job.state, job.reason = seat, None, "queued", None
                db.flush()
            ticket = Ticket(id=cmd.request_id, actor_id=actor.user_id, session_id=actor.session_id,
                            project_id=oid, pack_id=pack_id, revision=cmd.revision, document=cmd.document,
                            job_key=key, content_digest=checksum)
            db.add(ticket)
            db.flush()
            result = packet(db, ticket, job)
            db.commit()
            kick(db.get_bind())
            return result
        except IntegrityError:
            db.rollback()
    raise HTTPException(409, "请按原请求号重试")


def viewers(db, job):
    """Rebuild under each live applicant's authorization. Never persist the source Word."""
    body = None
    for ticket in db.scalars(select(Ticket).where(
        Ticket.job_key == job.key, Ticket.final.is_(None)).with_for_update()):
        try:
            body = authorize(db, ticket)
        except HTTPException:
            ticket.final, ticket.reason = "revoked", "source_changed"
    db.flush()
    return body


def claim(engine):
    for slot in range(WORKERS):
        with Session(engine) as db:
            try:
                sweep(db)
                if db.scalar(select(Job.key).where(Job.worker == slot)):
                    db.commit()
                    continue
                job = db.scalar(select(Job).where(Job.state == "queued").order_by(
                    Job.queued, Job.key).limit(1).with_for_update(skip_locked=True))
                if not job:
                    db.commit()
                    return None
                # SQLite has no FOR UPDATE. Compare and swap before rebuilding the Word.
                token = (job.key, job.attempt+1)
                result = db.execute(update(Job).where(
                    Job.key == job.key, Job.state == "queued", Job.attempt == job.attempt,
                ).values(worker=slot, state="running", started=now(), until=now()+LEASE, attempt=token[1]))
                if result.rowcount != 1:
                    db.rollback()
                    continue
                word = viewers(db, job)
                if word is None:
                    release(db, job, "cancelled")
                db.commit()
                return token, word
            except IntegrityError:
                db.rollback()
    return None


def finish(engine, token, body, failure):
    key, attempt = token
    with Session(engine) as db:
        # Acquire a write lock even on SQLite, then check ticket cancellations and current ACLs.
        bound = (Job.key == key, Job.attempt == attempt, Job.state == "running", Job.until > now())
        if db.execute(update(Job).where(*bound).values(state="running")).rowcount != 1:
            return False
        job = db.get(Job, key)
        if viewers(db, job) is None:
            release(db, job, "cancelled")
        elif utc(job.until) <= now():
            return False
        elif failure:
            release(db, job, "failed", failure)
        elif not body or not body.startswith(b"%PDF-"):
            release(db, job, "failed", "invalid_document")
        else:
            release(db, job, "ready", body=body)
        db.commit()
        return True


def drain(engine):
    while claimed := claim(engine):
        token, word = claimed
        if not word:
            continue
        try:
            pdf = render_pdf(word)
        except PreviewUnavailable as exc:
            finish(engine, token, None, str(exc))
        except Exception:
            finish(engine, token, None, "converter_unavailable")
        else:
            finish(engine, token, pdf, None)


def _worker(engine):
    try:
        drain(engine)
    finally:
        _running.release()


def kick(engine):
    for _ in range(WORKERS):
        if _running.acquire(blocking=False):
            _pool.submit(_worker, engine)


def inspect_ticket(db, actor, oid, pack_id, tid, action="status", *, bid=False):
    sweep(db)
    ticket = db.get(Ticket, tid)
    if not matches(ticket, actor, oid, pack_id) or (ticket.document in BID_DOCUMENTS) != bid:
        raise HTTPException(404, "无对应转换请求")
    job = db.get(Job, ticket.job_key, with_for_update=True)
    if action == "cancel" and not ticket.final:
        ticket.final = "cancelled"
        db.flush()
        if not db.scalar(select(Ticket.id).where(Ticket.job_key == job.key, Ticket.final.is_(None))):
            release(db, job, "cancelled")
    if ticket.final == "revoked":
        raise HTTPException(403, {"code":"commercial_service_pack_source_revoked"})
    if not ticket.final:
        try:
            authorize(db, ticket)
        except HTTPException as exc:
            ticket.final, ticket.reason = "revoked", "source_changed"
            db.commit()
            raise HTTPException(403, {"code":"commercial_service_pack_source_revoked"}) from exc
    result = packet(db, ticket, job)
    if action == "file":
        if result["status"] != "ready" or utc(job.until) <= now() or not job.result:
            db.commit()
            raise HTTPException(410 if ticket.final else 409, "当前没有可取文件")
        result = Response(job.result, media_type="application/pdf", headers={
            "Cache-Control":"private, no-store", "X-Content-Digest":ticket.content_digest,
            "Content-Disposition":f'attachment; filename="{ticket.document}-{pack_id}-r{ticket.revision}.pdf"',
        })
    active = job.state in ("queued", "running")
    db.commit()
    if active:
        kick(db.get_bind())
    return result
