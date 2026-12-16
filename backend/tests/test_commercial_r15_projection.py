from uuid import uuid4
from types import SimpleNamespace
import pytest
from test_commercial_memory import context, FakeProvider, approved, candidate
from test_commercial_business import ctx
from test_commercial_r15_shutdown import setup
from app.services import commercial_connector as gates
from app.services.commercial_memory_config import MemoryRuntimeConfiguration
from app.services.commercial_identity import Principal
from app.schemas.commercial_memory import MemoryScope
from app.services.commercial_memory import MemoryBoundaryError


class Bound(FakeProvider):
    name = "memos"


def test_same_label_does_not_span_projects(context):
    db, service, scope, user, ids = context
    p = Bound()
    service.providers = {"memos": p}
    spaces = [(scope.space_id, user), (ids["other_space"], Principal(ids["outsider"]))]
    scopes = [
        (MemoryScope(space_id=s, actor_id=u.user_id, project_id=uuid4()), u)
        for s, u in spaces
        for _ in range(2)
    ]
    a, _ = scopes[0]
    method = approved(
        (db, service, a, user, None),
        candidate(destination="memos", audience="project", content="同名合成客户 验收依据"),
    )
    service.publish(db, scope=a, principal=user, memory_id=method.id)
    results = [
        service.recall(db, scope=s, principal=u, query="同名合成客户 验收依据", use_providers=True)
        for s, u in scopes
    ]
    assert [len(r.items) for r in results] == [1, 0, 0, 0] and p.search_calls == 1
    service.revoke(db, scope=a, principal=user, memory_id=method.id, reason="收回授权")
    assert (
        not service.recall(db, scope=a, principal=user, query="验收依据", use_providers=True).items
        and p.search_calls == 1
    )


def test_late_approval_lost_is_retained_for_cleanup_only(context):
    db, service, scope, user, ids = context
    p = Bound()

    def late(*args):
        ids["allowed_sources"].clear()
        return ["temporary"]

    p.add = late
    service.providers = {"memos": p}
    m = approved(context, candidate(destination="memos", audience="project"))
    r = service.publish(db, scope=scope, principal=user, memory_id=m.id)
    assert r.status == "delete_pending" and r.last_error_code == "source_changed_during_write"
    assert not service.recall(db, scope=scope, principal=user, query="验收条件", use_providers=True).items
    assert p.search_calls == 0


def test_diagnostics_are_local_and_profiles_separate(ctx):
    def never(*a):
        raise AssertionError()

    db, sid, user, _, _, a, b, runtime = setup(ctx, never)

    def diag(pid):
        return gates.project_report(db, user, sid, "memos", pid, runtime)["deployment"]

    before = diag(a)
    assert not before["search"] and not before["publish"] and before["profile"] != diag(b)["profile"]
    runtime.bindings[0].memos_search_mode = "mixture"
    assert before["profile"] != diag(a)["profile"]


def test_reject_duplicate_remote_namespace():
    def binding(key, cube):
        return dict(
            provider="memos",
            binding_key=key,
            space_id=uuid4(),
            project_id=uuid4(),
            enabled=True,
            base_url="http://127.0.0.1:9000",
            cube_id=cube,
            remote_user_id=key,
            token=uuid4().hex,
        )

    a, b = binding("a", "one"), binding("b", "two")
    assert len(MemoryRuntimeConfiguration(version=1, bindings=[a, b]).bindings) == 2
    with pytest.raises(ValueError, match="cannot be shared"):
        MemoryRuntimeConfiguration(version=1, bindings=[a, dict(b, cube_id="one")])
