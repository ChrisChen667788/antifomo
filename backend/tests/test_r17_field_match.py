"""2.165.1 CRM associations use the loopback reader and local writes only."""
from app.main import app
from test_commercial_r7_radar import ok, capture, source, project
from test_commercial_r15_crm_match import Reader, candidate, command
from test_r5_commercial_journey import team as team


def test_2165_1_distinguishes_same_name_and_lot_conflicts_even_on_a_partial_page(team, monkeypatch):
    req, ids = team
    opp = project(team, capture(req, source(team, "procurement"), "采购招标公告",
                  "crm-field", "采购人：示例单位。服务范围为数字化应用建设及维护。"))
    url = "/api/commercial/opportunities/" + opp["id"]
    for lot in ("A", "B"):
        ok(req("editor", "POST", url + "/bids", {
            "title": "合成标包" + lot, "package_key": lot, "idempotency_key": lot,
        }))

    reader = Reader(ids["space"])
    reader.items = [candidate(), candidate("alternative"), candidate("first", "A"), candidate("other", "A")]
    monkeypatch.setattr(app.state, "crm_read_adapter", reader, raising=False)

    def check():
        data = ok(req("admin", "POST", url + "/crm-match/query"))
        return {r["external_id"]: r for r in data["items"]}, [c["status"] for c in data["coverage"]]

    def save(row):
        return req("admin", "POST", url + "/crm-match/decision", command(row).model_dump(mode="json"))

    rows, progress = check()
    assert progress == ["blocked", "missing"]
    assert rows["first"]["blockers"] == ["parent_pending"]
    assert rows["one"]["alternatives"] == rows["alternative"]["alternatives"] == 1
    assert rows["one"]["needs_ops"]
    ok(save(rows["one"]))
    rows, progress = check()
    assert progress == ["pending", "missing"]
    assert "local_taken" in rows["alternative"]["blockers"]
    assert save(rows["alternative"]).status_code == 409
    ok(save(rows["first"]))
    rows, progress = check()
    assert progress == ["verified", "missing"]
    assert rows["first"]["verified_now"]
    assert rows["other"]["blockers"] == ["local_taken"] and not rows["other"]["can_confirm"]
    reader.items = [candidate("alternative"), candidate("other", "A"), candidate("first", "A")]
    rows, progress = check()
    assert progress == ["blocked", "missing"]
    assert not rows["first"]["verified_now"] and rows["first"]["state"] == "confirmed"
    assert rows["first"]["blockers"] == ["parent_pending"]
    assert rows["alternative"]["blockers"] == ["local_taken"]
    assert reader.writes == 0
