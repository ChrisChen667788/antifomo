"""In-process rolling search partitions. Create one instance per authorized session."""

from collections import Counter
from copy import deepcopy
from threading import Lock

from find import Corpus, Engine, Snapshot, key
from forecast_io import ensure
from references import Scope


class Partitions:
    """Readers pin one snapshot, writers build outside the publication lock.

    Revocation permanently fences the entire lot for this session. The caller
    must deliver revocations before accepting later requests. No authorization
    decisions, file deletion, or external index administration happen here.
    """

    def __init__(self, role):
        self._role = role
        self._lock = Lock()
        self._active = {}
        self._blocked = set()
        self._readers = Counter()
        self._retired = []

    def rebuild(self, export, *, previous=None):
        corpus = Corpus.model_validate(export)
        ensure(corpus.role == self._role)
        lot = key(corpus.scope)
        with self._lock:
            old = self._active.get(lot)
            ensure(lot not in self._blocked)
            ensure((old.scope.revision if old else None) == previous)
        fresh = Engine(corpus)
        ensure(fresh.state is None)
        with self._lock:
            ensure(lot not in self._blocked and old is self._active.get(lot))
            self._active[lot] = fresh
            if old:
                self._retired.append(old)
        return fresh.scope.model_dump()

    def query(self, scope, tree):
        target = Snapshot.model_validate(scope)
        lot = key(target)
        denied = {"status": "unavailable", "hits": [], "access_granted": False}
        with self._lock:
            part = self._active.get(lot)
            if lot in self._blocked or not part or target != part.scope:
                return denied
            self._readers[part] += 1
        try:
            # Returned addresses must not be mutable aliases into the index.
            answer = deepcopy(part.search(tree))
        finally:
            with self._lock:
                self._readers[part] -= 1
                if not self._readers[part]:
                    del self._readers[part]
                blocked = lot in self._blocked
        if blocked:
            return denied
        return {**answer, "scope": target.model_dump(), "access_granted": False}

    def revoke(self, scope):
        lot = key(Scope.model_validate(scope))
        with self._lock:
            self._blocked.add(lot)
            old = self._active.pop(lot, None)
            if old:
                self._retired.append(old)

    def sweep(self):
        """Run after revocation, on a separate worker if desired. Retry while pending."""
        with self._lock:
            pending = []
            cleared = 0
            for part in self._retired:
                if self._readers[part]:
                    pending.append(part)
                    continue
                part.rows.clear()
                part.vectors.clear()
                part.family.clear()
                part.book.aliases.clear()
                ensure(
                    not (part.rows or part.vectors or part.family or part.book.aliases)
                )
                cleared += 1
            self._retired = pending
            return {"cleared": cleared, "pending": len(pending)}
