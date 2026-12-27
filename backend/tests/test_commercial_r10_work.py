"""Use authenticated team sessions and real intake, including cross-source corrections."""
from uuid import uuid4

from test_r5_commercial_journey import team
from test_commercial_r7_radar import archived_views, capture, ok, restrict, source, project
from test_commercial_r8_radar import BODY, IDENTITY


def test_packages_revision_alert_handoff_and_inbox(team):
    req, ids = team
    src = source(team, "procurement")
    notice = capture(req, src, "采购公告", "first", BODY)
    opp = project(team, notice)
    api = f"/api/commercial/spaces/{ids['space']}/radar-work"
    path = f"{api}/signals/{notice['id']}"
    def post(actor, action, version, key, **extra):
        return req(actor, "POST", path + "/actions", dict(action=action, expected_revision=version, idempotency_key=key, **extra))
    assert ok(req("editor", "GET", path))["opportunities"][0]["id"] == opp["id"]
    assert not ok(req("admin", "GET", path))["change_pending"]
    claim = ok(post("admin", "claim", 0, "claim"))
    assert claim == ok(post("admin", "claim", 0, "claim"))
    assert post("editor", "claim", 0, "lost-race").status_code == 409
    assert post("editor", "return", 1, "not-yours", note="退回").status_code == 403
    assert post("admin", "return", 1, "no-reason").status_code == 422
    assert ok(req("admin", "GET", f"/api/commercial/signal-inbox?space_id={ids['space']}&view=mine"))["items"][0]["signal_id"] == notice["id"]
    assert post("admin", "handoff", 1, "wrong-role", role="delivery", recipient_id=ids["editor"]).status_code == 422
    assert post("admin", "handoff", 1, "outside", role="presales", recipient_id=str(uuid4())).status_code == 422
    ok(post("admin", "handoff", 1, "pass", role="presales", recipient_id=ids["editor"], note="请核查02包的资质"))
    assert post("admin", "accept", 2, "wrong").status_code == 403
    ok(post("editor", "accept", 2, "got"))
    ok(post("editor", "annotate", 3, "qualification", role="presales", note="资格条款需要书面澄清"))
    new_source = ok(req("admin", "POST", "/api/intelligence/sources", dict(
        space_id=ids["space"], name="后续公告", entry_url="https://change.example/", approved_domains=["change.example"],
        kind="procurement", authorization_ref="fixture", status="active", idempotency_key="change-feed")))
    correction = capture(req, new_source, "更正公告", "correction", BODY + "\n投标截止时间由2026年12月8日 14:00更正为2026年12月9日 15:00")
    other_lot = capture(req, new_source, "终止公告", "wrong-lot", BODY.replace("包号：02", "包号：01"))
    state = ok(req("editor", "GET", path))
    assert state["owner_name"] == "方案负责人" and state["source_name"] == src["name"]
    handoff = next(event for event in state["history"] if event["action"] == "handoff")
    assert handoff["actor_name"] == "项目管理员" and handoff["recipient_name"] == "方案负责人"
    assert state["change_pending"] and state["changed_signal_ids"] == [correction["id"]]
    project_sources = api + "/opportunities/" + opp["id"] + "/sources"
    reverse = ok(req("editor", "GET", project_sources))
    assert reverse["origin_signal_id"] == notice["id"]
    assert ok(req("editor", "GET", project_sources + "?lot=02")) == reverse
    assert ok(req("editor", "GET", project_sources + "?lot=01"))["items"] == []
    assert {i["signal_id"] for i in reverse["items"]} == {notice["id"], correction["id"]}
    original = next(item for item in reverse["items"] if item["relation"] == "origin")
    evidence = ok(req("editor", "GET", f"/api/intelligence/evidence/{original['evidence_id']}"))
    assert original["lots"][0]["fields"][0]["span_id"] in {s["id"] for s in evidence["spans"]}
    assert req("external", "GET", project_sources).status_code == 403
    assert ok(req("editor", "GET", api + "/board"))["notifications"][0]["changes"][0]["signal_id"] == correction["id"]
    assert not ok(req("admin", "GET", api + "/board"))["notifications"]
    assert not ok(req("admin", "GET", path))["change_pending"]
    assert [r["signal_id"] for r in state["related"]] == [correction["id"]]
    detail = ok(req("editor", "GET", api + "/signals/" + correction["id"]))
    assert [r["signal_id"] for r in detail["related"]] == [notice["id"]]
    assert any(c["new"] for c in detail["changes"]) and other_lot["id"] not in str(detail)
    capture(req, new_source, "更正公告", "correction", BODY + "\n资格要求：补充澄清", "update")
    assert post("editor", "ack_change", 4, "stale", change_token=state["change_token"]).status_code == 409
    state = ok(req("editor", "GET", path))
    ok(post("editor", "ack_change", 4, "seen", change_token=state["change_token"]))
    assert not ok(req("editor", "GET", path))["change_pending"]
    assert not ok(req("editor", "GET", api + "/board"))["notifications"]
    capture(req, src, "采购公告（修订）", "first", BODY + "\n预算金额：250万元", "new-original")
    detail = ok(req("editor", "GET", path))
    assert detail["change_pending"] and [v["revision"] for v in detail["versions"]] == [2, 1]
    assert any(f["field"] == "budget" and f["span_id"] for f in detail["packages"][0]["fields"])
    assert detail["history"][-1]["action"] == "ack_change"
    assert ok(req("editor", "GET", api + "/board"))["metrics"]["adoption_rate"] == 1
    assigned_project = ok(req("editor", "PATCH", f"/api/commercial/opportunities/{opp['id']}", {
        "expected_revision": opp["revision"], "owner_id": ids["admin"]}))
    assert assigned_project["owner_id"] == ids["admin"]
    restrict(req, new_source)
    assert ok(req("editor", "GET", path))["related"] == []
    assert [item["signal_id"] for item in ok(req("editor", "GET", project_sources))["items"]] == [notice["id"]]
    assert req("editor", "GET", "/api/intelligence/evidence/" + detail["related"][0]["evidence_id"]).status_code == 403
    assert req("editor", "GET", api + "/signals/" + correction["id"]).status_code == 403
    restrict(req, src)
    archived = archived_views(team, "r10_radar_work")
    assert archived and all(set(item) == {ids["admin"]} for item in archived)
    assert req("editor", "GET", path).status_code == 403
    assert req("editor", "GET", project_sources).status_code == 403
    assert ok(req("editor", "GET", api + "/board"))["rows"] == []
    assert post("editor", "accept", 2, "got").status_code == 403
    assert req("external", "GET", api + "/board").status_code == 403


