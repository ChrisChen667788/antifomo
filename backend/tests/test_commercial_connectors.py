from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from app.services import commercial_connector as permits, commercial_memory_bridge as bridge
from app.services.commercial_memory import MemoryBoundaryError
from app.services.commercial_identity import Principal
from test_commercial_memory import context, approved, candidate, FakeProvider


def policy(**changed):
    return permits.ConnectorPermit(
        **(
            {
                "license_ref": "synthetic permission",
                "connector_version": "2.15-test",
                "allowed_actions": ["search"],
                "status": "enabled",
                "reason": "test with local adapter",
                "expected_revision": 0,
                "idempotency_key": "version-1",
            }
            | changed
        )
    )


def test_owner_version_history_and_revocation(context):
    db, _, scope, owner, users = context
    with pytest.raises(HTTPException):
        permits.save(db, Principal(users["viewer"]), scope.space_id, "memmy", policy())
    first = permits.save(db, owner, scope.space_id, "memmy", policy())
    assert permits.save(db, owner, scope.space_id, "memmy", policy())["id"] == first["id"]
    assert permits.allowed(db, scope.space_id, "memmy", "search")
    assert not permits.allowed(db, scope.space_id, "memmy", "add")
    with pytest.raises(HTTPException):
        permits.save(db, owner, scope.space_id, "memmy", policy(status="disabled"))
    permits.save(
        db, owner, scope.space_id, "memmy", policy(expected_revision=1, idempotency_key="v2", status="revoked")
    )
    assert not permits.allowed(db, scope.space_id, "memmy", "search")
    _, history = permits.records.lookup(
        db, owner, scope.space_id, "memory_connector", UUID(first["id"]), version=1
    )
    assert history.data["status"] == "enabled"


def test_remote_actions_obey_permit_and_local_recall_survives_timeout(context):
    db, service, scope, owner, _ = context
    provider = FakeProvider()
    service.providers["memmy"] = provider
    record = approved(context, candidate(destination="memmy", audience="personal"))
    permits.save(db, owner, scope.space_id, "memmy", policy())
    with pytest.raises(HTTPException) as denied:
        service.publish(db, scope=scope, principal=owner, memory_id=record.id)
    assert denied.value.status_code == 403
    permits.save(
        db,
        owner,
        scope.space_id,
        "memmy",
        policy(expected_revision=1, idempotency_key="v2", allowed_actions=["publish", "search"]),
    )
    receipt = service.publish(db, scope=scope, principal=owner, memory_id=record.id)
    assert receipt.status in {"written", "stored_processing_required"}

    def timeout(*_):
        raise TimeoutError("offline")

    provider.search_ids = timeout
    result = service.recall(db, scope=scope, principal=owner, query="企业 AI", use_providers=True)
    assert result.items and result.provider_status["memmy"] == "unavailable_local_fallback"
    service.revoke(db, scope=scope, principal=owner, memory_id=record.id, reason="withdraw")
    with pytest.raises(MemoryBoundaryError):
        service.delete_projection(db, scope=scope, principal=owner, memory_id=record.id)
    assert provider.delete_calls == 0
    permits.save(
        db,
        owner,
        scope.space_id,
        "memmy",
        policy(expected_revision=2, idempotency_key="v3", allowed_actions=["delete"]),
    )
    assert service.delete_projection(db, scope=scope, principal=owner, memory_id=record.id).status == "deleted"


def test_memory_pages_count_only_visible_rows(context):
    db, service, scope, owner, users = context
    mine = approved(context, candidate(key="personal", audience="personal", destination="memmy"))
    shared = approved(context, candidate(key="shared", audience="project"))
    other = approved(context, candidate(key="shared2"))
    expired = approved(context, candidate(key="expired"))
    expired.expires_at = datetime.now(UTC) - timedelta(days=1)
    db.commit()
    service.revoke(db, scope=scope, principal=owner, memory_id=other.id, reason="test")
    own_pages = bridge.visible_records(db, service, scope, owner, 0, 1) + bridge.visible_records(
        db, service, scope, owner, 1, 1
    )
    assert {r["id"] for r in own_pages} == {str(shared.id), str(mine.id)}
    actor = Principal(users["viewer"])
    other_scope = scope.model_copy(update={"actor_id": actor.user_id})
    assert [r["id"] for r in bridge.visible_records(db, service, other_scope, actor)] == [str(shared.id)]
    for hidden in (mine, expired, other):
        with pytest.raises(HTTPException):
            bridge.visible_record(db, service, other_scope, actor, hidden.id)


from test_commercial_intelligence import ctx as intelligence_context


def test_project_memory_requires_matching_current_evidence(intelligence_context):
    # Include a full registered source and real SQL opportunity; no mock authorizer here.
    from test_commercial_intelligence import source, import_doc
    from app.services import commercial_business as biz, commercial_intelligence as intel
    from app.schemas.commercial_business import AccountCreate, OpportunityCreate
    from app.schemas.commercial_memory import MemorySourceRef

    context = intelligence_context
    registered = source(context)
    notice = import_doc(context, registered)["signals"][0]
    with context["factory"]() as db:
        actor = context["owner"]
        scope = context["space"]
        account = biz.create_account(
            db,
            actor,
            AccountCreate(space_id=scope, name="演练设备商", signal_ids=[notice["id"]], idempotency_key="firm"),
        )
        opp = biz.create_opportunity(
            db,
            actor,
            OpportunityCreate(
                space_id=scope,
                account_id=account["id"],
                signal_id=notice["id"],
                title="演练",
                owner_id=actor.user_id,
                next_action="核对接口",
                reason="测试",
                idempotency_key="deal",
            ),
        )
        ref = MemorySourceRef(
            resource_type="evidence",
            resource_id=notice["revision_id"],
            revision=notice["version"],
            content_digest=notice["content_sha256"],
        )
        assert intel.source_subject_allowed(db, scope, UUID(opp["id"]), actor.user_id, [ref])
        assert not intel.source_subject_allowed(db, scope, uuid4(), actor.user_id, [ref])
        assert not intel.source_subject_allowed(db, uuid4(), UUID(opp["id"]), actor.user_id, [ref])
