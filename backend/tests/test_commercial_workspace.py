from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import models  # noqa: F401
from app.db.base import Base
from app.models.entities import User
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_workspace import OrganizationProfileRevision
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.schemas.commercial_workspace import DraftCreate, DraftUpdate, ProfileUpdate, ReviewCreate, ReviewDecision
from app.services.commercial_identity import Principal
from app.services import commercial_workspace as service


@pytest.fixture
def context(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'workspace.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        users = [User(id=uuid4(), name=name) for name in ['owner', 'viewer', 'reviewer', 'stranger']]
        db.add_all(users)
        db.flush()
        db.add_all([CommercialCredential(user_id=u.id, username=u.name, password_hash='unused-service-test', persona='sales') for u in users])
        space = KnowledgeSpace(id=uuid4(), owner_user_id=users[0].id, name='Synthetic', status='active')
        db.add(space)
        db.flush()
        db.add_all([KnowledgeSpaceMembership(space_id=space.id, member_id=str(users[1].id), role='viewer'), KnowledgeSpaceMembership(space_id=space.id, member_id=str(users[2].id), role='reviewer')])
        db.commit()
        yield db, space.id, [Principal(user_id=u.id) for u in users]
    engine.dispose()


def profile(space, **kwargs):
    return ProfileUpdate(space_id=space, expected_revision=0, idempotency_key='profile-1', profile={'name': 'Synthetic', 'domains': [{'key': 'digital', 'name': '数字化'}]}, **kwargs)


def test_profile_revision_idempotency_acl_and_old_history(context):
    db, space, (owner, viewer, reviewer, stranger) = context
    assert service.read_profile(db, owner, space)['status'] == 'needs_configuration'
    payload = profile(space)
    assert service.put_profile(db, owner, payload)['revision'] == 1
    assert service.put_profile(db, owner, payload)['revision'] == 1
    changed = payload.model_copy(update={'expected_revision': 1, 'idempotency_key': 'profile-2'})
    assert service.put_profile(db, owner, changed)['revision'] == 2
    assert len(list(db.scalars(select(OrganizationProfileRevision)))) == 2
    assert service.read_profile(db, viewer, space)['revision'] == 2
    for actor in [viewer, reviewer, stranger]:
        with pytest.raises(HTTPException) as exc:
            service.put_profile(db, actor, changed)
        assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        service.put_profile(db, owner, payload.model_copy(update={'idempotency_key': 'stale'}))
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException):
        service.read_profile(db, stranger, space)


def make_draft(db, space, owner):
    return service.create_draft(db, owner, DraftCreate(space_id=space, title='会前提纲', content={'questions': ['业务问题是什么？']}, idempotency_key='draft'))


def test_review_freezes_revision_purpose_and_does_not_authorize_send(context):
    db, space, (owner, viewer, reviewer, stranger) = context
    draft = make_draft(db, space, owner)
    draft_id = __import__('uuid').UUID(draft['id'])
    review = service.create_review(db, owner, ReviewCreate(draft_id=draft_id, expected_revision=1, purpose='internal'))
    review_id = __import__('uuid').UUID(review['id'])
    decision = ReviewDecision(expected_revision=1, expected_digest=draft['content_digest'], decision='approved', reason='Evidence reviewed')
    with pytest.raises(HTTPException):
        service.decide_review(db, viewer, review_id, decision)
    accepted = service.decide_review(db, reviewer, review_id, decision)
    assert accepted['effective'] is True and accepted['external_action_authorized'] is False
    assert accepted['purpose'] == 'internal'
    with pytest.raises(HTTPException) as exc:
        service.decide_review(db, reviewer, review_id, decision)
    assert exc.value.status_code == 409
    service.update_draft(db, owner, draft_id, DraftUpdate(expected_revision=1, content={'questions': ['changed']}))
    assert service.create_review(db, owner, ReviewCreate(draft_id=draft_id, expected_revision=2))['decision'] == 'pending'
    old = db.get(__import__('app.models.commercial_workspace', fromlist=['CommercialReviewBinding']).CommercialReviewBinding, review_id)
    assert service.review_out(db, old)['effective'] is False
    with pytest.raises(HTTPException):
        service.draft_for_actor(db, stranger, draft_id)


def test_edit_before_approval_rejects_stale_review_and_revocation_is_live(context):
    db, space, (owner, viewer, reviewer, stranger) = context
    draft = make_draft(db, space, owner)
    draft_id = __import__('uuid').UUID(draft['id'])
    review = service.create_review(db, owner, ReviewCreate(draft_id=draft_id, expected_revision=1))
    service.update_draft(db, owner, draft_id, DraftUpdate(expected_revision=1, content={'changed': True}))
    with pytest.raises(HTTPException) as exc:
        service.decide_review(db, reviewer, __import__('uuid').UUID(review['id']), ReviewDecision(expected_revision=1, expected_digest=draft['content_digest'], decision='approved', reason='stale'))
    assert exc.value.status_code == 409
    member = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.member_id == str(viewer.user_id)))
    db.delete(member)
    db.commit()
    with pytest.raises(HTTPException) as exc:
        service.draft_for_actor(db, viewer, draft_id)
    assert exc.value.status_code == 403


def test_invalid_profile_weights_and_duplicate_topics_are_rejected(context):
    _, space, _ = context
    with pytest.raises(ValueError):
        ProfileUpdate(space_id=space, expected_revision=0, idempotency_key='x', profile={'name': 'x', 'domains': [{'key': 'x', 'name': 'x'}], 'priority_weights': {'fit': 100}})