def test_independent_reviews_views_and_package_scope(team):
    req, ids = team
    src = source(team, "procurement")
    mixed = capture(req, src, "采购公告", "mixed", IDENTITY + "包号：01\n采购标的：物理服务器\n履约期限：90天\n包号：02\n采购标的：知识检索软件\n响应截止时间：2027年1月3日 14:00")
    api = f"/api/commercial/spaces/{ids['space']}/radar-work"
    path = f"{api}/signals/{mixed['id']}"
    detail = ok(req("admin", "GET", path))
    lots = {p["lot"]: p["fields"] for p in detail["packages"]}
    assert [f["field"] for f in lots["01"]] == ["subject", "performance_period"]
    assert [f["field"] for f in lots["02"]] == ["subject", "deadline"]
    def review(actor, rev, role, track, verdict):
        return req(actor, "POST", path + "/actions", dict(expected_revision=rev, idempotency_key=f"review{rev}", role=role, track=track, verdict=verdict, action="review"))
    ok(review("admin", 0, "sales", "知识检索", "relevant"))
    peer = ok(req("editor", "GET", path))["history"][0]
    assert peer["blind_pending"] and peer["verdict"] is None
    mine = ok(req("admin", "GET", path))["history"][0]
    assert mine["blind_pending"] and mine["verdict"] == "relevant"
    still_blind = ok(req("editor", "GET", api + "/board"))["metrics"]["tracks"][0]
    assert still_blind["pending"] == 1 and still_blind["relevant"] == 0 and still_blind["precision"] is None
    assert review("admin", 1, "presales", "知识检索", "relevant").status_code == 422
    ok(review("editor", 1, "presales", "知识检索", "irrelevant"))
    ok(review("admin", 2, "sales", "硬件", "missed"))
    stats = {s["track"]: s for s in ok(req("editor", "GET", api + "/board"))["metrics"]["tracks"]}
    assert stats["知识检索"]["independent"] == 1 and stats["知识检索"]["disputed"] == 1
    assert stats["知识检索"]["precision"] is None and stats["硬件"]["recall"] is None
    assert stats["硬件"]["pending"] == 1 and stats["硬件"]["missed"] == 0
    revealed = ok(req("editor", "GET", path))["history"]
    assert revealed[0]["verdict"] == "relevant" and revealed[0]["blind_pending"] is False
    ok(review("editor", 3, "presales", "知识检索", "relevant"))
    stats = ok(req("editor", "GET", api + "/board"))["metrics"]["tracks"]
    assert next(s for s in stats if s["track"] == "知识检索")["precision"] == 1
    private = dict(scope="personal", role="presales", name="我的核查", status="all", idempotency_key="mine")
    me = ok(req("editor", "POST", api + "/views", private))
    assert ok(req("editor", "POST", api + "/views", private)) == me
    assert me["columns"] == ["title", "status", "next_role", "revision"] and me["sort"] == "recent"
    edit = {**private, "expected_revision":1, "idempotency_key":"fields", "columns":["title","source","owner"], "sort":"title"}
    assert ok(req("editor", "POST", api + "/views", edit))["revision"] == 2
    selected = ok(req("editor", "GET", api + "/board?view_id=" + me["id"]))
    assert selected["columns"] == ["title","source","owner"] and selected["sort"] == "title"
    assert req("editor", "POST", api + "/views", {**edit, "columns":["title","title"]}).status_code == 422
    assert req("editor", "POST", api + "/views", {**edit, "columns":["title","salary"]}).status_code == 422
    assert req("editor", "POST", api + "/views", {**edit, "columns":["owner"]}).status_code == 422
    assert req("admin", "GET", api + "/board?view_id=" + me["id"]).status_code == 404
    shared = ok(req("editor", "POST", api + "/views", {**private, "role":"sales", "scope":"team", "idempotency_key":"ours"}))
    board = ok(req("admin", "GET", api + "/board?view_id=" + shared["id"]))
    assert [r["id"] for r in board["views"]] == [shared["id"]]
    assert board["rows"][0]["signal_id"] == mixed["id"]
    accessible = archived_views(team, "r10_radar_view")
    assert set(map(frozenset, accessible)) == {frozenset([ids["admin"], ids["editor"]])}
    assert ok(req("editor", "GET", api + "/board?view_id=" + me["id"]))["rows"] == []
    capture(req, src, "结果公告", "mixed", IDENTITY + "包号：02\n履约期限：30天", "revision")
    board = ok(req("editor", "GET", api + "/board"))
    assert board["metrics"]["tracks"] == []
    fields = ok(req("admin", "GET", path))["packages"][0]["fields"]
    assert [f["field"] for f in fields] == ["performance_period"]


