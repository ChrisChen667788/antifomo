from uuid import UUID, uuid4

from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session

from app.models.commercial_workspace import (
    CommercialDraft,
    CommercialDraftRevision,
    CommercialReviewBinding,
)
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.services.commercial_workspace import digest
from test_r5_commercial_journey import sample_opportunity, team


def test_visible_draft_and_review_pages_preserve_stale_and_hide_withdrawn_sources(
    team, tmp_path
):
    req, ids = team
    public, _ = sample_opportunity(team)
    space = ids["space"]

    def make_ref(signal):
        span = signal["spans"][0]
        return {
            k: v
            for k, v in zip(
                ("signal_id", "revision_id", "span_id", "quote"),
                (signal["id"], signal["revision_id"], span["id"], span["text"]),
            )
        }

    attrs = {
        "name": "私有资质证据",
        "entry_url": "https://private.example/",
        "approved_domains": ["private.example"],
        "authorization_ref": "owned-sample",
        "kind": "company",
        "status": "active",
        "audience": "owner",
    }
    src = req(
        "admin",
        "POST",
        "/api/intelligence/sources",
        {**attrs, "space_id": space, "idempotency_key": "private-approval"},
    )
    assert src.is_success
    result = req(
        "admin",
        "POST",
        "/api/intelligence/sources/" + src.json()["id"] + "/imports",
        {
            "url": "https://private.example/internal",
            "title": "内部资质校验",
            "body": "内部资料仅限本人",
            "authorization_ref": "owned-sample",
            "idempotency_key": "internal",
        },
    )
    assert result.is_success
    restricted = {"_source_refs": [make_ref(result.json()["signals"][0])]}
    public_evidence = {"_source_refs": [make_ref(public)]}

    def key(n):
        return UUID(int=100000 + n)

    def rid(n):
        return UUID(int=200000 + n)

    db_url = f"sqlite:///{tmp_path / 'r5.sqlite'}"
    engine = create_engine(db_url)
    with Session(engine) as db:
        drafts = []
        revisions = []
        threads = []
        bindings = []
        for n in range(1, 212):
            payload = restricted if n % 2 else public_evidence if n == 2 else {}
            doc = digest(payload)
            drafts.append(
                dict(
                    id=key(n),
                    space_id=UUID(space),
                    owner_id=UUID(ids["admin"]),
                    title=f"能力审批 {n}",
                    kind="capability",
                    revision=1,
                    content=payload,
                    content_digest=doc,
                    idempotency_key=str(n),
                    request_digest=doc,
                )
            )
            revisions.append(
                dict(
                    draft_id=key(n),
                    revision=1,
                    content=payload,
                    content_digest=doc,
                    actor_id=UUID(ids["admin"]),
                )
            )
            threads.append(
                dict(
                    id=rid(n),
                    space_id=UUID(space),
                    target_type="commercial_draft",
                    target_id=str(key(n)),
                    status="closed",
                    decision="approved",
                    reviewer_id=ids["editor"],
                )
            )
            bindings.append(
                dict(
                    review_id=rid(n),
                    draft_id=key(n),
                    draft_revision=1,
                    content_digest=doc,
                    purpose="internal",
                )
            )
        db.execute(insert(CommercialDraft), drafts)
        db.execute(insert(CommercialDraftRevision), revisions)
        db.execute(insert(KnowledgeReviewThread), threads)
        db.execute(insert(CommercialReviewBinding), bindings)
        db.commit()
        assert len(set(db.scalars(select(KnowledgeReviewThread.created_at)))) == 1
    engine.dispose()
    for path, k in [("/api/commercial/drafts", key), ("/api/reviews", rid)]:
        url = path + "?space_id=" + space
        first = req("editor", "GET", url)
        assert first.is_success, first.text
        assert [x["id"] for x in first.json()] == [
            str(k(i)) for i in range(210, 10, -2)
        ]
        last = req("editor", "GET", url + "&after=" + str(k(12))).json()
        assert [x["id"] for x in last] == [str(k(i)) for i in range(10, 0, -2)]
        hidden = req("editor", "GET", url + "&after=" + str(k(211)))
        missing = req("editor", "GET", url + "&after=" + str(uuid4()))
        assert (
            hidden.status_code == missing.status_code == 404
            and hidden.json() == missing.json()
        )
        assert req("external", "GET", url).status_code == 403
        assert req("editor", "GET", url + "&after=" + str(k(2))).json() == []
    change = req(
        "admin",
        "PUT",
        "/api/commercial/drafts/" + str(key(4)),
        {"expected_revision": 1, "content": {"detail": "能力证明变更"}},
    )
    assert change.is_success
    second = req(
        "editor", "GET", f"/api/reviews?space_id={space}&after={rid(12)}"
    ).json()
    assert next(x for x in second if x["id"] == str(rid(4)))["effective"] is False
    assert next(x for x in second if x["id"] == str(rid(2)))["effective"] is True
    source = next(
        i
        for i in req(
            "admin", "GET", "/api/intelligence/sources?space_id=" + space
        ).json()
        if i["id"] == public["source_id"]
    )
    revoke = req(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["id"],
        {
            **source["config"],
            "expected_revision": source["revision"],
            "access_revoked": True,
        },
    )
    assert revoke.is_success
    for url, k in [("/api/commercial/drafts", key), ("/api/reviews", rid)]:
        assert (
            req("editor", "GET", f"{url}?space_id={space}&after={k(2)}").status_code
            == 404
        )
        assert (
            str(k(2))
            not in req("editor", "GET", f"{url}?space_id={space}&after={k(12)}").text
        )
