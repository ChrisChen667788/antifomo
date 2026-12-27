"""Synthetic commercial screening, no live requests or external writes."""
from datetime import datetime
import json
from pathlib import Path

import pytest
from app.services.commercial_track_reasons import classify, terms
from app.services.commercial_track_subscriptions import Definition
from app.services.commercial_track_screening import inspect_lot, review_flags, route, time_window
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import team as team
from test_r12_radar import db_factory, due
from test_r15_manifest import fixture, run
from test_r15_reasons import original


def notice(body):
    return dict(revision_id="v1", spans=original("v1", "招标公告", body)["source_spans"])


def test_2168_separates_lots_and_verifies_clauses():
    doc = ("本项目不接受联合体投标。\n包号：01\n采购标的：知识库软件，不含服务器\n无需提供原厂授权。\n"
           "包号：02\n采购标的：服务器与应用软件\n须整包响应，投标人须提供原厂授权。")
    source = notice(doc)
    source["spans"].append(dict(revision_id="v0", text="不得分包"))
    a, b = (inspect_lot(source, n) for n in ["01", "02"])
    assert a["kind"] == "software" and a["checks"] == ["no_joint"]
    assert b["kind"] == "mixed" and b["checks"] == ["bundle", "authorization", "no_joint"]
    for e in b["evidence"]:
        assert e["revision_id"] == "v1" and doc[e["offset"]:].startswith(e["quote"])
    assert inspect_lot(source, "03")["ambiguous"]
    assert not inspect_lot(source, "")["evidence"]


@pytest.mark.parametrize("line,expected", [
    ("采购标的：设备及系统集成", "hardware"),
    ("采购标的：服务器，不含软件", "hardware"),
    ("采购标的：服务器运维", "unknown"),
    ("技术要求：知识库平台，另购服务器", "mixed"),
    ("项目背景：知识库", "unknown"),
])
def test_2168_negations_and_no_invented_lots(line, expected):
    assert inspect_lot(notice(line), None)["kind"] == expected


@pytest.mark.parametrize("subject,reason", [
    ("AI 科研数据库年度订阅", "content_only"),
    ("期刊数据库采购及知识库平台建设", None),
    ("服务器与配套系统集成", "hardware_only"),
    ("系统集成服务", "integration_only"),
    ("智能客服系统开发", None),
    ("家具采购", "scope_unclear"),
])
def test_2169_noise_diversion_without_hiding_evidence(subject, reason):
    lot = inspect_lot(notice(f"采购标的：{subject}"), None)
    assert review_flags(lot, []) == ([reason] if reason else [])
    assert "buyer_only" in review_flags(lot, [dict(fields=["purchaser"])])
    assert "buyer_only" not in review_flags(lot, [dict(fields=["purchaser", "subject"])])


def test_2169_missing_or_ambiguous_original():
    assert review_flags(inspect_lot(notice("项目背景：知识库软件"), None), []) == ["missing_scope"]
    assert review_flags(inspect_lot(notice("包号：1\n采购标的：软件"), None), []) == ["unbound_lot"]



@pytest.mark.parametrize("deadline,window,expected", [
    ("2026-01-01T10:00:00+08:00", "expired", "closed"),
    ("2026-01-02T02:00:00Z", "within24", "urgent"),
    ("2026-01-04T10:00", "within72", "urgent"),
    ("2026-01-04T10:01", "later", "ready"),
    ("2026-01-01", "date_only", "verify"),
    ("2025-12-31", "expired", "closed"),
    ("时间未定", "unknown", "verify"),
])
def test_2170_cutoff_at_local_clock(deadline, window, expected):
    now = datetime.fromisoformat("2026-01-01T02:00:00+00:00")
    assert time_window(deadline, now) == window
    lot = inspect_lot(notice("采购标的：软件实施服务"), None)
    assert route("invitation", {"priority_review"}, window, lot, []) == expected


def test_2170_controls_overrule_urgency():
    lot = inspect_lot(notice("采购标的：知识库软件与服务器"), None)
    assert route("invitation", {"priority_review"}, "within24", lot, []) == "qualify"
    assert route("invitation", {"priority_review", "manual_review"}, "within24", lot, []) == "verify"
    assert route("invitation", {"review_change"}, "expired", lot, []) == "change"
    assert route("intention", {"track_intention"}, "unknown", lot, []) == "watch"
    assert route("termination", {"archived"}, "unknown", lot, []) == "closed"