def test_lot_specific_stage_scoped_anchors_and_legacy_owner(team):
    req, ids = team
    src = source(team, "procurement")
    base = capture(req, src, "采购公告", "base", IDENTITY + "包号：01\n采购标的：服务器")
    software = capture(req, src, "采购公告", "software", IDENTITY + "包号：02\n采购标的：知识库")
    api = f"/api/commercial/spaces/{ids['space']}/radar-work"
    base_url, software_url = (api + "/signals/" + s["id"] for s in (base, software))
    ok(req("admin", "POST", base_url + "/actions", dict(action="claim", expected_revision=0, idempotency_key="claim")))
    ok(req("admin", "POST", software_url + "/actions", dict(action="claim", expected_revision=0, idempotency_key="claim")))
    mixed = capture(req, src, "各包进展", "mixed", IDENTITY.replace("YJ-630", "yj-630") +
                    "第一包 采购公告\n采购标的：服务器\n第二包 终止公告\n采购标的：知识库")
    hard = ok(req("admin", "GET", base_url))
    soft = ok(req("admin", "GET", software_url))
    assert not hard["change_pending"] and soft["changed_signal_ids"] == [mixed["id"]]
    assert hard["related"][0]["relation"] == "invitation" and soft["related"][0]["relation"] == "termination"
    rows = ok(req("admin", "GET", api + "/board"))["rows"]
    assert [r["change_pending"] for r in rows if r["signal_id"] == base["id"]] == [False]
    field = soft["packages"][0]["fields"][0]
    cmd = dict(action="annotate", check="scope", role="presales", span_id=field["span_id"],
               evidence_id=soft["evidence_id"], note="软件包需要确认部署方式", expected_revision=1, idempotency_key="annotate")
    assert req("editor", "POST", software_url + "/actions", {**cmd, "span_id":str(uuid4())}).status_code == 422
    ok(req("editor", "POST", software_url + "/actions", cmd))
    history = ok(req("editor", "GET", software_url))["history"]
    assert history[-1]["check"] == "scope" and history[-1]["span_id"] == field["span_id"]
    capture(req, src, "采购公告", "software", IDENTITY + "包号：02\n采购标的：知识库升级", "update")
    assert req("editor", "POST", software_url + "/actions", {**cmd, "expected_revision":2, "idempotency_key":"new"}).status_code == 409
    assert ok(req("editor", "POST", software_url + "/actions", cmd))["work_revision"] == 2
    # An assignment made in the pre-existing inbox supersedes the former holder.
    ok(req("admin", "POST", f"/api/commercial/signal-inbox/{software['id']}/triage",
           dict(expected_revision=1, idempotency_key="legacy", status="assigned", owner_id=ids["editor"], reason="售前接手")))
    assert ok(req("editor", "GET", software_url))["owner_id"] == ids["editor"]
    assert req("admin", "POST", software_url + "/actions", dict(action="return", expected_revision=2, idempotency_key="old", note="撤回")).status_code == 403


