"""Request-local access to project sources for the commercial GET selectors.

No permission is carried from a list to a detail or write.  In a single read,
the existing signature validator revisits the same signal through several
service layers.  Only current, authorized revisions can be reused.  Historical
pins and any unrelated principal, session or project use their ordinary guard.
"""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select

from app.models.collector_evidence_entities import (
    CollectorDocumentRevision as Doc,
)
from app.models.collector_evidence_entities import (
    CollectorSourceSpan as Span,
)
from app.models.commercial_business import (
    CommercialAccount as Account,
)
from app.models.commercial_business import (
    CommercialOpportunity as Opportunity,
)
from app.models.commercial_intelligence import (
    IntelligenceSignal as Signal,
)
from app.models.commercial_intelligence import (
    IntelligenceSignalRevision as Edition,
)
from app.models.commercial_intelligence import (
    SourceRegistration as Source,
)
from app.models.decision_studio_entities import KnowledgeSpaceMembership as Member
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

_active = ContextVar("commercial_list_scope", default=None)


def current(db, actor):
    ctx = _active.get()
    if ctx and ctx.db is db and actor == ctx.actor and db.get_transaction() is ctx.transaction:
        return ctx
    return None


def bad_cursor():
    raise HTTPException(422, "分页条件或可见范围已改变，请从首页重新查找")