def test_2171_group_by_verified_revision_only(team, monkeypatch):
    req, _ = team
    source, path, tid, *_ = fixture(team, monkeypatch, count=2)
    url = path.removesuffix("/coverage-periods") + "/tracks"
    other = ok(req("admin", "POST", url, dict(name="售前订阅", terms=["知识库"],
                   source_ids=[source["id"]], idempotency_key="presales")))["id"]
    view = url + "?screen_track=" + tid + "&screen_track=" + other
    assert req("external", "GET", view).status_code == 403
    assert req("admin", "GET", view + "&screen_track=" + tid).status_code == 422
    assert all(b["state"] == "unrun" for b in ok(req("admin", "GET", view))["batches"])
    run(team, tid, "one")
    due(source, db_factory())
    run(team, other, "two")
    response = req("editor", "GET", view)
    assert "no-store" in response.headers["cache-control"]
    result = ok(response)
    assert len(result["rows"]) == 1 and result["merged"] == 1, result
    row = result["rows"][0]
    assert row["queue"] == "watch" and row["kind"] == "software"
    assert {m["track"] for m in row["matches"]} == {tid, other}
    restrict(req, source)
    blocked = ok(req("admin", "GET", view))
    assert not blocked["rows"] and all(b["state"] == "changed" for b in blocked["batches"])



def test_2174_reauthorize_export_no_source_fields(team, monkeypatch):
    req, _ = team
    source, path, tid, *_ = fixture(team, monkeypatch, count=2)
    run(team, tid, "one")
    view = path.removesuffix("/coverage-periods") + "/tracks?screen_track=" + tid
    result = ok(req("editor", "GET", view))
    export = view + "&confirm=" + result["snapshot"]
    safe = ok(req("editor", "GET", export))
    assert set(safe) == {"rows", "snapshot"}
    assert safe["rows"] == [dict(ref=result["rows"][0]["ref"], kind="software", queue="watch",
                                  checks=[], flags=[], window="unknown", hits=1)]
    assert req("external", "GET", export).status_code == 403
    assert req("editor", "GET", view + "&confirm=" + "a" * 64).status_code == 409
    due(source, db_factory())
    run(team, tid, "another")
    assert req("editor", "GET", export).status_code == 409
    fresh = ok(req("editor", "GET", view))
    restrict(req, source)
    assert req("editor", "GET", view + "&confirm=" + fresh["snapshot"]).status_code == 409



def test_2167_scenario_preset_is_accepted_by_subscription_and_retrieves_specific_terms():
    preset = json.loads((Path(__file__).resolve().parents[2] / "src/components/commercial/customer-service-track.json").read_text())
    cfg = Definition(name=preset["name"], terms=preset["terms"], synonym_groups=preset["groups"],
                     title_exclusions=preset["skipTitles"], subject_exclusions=[preset["omit"]],
                     source_ids=["9082882b-d646-4f6c-ab38-807c6d0ec59d"], idempotency_key="scenario").model_dump()
    assert len(terms(cfg)) == 24
    for term in ("会话质检", "坐席辅助", "知识中台", "文档解析", "智能工单"):
        doc = original("current", "招标公告", "采购标的：" + term + "应用开发\n投标截止时间：2028年1月1日")
        item, = classify([doc], cfg, 1, "2026-12-07T13:00:00+08:00")
        assert term in item["matched_terms"]
    assert not classify([original("weak", "AI 模型", "采购标的：服务器")], cfg, 1, "2026-12-07T13:00:00+08:00")


def test_2168_repeated_lines_and_late_clauses_retain_exact_offsets():
    line = "采购标的：知识库"
    body = "包号：A\n" + line + "\n包号：B\n" + line + "\n" + ("示例" * 120) + "须提供原厂授权"
    source = dict(revision_id="v", spans=[dict(revision_id="v", id="s", text=body, char_start=0)])
    lot = inspect_lot(source, "B")
    by_code = {e["code"]: e for e in lot["evidence"]}
    assert by_code["software"]["offset"] == body.rfind(line)
    assert "原厂授权" in by_code["authorization"]["quote"]
    for e in lot["evidence"]:
        assert body[e["offset"]:].startswith(e["quote"])


def test_2169_exclusion_is_not_a_closed_announcement_or_content_only_if_implementation_follows():
    lot = inspect_lot(notice("采购标的：文献数据库年度订阅\n实施要求：知识库系统定制"), None)
    assert "content_only" not in review_flags(lot, [])
    assert route("invitation", {"archived"}, "later", lot, ["rule_excluded"]) == "verify"
