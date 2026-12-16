"""Synthetic source, grant, card and approval rows only for the isolated R15 PG test."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import secrets
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from r5_migration_rehearsal import pg_rehearsal, upgrade
from app.models.commercial_identity import CommercialCredential, CommercialSession
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.entities import User
from app.services import commercial_memory as memory
from app.services.commercial_identity import Principal, token_digest
from app.services.commercial_memory_bridge import review_manifest
from app.services.commercial_workspace import digest

SEED = 14702
STAMP = "2026-01-01T00:00:00Z"


def key(kind, n):
    # Fixed, increasing order within each kind. No real identifiers.
    return UUID(int=(SEED << 96) + (kind << 64) + n)


SPACE = key(20, 1)
OWNER, PEER, OTHER = [Principal(key(21, i), key(22, i)) for i in (1, 2, 3)]


def actors(engine):
    tokens = {p: secrets.token_urlsafe(32) for p in (OWNER, PEER, OTHER)}
    with Session(engine) as db:
        for p in (OWNER, PEER, OTHER):
            db.add(User(id=p.user_id, name="synthetic"))
        db.flush()
        for p in (OWNER, PEER, OTHER):
            db.add(
                CommercialCredential(
                    user_id=p.user_id, username=str(p.user_id), password_hash="disabled", is_active=True
                )
            )
            db.add(
                CommercialSession(
                    id=p.session_id,
                    user_id=p.user_id,
                    token_hash=token_digest(tokens[p]),
                    expires_at=datetime.now(UTC) + timedelta(hours=2),
                )
            )
        db.add(KnowledgeSpace(id=SPACE, owner_user_id=OWNER.user_id, name="演练组", status="active"))
        db.add(KnowledgeSpace(id=key(20, 2), owner_user_id=OTHER.user_id, name="另组", status="active"))
        db.flush()
        db.add(KnowledgeSpaceMembership(space_id=SPACE, member_id=str(PEER.user_id), role="editor"))
        db.commit()
    return tokens


def insert(conn, start, end):
    """Bulk load distinct documents and sources; digest and manifest use production rules."""
    for offset in range(start, end + 1, 400):
        tables = defaultdict(list)
        for i in range(offset, min(end + 1, offset + 400)):
            owner = OWNER.user_id
            src, asset, item, doc, signal, card, draft, review = (key(k, i) for k in range(1, 9))
            text_id = f"fixture_{i:05}"
            raw = f"第{i}份合成核验依据"
            fingerprint = sha256(raw.encode()).hexdigest()
            url = f"https://fixture.example/{text_id}"
            audience = "owner" if i % 7 == 0 else "space"
            tables["commercial_sources"].append(
                dict(
                    id=src,
                    space_id=SPACE,
                    owner_id=owner,
                    idempotency_key=text_id,
                    request_digest=fingerprint,
                    name=text_id,
                    revision=1,
                    config=dict(approved_domains=["fixture.example"], audience=audience),
                    status="active",
                    access_revoked=False,
                    last_status="ok",
                )
            )
            tables["collector_raw_assets"].append(
                dict(
                    id=asset,
                    user_id=owner,
                    sha256=fingerprint,
                    byte_size=len(raw.encode()),
                    raw_text=raw,
                    mime_type="text/plain",
                    metadata_payload={},
                )
            )
            tables["collector_source_items"].append(
                dict(
                    id=item,
                    user_id=owner,
                    connector="manual",
                    account_scope="isolated",
                    native_item_id=text_id,
                    state="active",
                    metadata_payload={},
                    canonical_url=url,
                )
            )
            tables["commercial_evidence_scopes"].append(
                dict(id=key(9, i), space_id=SPACE, source_id=src, source_item_id=item)
            )
            tables["collector_document_revisions"].append(
                dict(
                    id=doc,
                    source_item_id=item,
                    raw_asset_id=asset,
                    revision_key=fingerprint,
                    normalized_sha256=fingerprint,
                    parser_fingerprint="synthetic",
                    parse_status="parsed",
                    diagnostics_payload={},
                )
            )
            tables["commercial_intelligence_signals"].append(
                dict(
                    id=signal,
                    space_id=SPACE,
                    source_id=src,
                    source_item_id=item,
                    canonical_key=text_id,
                    kind="policy",
                    current_revision_id=doc,
                    version=1,
                    state="active",
                )
            )
            tables["commercial_signal_revisions"].append(
                dict(
                    id=key(10, i),
                    signal_id=signal,
                    revision_id=doc,
                    version=1,
                    payload=dict(url=url, title=text_id),
                )
            )
            row = dict(
                id=card,
                space_id=SPACE,
                project_id=None,
                owner_user_id=owner,
                idempotency_key=text_id,
                audience="project",
                destination="local",
                kind="lesson",
                content=f"{text_id} 核实移交资料和资格依据",
                source_refs=[
                    dict(
                        resource_type="evidence",
                        resource_id=str(doc),
                        revision=1,
                        content_digest=fingerprint,
                    )
                ],
                revision=1,
                status="approved",
                reviewer_user_id=PEER.user_id,
                review_ref=str(review),
                approved_at=STAMP,
                expires_at=None,
            )
            row["content_digest"] = row["approved_digest"] = memory._digest(SimpleNamespace(**row))
            manifest = review_manifest(SimpleNamespace(**row))
            proof = digest(manifest)
            tables["commercial_memory_records"].append(row)
            tables["commercial_drafts"].append(
                dict(
                    id=draft,
                    space_id=SPACE,
                    owner_id=owner,
                    title=text_id,
                    kind="experience",
                    revision=1,
                    content=manifest,
                    content_digest=proof,
                    idempotency_key=text_id,
                    request_digest=proof,
                )
            )
            tables["decision_review_threads"].append(
                dict(
                    id=review,
                    space_id=SPACE,
                    target_type="commercial_draft",
                    target_id=str(draft),
                    status="closed",
                    comments_payload=[],
                    decision="approved",
                    reviewer_id=str(PEER.user_id),
                )
            )
            tables["commercial_review_bindings"].append(
                dict(
                    review_id=review,
                    draft_id=draft,
                    draft_revision=1,
                    content_digest=proof,
                    purpose="experience_promotion",
                    decision_reason="synthetic",
                    decided_at=STAMP,
                )
            )
        for table, rows in tables.items():
            # Both the column names and table names are constants above.
            fields = ",".join(rows[0])
            stmt = f"INSERT INTO {table} ({fields}) SELECT {fields} FROM json_populate_recordset(NULL::{table}, CAST(:rows AS json))"
            conn.execute(text(stmt), dict(rows=json.dumps(rows, default=str, ensure_ascii=False)))

        conn.execute(
            text("""UPDATE collector_source_items AS i SET current_revision_key=d.revision_key
                   FROM collector_document_revisions AS d
                   WHERE d.source_item_id=i.id AND i.current_revision_key IS NULL""")
        )


def expected(n, actor):
    return {key(6, i) for i in range(1, n + 1) if actor == OWNER or (actor == PEER and i % 7 != 0)}
