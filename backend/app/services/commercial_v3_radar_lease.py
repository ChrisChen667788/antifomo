"""Independent budgets for FTS and TED, shared by workers across team spaces.

A concurrent caller receives the current lease, never a different workspace's results.
No database transaction is held while the provider is being read.
"""

from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.commercial_v3_radar import ProviderLease
from app.services import commercial_bidroom_fts as fts
from app.services import commercial_channels_uk as uk
from app.services.commercial_identity import utc
from app.services.commercial_runtime import digest

PROVIDER = "find-a-tender-process"


def describe(db, actor, now, *, provider=PROVIDER):
    row = db.get(ProviderLease, provider, populate_existing=True)
    if not row or utc(row.until) <= now or row.state == "idle":
        return None
    return {
        "reason": row.state,
        "until": utc(row.until).isoformat(),
        "owner": "self" if digest(str(actor.user_id)) == row.holder_hash else "other",
    }


def reserve(db, actor, ocid, now, *, provider=PROVIDER):
    generation = str(uuid4())
    values = {
        "generation": generation,
        "scope_hash": digest(ocid),
        "holder_hash": digest(str(actor.user_id)),
        "until": now + timedelta(seconds=90),
        "state": "running",
    }
    with Session(db.get_bind()) as independent:
        for _ in range(3):
            changed = independent.execute(
                update(ProviderLease)
                .where(ProviderLease.provider == provider, ProviderLease.until <= now)
                .values(**values)
            )
            if changed.rowcount == 1:
                independent.commit()
                return generation
            snapshot = describe(independent, actor, now, provider=provider)
            if snapshot:
                snapshot["same_scope"] = independent.get(
                    ProviderLease, provider
                ).scope_hash == digest(ocid)
                raise HTTPException(
                    429,
                    {
                        "code": "fts_limited"
                        if provider == PROVIDER
                        else "ted_limited",
                        **snapshot,
                    },
                )
            try:
                independent.add(ProviderLease(provider=provider, **values))
                independent.commit()
                return generation
            except IntegrityError:
                independent.rollback()
    raise HTTPException(
        409, {"code": "fts_busy" if provider == PROVIDER else "ted_busy"}
    )


def release(db, generation, now, retry=None, *, provider=PROVIDER):
    with Session(db.get_bind()) as independent:
        independent.execute(
            update(ProviderLease)
            .where(
                ProviderLease.provider == provider,
                ProviderLease.generation == generation,
            )
            .values(state="limited" if retry else "idle", until=retry or now)
        )
        independent.commit()


def read(db, actor, ocid, now):
    generation = reserve(db, actor, ocid, now)
    retry = None
    try:
        return uk.read_process(ocid)
    except HTTPError as exc:
        if exc.code not in {429, 503}:
            raise
        retry = fts.wait_until(
            (exc.headers or {}).get("Retry-After"), max(now, datetime.now(UTC))
        )
        raise HTTPException(
            429, {"code": "fts_limited", "until": retry.isoformat()}
        ) from None
    finally:
        release(db, generation, now, retry)


def probe(db, actor, process, now):
    try:
        generation = reserve(db, actor, process["ocid"], now)
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        return {"state": "limited", "retry": exc.detail["until"]}
    retry = None
    try:
        result = fts.inspect(process, now)
        if result["state"] == "limited":
            retry = datetime.fromisoformat(result["retry"])
        return result
    finally:
        release(db, generation, now, retry)