class ListScope:
    def __init__(self, db, actor, oid):
        self.db, self.actor, self.oid = db, actor, oid
        self.sources = {}
        self.grants = {}
        self.revisions = {}
        self.loaded = {}
        self.records = {}
        self.reports = set()
        self.opp, self.signals, self.scope = self._project()
        self.transaction = db.get_transaction()
        self.preload(self.signals)
        self._require_remaining_signals()

    def _require_remaining_signals(self):
        # Older source adapters may not participate in the edition join. Never
        # consider a missing join authorized without the original project guard.
        from app.services.commercial_business import _require_signal

        for sid in self.signals - self.loaded.keys():
            _require_signal(self.db, self.actor, sid, self.opp.space_id)

    def watch(self, record_id, revision):
        if self.records.setdefault(UUID(str(record_id)), revision) != revision:
            raise HTTPException(409, "读取期间条目版本已变化，请刷新")

    def _project(self):
        row = self.db.execute(
            select(Opportunity, Account.signal_ids, Account.revision, Member.role)
            .join(
                Account,
                and_(Opportunity.account_id == Account.id, Opportunity.space_id == Account.space_id),
            )
            .outerjoin(
                Member,
                and_(Member.space_id == Opportunity.space_id, Member.member_id == str(self.actor.user_id)),
            )
            .where(Opportunity.id == self.oid)
            .execution_options(populate_existing=True)
        ).first()
        if not row:
            raise HTTPException(404, "项目不存在")
        opp, account_ids, account_revision, member_role = row
        space = require_role(self.db, opp.space_id, self.actor)
        role = "owner" if space.owner_user_id == self.actor.user_id else member_role
        ids = {opp.signal_id, *(UUID(s) for s in account_ids)}
        scope = digest(
            [
                str(self.actor.user_id),
                str(space.id),
                str(opp.id),
                str(opp.account_id),
                role,
                opp.revision,
                account_revision,
                sorted(map(str, ids)),
            ]
        )
        return opp, ids, scope

    def remember(self, source):
        mark = (source.revision, source.owner_id, source.access_revoked, digest(source.config))
        self.grants[source.id] = source.config
        if self.sources.setdefault(source.id, mark) != mark:
            raise HTTPException(409, "读取期间栏目权限已变化，请刷新")

    def preload(self, ids):
        from app.services import commercial_intelligence as intel

        pending = list(set(ids) - self.loaded.keys())
        for offset in range(0, len(pending), 200):
            page = self.db.execute(
                select(Signal, Edition, Source, Doc)
                .join(
                    Edition,
                    and_(Edition.signal_id == Signal.id, Edition.revision_id == Signal.current_revision_id),
                )
                .join(Doc, Doc.id == Edition.revision_id)
                .join(Source, Source.id == Signal.source_id)
                .where(
                    Signal.id.in_(pending[offset : offset + 200]),
                    Signal.space_id == self.opp.space_id,
                    Source.space_id == self.opp.space_id,
                    Source.access_revoked.is_(False),
                )
                .execution_options(populate_existing=True)
            )
            for signal, edition, source, doc in page:
                if source.config["audience"] == "owner" and source.owner_id != self.actor.user_id:
                    continue
                try:
                    intel.require_revision_url(source, edition.payload.get("url"))
                except HTTPException as exc:
                    if exc.status_code in (403, 404):
                        continue
                    raise
                self.remember(source)
                self.revisions[signal.id] = (source.id, edition.revision_id)
                self.loaded[signal.id] = (signal, edition, source, doc)

    def package(self, data):
        refs = [row.get(k) for row in data["rows"] for k in ("evidence", "proof_evidence")]
        refs.extend(c["evidence"] for c in data["corrections"])
        self.preload(UUID(ref["signal_id"]) for ref in refs if ref and "signal_id" in ref)

    def payload(self, sid):
        """Read current facts and URLs without materializing full source spans."""
        row = self.loaded[sid]
        return row[1].payload if isinstance(row, tuple) else row

    def signal(self, sid):
        from app.services.commercial_intelligence import present_signal

        row = self.loaded[sid]
        if not isinstance(row, tuple):
            return row
        pending = [k for k, v in self.loaded.items() if isinstance(v, tuple)]
        for offset in range(0, len(pending), 200):
            keys = pending[offset : offset + 200]
            spans = defaultdict(list)
            for span in self.db.scalars(
                select(Span)
                .where(Span.revision_id.in_([self.revisions[k][1] for k in keys]))
                .order_by(Span.revision_id, Span.char_start)
            ):
                spans[span.revision_id].append(span)
            for k in keys:
                signal, edition, source, doc = self.loaded[k]
                self.loaded[k] = present_signal(signal, edition, doc, source, spans[edition.revision_id])
        return self.loaded[sid]

    def verify(self):
        # Re-read live session, role, project, source policy and signal pins before returning.
        _, _, scope = self._project()
        if scope != self.scope:
            raise HTTPException(409, "读取期间项目权限已变化，请刷新")
        self._require_remaining_signals()
        if self.reports:
            from app.services.commercial_migration import visible_reports

            ids = list(self.reports)
            for start in range(0, len(ids), 100):
                batch = set(ids[start : start + 100])
                if set(visible_reports(self.db, self.opp.space_id, batch)) != batch:
                    raise HTTPException(409, "读取期间报告权限或原件已变化，请重新查询")
        if self.records:
            from app.models.commercial_work_record import WorkRecord

            ids = list(self.records)
            for start in range(0, len(ids), 200):
                batch = ids[start : start + 200]
                versions = dict(
                    self.db.execute(
                        select(WorkRecord.id, WorkRecord.revision).where(
                            WorkRecord.id.in_(batch),
                            WorkRecord.space_id == self.opp.space_id,
                            WorkRecord.opportunity_id == self.oid,
                        )
                    ).all()
                )
                if any(versions.get(k) != self.records[k] for k in batch):
                    raise HTTPException(409, "读取期间标包、签发或交接记录已变化，请重新查询")
        ids = list(self.sources)
        for offset in range(0, len(ids), 200):
            keys = ids[offset : offset + 200]
            live = self.db.scalars(
                select(Source)
                .where(Source.id.in_(keys), Source.space_id == self.opp.space_id)
                .execution_options(populate_existing=True)
            ).all()
            if len(live) != len(keys):
                raise HTTPException(403, "栏目不可读取")
            for src in live:
                self.remember(src)
        ids = list(self.revisions)
        for offset in range(0, len(ids), 200):
            keys = ids[offset : offset + 200]
            pins = self.db.execute(
                select(Signal.id, Signal.source_id, Signal.current_revision_id).where(
                    Signal.id.in_(keys), Signal.space_id == self.opp.space_id
                )
            ).all()
            if len(pins) != len(keys) or any(self.revisions[sid] != (src, rev) for sid, src, rev in pins):
                raise HTTPException(409, "读取期间来源版本已变化，请刷新")


@contextmanager
def project_list(db, actor, oid):
    scope = ListScope(db, actor, oid)
    token = _active.set(scope)
    try:
        yield scope
        scope.verify()
    finally:
        _active.reset(token)
