"""Role-separated flow, public synthetic snapshots, no network or private credentials."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import enterprise_pursuit as svc
import pytest

ADMIN = "admin"
EDITOR = "editor"
PATH = [
    (ADMIN, "demo"),
    (ADMIN, "assign"),
    (EDITOR, "accept"),
    (EDITOR, "plan"),
    (EDITOR, "complete"),
    (EDITOR, "roles"),
    (EDITOR, "clarify"),
    (EDITOR, "commitment"),
    (EDITOR, "qualify"),
    (ADMIN, "review"),
    (EDITOR, "handoff"),
]


def advance(send, get):
    """Exercise the same authenticated proposals as the editor (send(role,cmd), get(role))."""
    owner = get("editor")["ctx"]["actor"]
    for who, action in PATH:
        view = get(who)
        if action == "demo" and view["state"].get("demo"):
            continue
        cmd = deepcopy(
            next(e["cmd"] for e in view["examples"] if e["cmd"]["action"] == action)
        )
        if action == "assign":
            if cmd["backup"] == owner:
                cmd["backup"] = cmd["owner"]
            cmd["owner"] = owner
        result = send(who, cmd)
        assert result["module"] == "pursuit"
    handed = result["result"]["handoff"]
    assert (
        handed["owner"] == owner
        and not handed["expired"]
        and get(ADMIN)["state"]["handoff"] == handed
    )
    return handed


class Lab:
    def __init__(self):
        self.record = {}
        self.now = datetime(2030, 5, 10, 8, 30, tzinfo=UTC)
        self.tickets = {u: "private-grant-" + u for u in ("admin", "editor", "peer")}
        self.basis = "project-v1"

    def ctx(self, who):
        return {
            "actor": who,
            "region": "SG",
            "space": "space",
            "project": "project",
            "basis": self.basis,
            "now": self.now.isoformat(),
            "editors": list(self.tickets),
            "admins": [ADMIN],
            "_tickets": self.tickets,
        }

    def get(self, role=ADMIN):
        ctx = self.ctx(role)
        view = svc.visible(ctx, self.record)
        return deepcopy(
            {
                "ctx": {"actor": role},
                "state": view,
                "examples": svc.examples(ctx, view),
                "module": "pursuit",
            }
        )

    def send(self, role, cmd):
        out = svc.run(self.ctx(role), self.record, cmd)
        view = self.get(role)
        view["result"] = out
        assert "private-grant" not in json.dumps(view)
        return view

    def cmd(self, action, who=ADMIN, **kw):
        menu = self.get(who)["examples"]
        return {**next(e["cmd"] for e in menu if e["cmd"]["action"] == action), **kw}

    def do(self, action, who=ADMIN, **kw):
        return self.send(who, self.cmd(action, who, **kw))["result"]

    def until(self, action):
        for who, name in PATH:
            if name == action:
                break
            self.do(name, who)
        return self

    def hand(self):
        return svc.bridge(self.ctx(EDITOR), self.record)

    @property
    def active(self):
        return self.record["items"][self.get()["state"]["active"]]


@pytest.fixture()
def lab():
    return Lab().until("assign")


def test_700_ingest_idempotent_and_atomic(lab):
    row = {**svc._row(lab.ctx(ADMIN)), "tender": "BID-002"}
    cmd = {"action": "ingest", "batch": "second", "rows": [row]}
    assert lab.send(EDITOR, cmd)["result"]["added"] == 1
    before = deepcopy(lab.record)
    assert lab.send(EDITOR, cmd)["result"]["replayed"] and lab.record == before
    new = {**row, "tender": "BID-003"}
    with pytest.raises(ValueError):
        lab.send(EDITOR, {**cmd, "rows": [new]})
    for bad in [
        {**row, "published": svc._after(lab.ctx(ADMIN), days=1)},
        {**row, "buyer": "unregistered"},
        {**row, "body": ""},
        {**row, "extra": True},
    ]:
        with pytest.raises(ValueError):
            lab.send(EDITOR, {**cmd, "batch": "bad", "rows": [new, bad]})
        assert lab.record == before


def test_701_allowlist_revocation_and_renewal(lab):
    trusted = svc.DEMO_HOST
    for url in (
        "http://" + trusted + "/demo",
        "https://" + trusted + ".invalid/x",
        "https://guest@" + trusted + "/a",
        "https://" + trusted + "/a?access=redacted",
        "https://" + trusted + "/a#owner",
        "file:///a",
    ):
        with pytest.raises(ValueError):
            lab.do(
                "ingest",
                rows=[{**svc._row(lab.ctx(ADMIN)), "tender": "DX-002", "url": url}],
            )
    body = lab.cmd("source", evidence="b" * 64, enabled=False)
    with pytest.raises(ValueError):
        lab.send(EDITOR, body)
    lab.send(ADMIN, body)
    assert not lab.get()["state"]["rows"][0]["trusted"]
    lab.do("source", evidence="c" * 64)
    assert all(not r["trusted"] for r in lab.get()["state"]["rows"])


def test_702_quote_offsets_and_edition_must_match(lab):
    raw = lab.active["revisions"][0]["data"]["body"]
    args = {"key": "Q1", "text": raw[1:10], "start": 1, "end": 10}
    for wrong in [
        {"end": 11},
        {"text": "替换"},
        {"start": True},
        {"start": -1},
        {"key": "R1"},
    ]:
        with pytest.raises(ValueError):
            lab.do("cite", spans=[{**args, **wrong}])
    with pytest.raises(ValueError):
        lab.do("cite", spans=[args], stamp="0" * 64)
    assert lab.do("cite", spans=[args])["keys"] == ["Q1"]
    assert lab.active["anchors"]["Q1"]["text"] == raw[1:10]
    with pytest.raises(ValueError):
        lab.do("cite", spans=[{**args, "key": "shadow"}])


def test_703_buyer_alias_extension_and_collision(lab):
    lab.do("buyer", aliases=["示范院", "研究一院"])
    with pytest.raises(ValueError):
        lab.do("buyer", code="another", name="研究一 院", aliases=["研究一院"])
    with pytest.raises(ValueError):
        lab.do("buyer", aliases=[])
    entry = {
        **svc._row(lab.ctx(ADMIN)),
        "buyer": "研究一院",
        "lot": "C",
        "url": "https://" + svc.DEMO_HOST + "/third",
    }
    lab.do("ingest", rows=[entry])
    assert lab.active["revisions"][0]["buyer_code"] == "academy"


def test_704_repost_is_not_a_new_lot(lab):
    assert len(lab.record["items"]) == 2
    first = lab.active["id"]
    extra = {
        **svc._row(lab.ctx(ADMIN)),
        "url": "https://" + svc.DEMO_HOST + "/mirror",
        "buyer": "示范院",
    }
    result = lab.do("ingest", rows=[extra])
    assert result["linked"] == 1 and result["ids"] == [first]
    assert len(lab.record["items"]) == 2
    with pytest.raises(ValueError):
        lab.do("ingest", rows=[{**extra, "body": "公告已变更"}])


def test_705_correction_invalidates_previous_evidence_and_history_stays_readable():
    lab = Lab()
    advance(lab.send, lab.get)
    stale = lab.cmd("amend", reason="期限调整")
    bad = deepcopy(stale)
    bad["notice"]["lot"] = "other"
    with pytest.raises(ValueError):
        lab.send(ADMIN, bad)
    stale["notice"].update(
        due=svc._after(lab.ctx(ADMIN), days=8), body="新公告，重新复核服务范围。"
    )
    assert "due" in lab.send(ADMIN, stale)["result"]["changed"]
    assert not lab.hand() and not lab.active["anchors"] and not lab.active["work"]
    prior = lab.do("archive", version=1)
    assert (
        "R1" in prior["archive"]["anchors"]
        and prior["history"][0]["work"]["review"]["decision"] == "bid"
    )
    with pytest.raises(ValueError):
        lab.send(ADMIN, stale)


def test_706_withdrawn_not_revived_by_historical_alias():
    lab = Lab()
    advance(lab.send, lab.get)
    args = lab.cmd("withdraw", reason="采购取消", reference="a" * 64)
    with pytest.raises(ValueError):
        lab.send(EDITOR, args)
    lab.send(ADMIN, args)
    assert not lab.hand() and lab.do("archive")["archive"]["data"]["title"]
    with pytest.raises(ValueError):
        lab.do("ingest", rows=[svc._row(lab.ctx(ADMIN))])
    assert "assign" not in [e["cmd"]["action"] for e in lab.get()["examples"]]


def test_707_cutoff_exact_time_and_dst(lab):
    result = lab.do("window", zone="America/New_York")
    assert (
        result["local"] == "2030-05-20T04:30:00-04:00" and result["seconds"] == 864000
    )
    with pytest.raises(ValueError):
        lab.do("window", zone="unknown/city")
    assign = lab.cmd("assign")
    lab.now += timedelta(days=10)
    assert lab.do("window")["expired"]
    with pytest.raises(ValueError):
        lab.send(ADMIN, assign)


def test_708_local_industry_and_delivery_scope_filter(lab):
    assert lab.do("subscription", areas=["华东"], industries=["教育"])["picked"] == 0
    assert (
        lab.do("subscription", areas=["华南"], industries=["企业数字化"])["picked"] == 0
    )
    assert lab.do("subscription", areas=[], industries=["企业数字化"])["picked"] == 1
    with pytest.raises(ValueError):
        lab.do("subscription", areas=["BEIJING", "Ｂｅｉｊｉｎｇ"])


def test_709_exclusion_overrides_required_and_scored_terms(lab):
    lab.do(
        "keywords",
        must=["软件授权"],
        weights={"建设": 100},
        minimum=1,
        exclude=["免费定制"],
    )
    flags = lab.do("explain")["score"]
    assert (
        not flags["picked"]
        and flags["excluded"] == ["免费定制"]
        and flags["points"] == 100
    )
    lab.do("keywords", must=["未出现的词"])
    assert lab.do("explain")["score"]["missing"] == ["未出现的词"]
    for kw in (
        {"exclude": ["建设"]},
        {"weights": {"建设": -3}},
        {"minimum": 0},
        {"minimum": True},
    ):
        with pytest.raises(ValueError):
            lab.do("keywords", **kw)


def test_710_score_breakdown_preserves_hit_locations_without_double_count(lab):
    lab.do("keywords", weights={"智能": 40, "招标": 20, "GPU": 50}, minimum=75)
    facts = lab.do("explain")["score"]
    assert facts["points"] == 60 and facts["blocked"] == ["score"]
    assert {v["word"]: v["field"] for v in facts["reasons"]} == {
        "智能": "title",
        "招标": "body",
        "GPU": None,
    }


def test_711_independent_override_and_missing_owner_review(lab):
    lab.do("report", EDITOR, valid=False, reason="服务边界不符")
    cmd = lab.cmd("verify", valid=False, reason="确认不符")
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    assert not lab.get()["state"]["rows"][0]["eligible"]
    lab.send(ADMIN, cmd)
    lab.do("open", EDITOR)
    lab.do("report", EDITOR, valid=True, reason="补充核验有效缺口")
    lab.do("open")
    lab.do("verify", valid=True, reason="允许恢复")
    assert lab.get()["state"]["rows"][0]["eligible"]
    lab.tickets[EDITOR] = "changed"
    assert not any(x["eligible"] for x in lab.get()["state"]["rows"])


def test_712_quality_holds_exact_sample_and_shows_missed_and_wrong(lab):
    lab.do("report", EDITOR, valid=True, reason="真实需求")
    lab.do("verify", valid=True, reason="方案匹配")
    lab.do("open", EDITOR)
    lab.do("open")
    lab.do("report", EDITOR, valid=False, reason="非目标")
    lab.do("verify", valid=False, reason="确认非目标")
    prior = deepcopy(lab.record)
    candidate = {
        **svc.DEFAULT_RULES,
        "exclude": [],
        "weights": {"保洁": 100},
        "minimum": 40,
    }
    out = lab.do("quality", candidate=candidate)
    assert out["before"]["tp"] == 1 and out["before"]["tn"] == 1
    assert out["after"]["fp"] == 1 and out["after"]["fn"] == 1
    assert out["after"]["estimated_cny_per_confirmed"] is None
    assert lab.record == prior and out["cohort"] == lab.do("quality")["cohort"]


def test_713_reassign_cancels_old_owner_and_blocks_unavailable_member(lab):
    for wrong in ("unknown", ADMIN):
        with pytest.raises(ValueError):
            lab.do("assign", owner=wrong)
    lab.do("assign")
    old = lab.cmd("accept", EDITOR)
    lab.do("assign", owner="peer", backup=EDITOR, reason="人员调整")
    with pytest.raises(ValueError):
        lab.send(EDITOR, old)
    lab.do("accept", "peer")
    assert lab.active["work"]["job"]["person"]["user"] == "peer"


def test_714_claim_once_or_return_with_reason(lab):
    lab.do("assign")
    cmd = lab.cmd("accept", EDITOR)
    with pytest.raises(ValueError):
        lab.send("peer", cmd)
    with pytest.raises(ValueError):
        lab.do("decline", EDITOR, reason="")
    lab.do("decline", EDITOR, reason="缺可用时间")
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    lab.do("assign")
    lab.send(EDITOR, cmd)
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)


def test_715_timeout_then_single_escalation(lab):
    lab.do("assign", backup="peer")
    claim = lab.cmd("accept", EDITOR)
    lab.now += timedelta(hours=4)
    with pytest.raises(ValueError):
        lab.send(EDITOR, claim)
    cmd = lab.cmd("escalate")
    lab.send(ADMIN, cmd)
    assert lab.active["work"]["job"]["prior"] == EDITOR
    with pytest.raises(ValueError):
        lab.send(EDITOR, claim)
    lab.now += timedelta(hours=3)
    with pytest.raises(ValueError):
        lab.send(ADMIN, cmd)


def test_716_plan_must_precede_close_and_qualification_requires_result():
    lab = Lab().until("complete")
    with pytest.raises(ValueError):
        lab.do("plan", EDITOR, due=svc._after(lab.ctx(EDITOR), days=11))
    lab.now += timedelta(days=2)
    assert lab.do("brief")["brief"]["overdue"] == [1]
    assert lab.do("complete", EDITOR)["late"]
    assert not lab.do("brief")["brief"]["overdue"]


def test_717_role_requires_existing_anchor():
    lab = Lab().until("roles")
    cmd = lab.cmd("roles", EDITOR)
    cmd["roles"]["procurement"]["anchor"] = "absent"
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    assert "roles" not in lab.active["work"]
    lab.do("roles", EDITOR)
    assert not lab.do("brief")["brief"]["missing_roles"]


def test_718_opposition_needs_separate_citation():
    lab = Lab().until("roles")
    cmd = lab.cmd("roles", EDITOR)
    cmd["roles"]["technical"]["stance"] = "opposed"
    lab.send(EDITOR, cmd)
    with pytest.raises(ValueError):
        lab.do(
            "roles",
            EDITOR,
            roles={"technical": dict(cmd["roles"]["technical"], stance="support")},
        )
    with pytest.raises(ValueError):
        lab.do("resolve", EDITOR, anchor="R2", resolution="仅有原文")
    same = lab.active["anchors"]["R2"]
    start = same["start"]
    lab.do(
        "cite",
        EDITOR,
        spans=[
            {
                "key": "overlap",
                "start": start,
                "end": start + 5,
                "text": same["text"][:5],
            }
        ],
    )
    with pytest.raises(ValueError):
        lab.do("resolve", EDITOR, anchor="overlap", resolution="只剪短同一引文")
    lab.do("resolve", EDITOR, anchor="R5", resolution="另有履约凭据")
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    assert not lab.do("brief")["brief"]["unresolved"]
    assert lab.active["work"]["roles"]["technical"]["stance"] == "opposed"


def test_719_interview_agenda_tracks_missing_only():
    lab = Lab().until("clarify")
    assert len(lab.do("brief")["brief"]["questions"]) == 5
    answer = lab.cmd("clarify", EDITOR)["answers"]["need"]
    lab.do("clarify", EDITOR, answers={"need": answer})
    prompts = lab.do("brief")["brief"]["questions"]
    assert len(prompts) == 4 and "need" not in {q["key"] for q in prompts}


def test_720_customer_answers_preserve_evidence_and_reject_unknown_dimensions():
    lab = Lab().until("clarify")
    answers = lab.cmd("clarify", EDITOR)["answers"]
    with pytest.raises(ValueError):
        lab.do("clarify", EDITOR, answers={"unrelated": answers["need"]})
    answers["authority"]["result"] = "pending"
    pending = lab.do("clarify", EDITOR, answers=answers)["remaining"]
    assert [p["key"] for p in pending] == ["authority"]
    assert lab.active["work"]["answers"]["budget"]["anchor"] == "R3"


def test_721_no_unsupported_commitment():
    lab = Lab().until("commitment")
    for missing in ("", None, "missing"):
        with pytest.raises(ValueError):
            lab.do("commitment", EDITOR, anchor=missing)
    assert lab.do("commitment", EDITOR, status="outside", anchor=None)["blocked"]
    assert "commitment" in lab.do("brief")["brief"]["blocks"]
    assert not lab.do("commitment", EDITOR, status="none", anchor=None)["blocked"]


def test_722_preconditions_rechecked_on_submission():
    lab = Lab().until("qualify")
    cmd = lab.cmd("qualify", EDITOR)
    lab.do("plan", EDITOR)
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    lab.do("complete", EDITOR)
    answers = lab.cmd("clarify", EDITOR)["answers"]
    answers["budget"]["result"] = "failed"
    lab.do("clarify", EDITOR, answers=answers)
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    lab.do("clarify", EDITOR, answers={"budget": dict(answers["budget"], result="met")})
    assert lab.do("qualify", EDITOR)["submitted"]


def test_723_separate_authority_and_return_path():
    lab = Lab().until("review")
    proposal = lab.cmd("review")
    for who in ("editor", "peer"):
        with pytest.raises(ValueError):
            lab.send(who, proposal)
    lab.send(ADMIN, {**proposal, "decision": "return", "reason": "新增预算证明"})
    with pytest.raises(ValueError):
        lab.do("qualify", EDITOR, rationale="合成演练 · 五项资格均已确认")
    lab.do("qualify", EDITOR, rationale="已核实预算说明")
    with pytest.raises(ValueError):
        lab.send(ADMIN, proposal)
    lab.do("review")
    assert lab.active["work"]["past"][0]["review"]["reason"] == "新增预算证明"


def test_724_snapshot_expiry_withdrawal_and_actor_revocation():
    lab = Lab()
    proof = advance(lab.send, lab.get)
    assert set(proof) == {"id", "title", "due", "owner", "stamp", "expired"}
    assert proof == lab.hand()
    assert svc.bridge(dict(lab.ctx(EDITOR), region="GB"), lab.record) is None
    lab.now += timedelta(days=10)
    assert lab.hand() == {**proof, "expired": True}
    for user in (ADMIN, EDITOR):
        original = lab.tickets[user]
        lab.tickets[user] = "regrant"
        assert lab.hand() is None
        lab.tickets[user] = original
    lab.basis = "changed"
    assert lab.hand() is None
    lab.basis = "project-v1"
    lab.do("withdraw", reference="7" * 64, reason="已撤回")
    assert lab.hand() is None


def test_710_acronyms_inside_unrelated_words_and_cjk_adjacency(lab):
    initial = svc._row(lab.ctx(ADMIN))
    rows = [
        {**initial, "title": "Retail data", "body": "Brain training", "lot": "en"},
        {**initial, "title": "ＡＩ平台", "body": "平台", "lot": "zh"},
    ]
    lab.do("ingest", rows=rows)
    lab.do("keywords", weights={"AI": 40}, minimum=40, exclude=[])
    seen = {r["data"]["lot"]: r["score"]["picked"] for r in lab.get()["state"]["rows"]}
    assert not seen["en"] and seen["zh"]


def test_711_lost_reviewer_grant_allows_new_independent_report(lab):
    lab.do("report", EDITOR, valid=False, reason="服务边界不符")
    lab.tickets.pop(EDITOR)
    actions = {e["cmd"]["action"] for e in lab.get()["examples"]}
    assert "verify" not in actions and "report" in actions
    lab.do("report", ADMIN, valid=True, reason="原报告已失效")
    lab.do("verify", "peer", valid=True, reason="已核准服务范围")
    assert lab.get()["state"]["rows"][0]["eligible"]


def test_724_recall_is_deliberate_and_not_a_source_withdrawal():
    lab = Lab()
    stamp = advance(lab.send, lab.get)["stamp"]
    cmd = lab.cmd("recall", reason="停止应标，仅保留原公告")
    assert cmd["stamp"] == stamp
    with pytest.raises(ValueError):
        lab.send(EDITOR, cmd)
    with pytest.raises(ValueError):
        lab.send(ADMIN, {**cmd, "stamp": "f" * 64})
    lab.send(ADMIN, cmd)
    assert lab.hand() is None
    assert lab.active["history"][0]["work"]["release"]["stamp"] == stamp
    assert lab.do("assign")["owner"] == EDITOR
    with pytest.raises(ValueError):
        lab.send(ADMIN, cmd)


def test_715_two_person_team_requires_reassignment_before_independent_review(lab):
    del lab.tickets["peer"]
    assign = lab.cmd("assign")
    assert assign["owner"] == EDITOR and assign["backup"] == ADMIN
    with pytest.raises(ValueError):
        lab.send(ADMIN, {**assign, "owner": ADMIN, "backup": EDITOR})
    lab.send(ADMIN, assign)
    old_claim = lab.cmd("accept", EDITOR)
    lab.now += timedelta(hours=4)
    escalation = lab.cmd("escalate")
    assert lab.send(ADMIN, escalation)["result"] == {
        "needs_reassignment": True,
        "manager": ADMIN,
    }
    assert lab.active["work"]["job"]["person"]["user"] == EDITOR
    for actor, cmd in ((ADMIN, escalation), (ADMIN, old_claim), (EDITOR, old_claim)):
        with pytest.raises(ValueError):
            lab.send(actor, cmd)
    assert all(
        e["cmd"]["action"] not in ("accept", "decline", "escalate", "qualify")
        for e in lab.get(EDITOR)["examples"]
    )
    lab.do("assign", reason="重新安排首访")
    assert lab.active["history"][-1]["work"]["job"]["needs_reassignment"]
    for who, action in PATH[2:]:
        lab.do(action, who)
    assert lab.hand()["owner"] == EDITOR


def test_723_third_editor_can_take_over_with_distinct_approval(lab):
    job = lab.cmd("assign")
    assert job["backup"] == "peer"
    lab.send(ADMIN, job)
    lab.now += timedelta(hours=4)
    assert lab.do("escalate", "peer") == {"new_owner": "peer"}
    for who, action in PATH[2:]:
        lab.do(action, "peer" if who == EDITOR else who)
    assert lab.hand()["owner"] == "peer"
    assert lab.active["work"]["review"]["by"]["user"] == ADMIN


def test_720_partial_answers_persist_across_refresh_without_touching_prior_evidence():
    lab = Lab().until("clarify")
    answers = lab.cmd("clarify", EDITOR)["answers"]
    lab.do("clarify", EDITOR, answers={"need": answers["need"]})
    first = deepcopy(lab.active["work"]["answers"]["need"])
    row = lab.get(EDITOR)["state"]["rows"][0]
    assert len(row["brief"]["questions"]) == 4
    assert set(row["work"]["answers"]) == {"need"}
    lab.now += timedelta(minutes=5)
    lab.do("clarify", EDITOR, answers={"timing": answers["timing"]})
    row = lab.get(EDITOR)["state"]["rows"][0]
    assert row["work"]["answers"]["need"] == first
    assert row["work"]["answers"]["timing"]["at"] != first["at"]
    assert {q["key"] for q in row["brief"]["questions"]} == {
        "access",
        "budget",
        "authority",
    }
    assert "clarification" in row["brief"]["blocks"]
