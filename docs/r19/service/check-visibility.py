"""Exercise a demotion on a disposable team, including all projected plan revisions."""

import json
from io import BytesIO
from zipfile import ZipFile
from uuid import UUID

from sqlalchemy import create_engine, update
from app.models.decision_studio_entities import KnowledgeSpaceMembership as Membership
from test_r19_impact import command, prepare, preview, roles, service_basis, team  # noqa: F401


def test_visibility(roles, team, tmp_path):
    call, ids, path, row, sample = prepare(roles)
    computed = preview(call, path, row, sample)
    submitted = call(
        "delivery",
        "POST",
        path,
        command(row, action="impact_submit", sample=sample, fingerprint=computed["fingerprint"]),
    )
    verify = command(
        submitted, action="impact_confirm", trial_revision=submitted["revision"], reason="ONLY-REVIEWER-568"
    )
    checked = call("editor", "POST", path, verify)
    board = path.rsplit("/", 1)[0]
    report = path + "/impact?expected_revision=" + str(checked["revision"])
    assert call("editor", "GET", report)["credit"] == 19
    assert "hourly_fen" in str(call("editor", "GET", board))
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with engine.begin() as db:
            row_count = db.execute(
                update(Membership)
                .where(Membership.space_id == UUID(ids["space"]), Membership.member_id == ids["editor"])
                .values(role="viewer")
            ).rowcount
            assert row_count == 1
    finally:
        engine.dispose()

    def private_fields(data):
        return any(s in str(data) for s in ("hourly_fen", "E-07", "impact_trials", "ONLY-REVIEWER-568"))

    public = call("editor", "GET", board)
    assert not private_fields(public)
    call("editor", "GET", report, code=403)
    call("editor", "POST", path, verify, 403)
    request, _ = team
    archive = request("admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive")
    assert archive.status_code == 200
    with ZipFile(BytesIO(archive.content)) as z:
        objects = json.loads(z.read("manifest.json"))["objects"]
        revisions = [obj for obj in objects if obj["id"] == checked["id"]]
        assert revisions

        def view(obj, role):
            return json.loads(z.read("blobs/" + obj["views"][ids[role]]))

        latest = next(o for o in revisions if o["revision"] == checked["revision"])
        assert private_fields(view(latest, "admin"))
        for obj in revisions:
            if ids["editor"] in obj["views"]:
                assert not private_fields(view(obj, "editor"))
        print(
            json.dumps(
                dict(
                    board_redacted=True,
                    viewer_summary_blocked=True,
                    replay_blocked=True,
                    checked_revisions=len(revisions),
                    owner_retained=True,
                )
            )
        )
