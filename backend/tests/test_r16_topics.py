"""2.160.2 isolated, paired lead review and source-local scope evidence."""
from app.services.commercial_track_reasons import classify
from test_r15_reasons import AT, CFG, original
from test_r15_trial import Trial
from test_r5_commercial_journey import team as team
from test_r15_manifest import fixture, run
from test_commercial_r7_radar import ok


def test_topic_qualification_proof_scope_and_policy_are_separate():
    doc = original("d", "深圳企业招标公告", (
        "采购人：合成客户\n包号：01\n采购标的：智能检索软件\n资格要求：须提供服务证明\n"
        "投标截止时间：2028年1月4日 10:00\n包号：02\n采购标的：知识库设备租赁\n资格要求：须提供租赁许可"
    ))
    rule = {**CFG, "regions":["深圳"], "subject_exclusions":["设备租赁"], "synonym_groups":["知识库=智能检索"]}
    items = {r["package_id"]: r for r in classify([doc],rule,4,AT)}
    assert not items["01"]["excluded"] and items["02"]["excluded"]
    first = items["01"]
    assert first["materials"] == first["qualification"]
    assert first["materials"][0]["quote"] == "资格要求：须提供服务证明"
    assert first["reasons"][0]["term_group"] == "知识库"
    assert not classify([doc],{**rule, "regions":["杭州"]},4,AT)
    policy = original("p","深圳知识库申报指引","适用条件：具备软件实施能力\n申报材料：主体证明","policy")
    row = classify([policy],rule,4,AT)[0]
    assert row["stage"] == "policy" and row["disposition"] == "policy_watch"


def test_blind_new_old_yield_and_human_minutes(team):
    trial = Trial(team)
    totals = trial.review(valid=True)
    assert totals["votes"] == 10 and totals["minutes"] == 20 and totals["expired"] == 1
    for label in ["old","new"]:
        assert totals[label+"_valid"] == totals[label+"_false_negative"] == 2
        assert totals[label+"_false_positive"] == 0 and totals[label+"_minutes"] == 8


def test_current_authorized_source_operator_shown_on_run(team, monkeypatch):
    req, ids = team
    src, path, tid, urls, calls, cmd = fixture(team, monkeypatch, 2)
    run(team, tid, "first")
    job = ok(req("editor","GET","/api/commercial/spaces/" + ids["space"] + "/tracks/" + tid + "/runs"))["items"][0]
    assert job["candidates"][0]["source_operator"]


def test_policy_cannot_be_counted_as_a_tender_even_with_two_positive_votes(team):
    from test_commercial_r7_radar import capture, source, today
    req, ids = team
    root = "/api/commercial/spaces/" + ids["space"]
    src = source(team, "policy")
    doc = capture(req, src, "知识库政策通知", "only", "适用条件：知识库实施企业")
    definition = {"name":"政策跟踪","source_ids":[src["id"]],"terms":["知识库"],"idempotency_key":"p-track"}
    track = ok(req("admin","POST",root+"/tracks",definition))
    manifest = ok(req("admin","POST",root+"/coverage-periods",{
        "source_id":src["id"], "start":today().isoformat(), "end":today().isoformat(),
        "expected_urls":[doc["url"]], "manifest_ref":"政策目录", "expected_revision":0,
        "idempotency_key":"p-manifest",
    }))
    endpoint = root+"/coverage/tracks/"+track["id"]+"/trials"
    frozen = ok(req("admin","POST",endpoint,{
        "action":"freeze","manifest_id":manifest["id"],"manifest_revision":manifest["revision"],
        "track_revision":1,"rules":{"aliases":["语义检索"],"regions":[],"exclude_terms":[]},"idempotency_key":"freeze-p",
    }))
    for reviewer in ("admin","editor"):
        frozen = ok(req(reviewer,"POST",endpoint,{
            "action":"vote","trial_id":frozen["id"],"expected_revision":frozen["revision"],
            "sample_key":frozen["items"][0]["key"],"contact":"yes","fit":"yes","minutes":2,"idempotency_key":reviewer,
        }))
    assert frozen["summary"]["policy"] == 1 and not frozen["summary"].get("new_valid")