def test_review_notes_cannot_be_inferred_from_team_archive(team):
    import json
    from io import BytesIO
    from zipfile import ZipFile

    req, ids = team
    src = source(team, "procurement")
    notice = capture(req, src, "采购公告", "blind", BODY)
    api = f"/api/commercial/spaces/{ids['space']}/radar-work"
    path = api + "/signals/" + notice["id"]
    cmd = dict(action="review", expected_revision=0, role="presales", track="A", verdict="irrelevant",
               note="本轮判断仅云端部署不可行", idempotency_key="unrevealed")
    ok(req("editor", "POST", path + "/actions", cmd))
    ok(req("editor", "POST", path + "/actions", dict(action="annotate", expected_revision=1, role="presales",
                                                      note="常规交接可见", idempotency_key="ordinary")))
    # A sales assessment for a different track does not unseal this vote.
    ok(req("admin", "POST", path + "/actions", {**cmd, "role":"sales", "track":"B",
                                               "note":"不同赛道", "expected_revision":2}))
    detail = ok(req("admin", "GET", path))
    assert detail["history"][0]["verdict"] is None and detail["history"][0]["note"] == ""
    assert detail["history"][1]["note"] == "常规交接可见"

    def archive_notes():
        res = req("admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive")
        assert res.is_success
        with ZipFile(BytesIO(res.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            rows = [r for r in manifest["objects"] if r["kind"] == "r10_radar_work"]
            contents = []
            for row in rows:
                blob = row["views"][ids["admin"]]
                member = next(n for n in archive.namelist() if n.split("/")[-1].split(".")[0] == blob)
                contents.append(json.loads(archive.read(member))["data"])
            return contents

    assert all(e.get("note") != cmd["note"] for e in archive_notes())
    ok(req("admin", "POST", path + "/actions", {**cmd, "role":"sales", "track":"A",
                                               "note":"销售复核", "expected_revision":3, "idempotency_key":"pair"}))
    revealed = ok(req("admin", "GET", path))["history"][0]
    assert revealed["note"] == cmd["note"] and revealed["verdict"] == cmd["verdict"]
    assert any(e.get("note") == cmd["note"] for e in archive_notes())


def test_explicit_project_wide_termination_and_title_lot(team):
    req, ids = team
    src = source(team, "procurement")
    first = capture(req, src, "第一包采购公告", "first", IDENTITY + "采购标的：算力设备")
    api = f"/api/commercial/spaces/{ids['space']}/radar-work"
    path = api + "/signals/" + first["id"]
    assert ok(req("admin", "GET", path))["packages"][0]["lot"] == "一"
    ok(req("admin", "POST", path + "/actions", dict(action="claim", expected_revision=0, idempotency_key="claim")))
    unrelated = capture(req, src, "第三包终止公告", "unrelated", IDENTITY + "采购标的：网关")
    unknown = capture(req, src, "终止公告", "unknown", IDENTITY + "示例：本项目全部标包均终止")
    cancelled = capture(req, src, "终止公告", "all", IDENTITY + "本项目全部标包均终止。")
    changes = ok(req("admin", "GET", api + "/board"))["notifications"]
    assert len(changes) == 1 and [row["signal_id"] for row in changes[0]["changes"]] == [cancelled["id"]]
    detail = ok(req("admin", "GET", path))
    assert {r["signal_id"] for r in detail["related"]} == {cancelled["id"]}
    assert detail["related"][0]["all_lots"]
