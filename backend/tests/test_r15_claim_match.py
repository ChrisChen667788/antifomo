"""Sales sees only authorized entities; identity matching never writes CRM rows."""
from uuid import UUID

from sqlalchemy import func, select

from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.services.commercial_intelligence import valid_uscc
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team
from test_r12_radar import db_factory


def identifier(index):
    body = f"913100000000{index:05}"
    return next(body + ch for ch in "0123456789ABCDEFGHJKLMNPQRTUWXY" if valid_uscc(body + ch))


def evidence(name, code, number="SYN-01", lots=("A", "B")):
    return f"采购人：{name}\n统一社会信用代码：{code}\n项目编号：{number}\n" + "\n".join(
        f"包号：{lot}\n采购标的：知识库软件实施" for lot in lots
    )


def account(team, signal, name, key, code=None, **params):
    req, ids = team
    return ok(req("admin", "POST", "/api/commercial/accounts", {
        "space_id": ids["space"], "name": name, "signal_ids": [signal["id"]],
        "idempotency_key": key,
        **({"identifier_scheme": "cn_uscc", "identifier_value": code} if code else {}), **params,
    }))


def setup(team, with_project=False):
    req, ids = team
    src = source(team, "procurement")
    name = "合成数字科技有限公司"
    signal = capture(req, src, "公开招标公告", "first", evidence(name, identifier(1)))
    acc = account(team, signal, name, "acc", identifier(1))
    if with_project:
        second = capture(req, src, "公开招标公告", "second", evidence(name, identifier(1), "SYN-02"))
        for label, notice in [("甲", signal), ("乙", second)]:
            ok(req("editor", "POST", "/api/commercial/opportunities", {
                "space_id": ids["space"], "account_id": acc["id"], "signal_id": notice["id"],
                "title": "演练项目" + label, "owner_id": ids["editor"], "reason": "内部复核",
                "next_action": "确认验收标准", "idempotency_key": "opp" + label,
            }))
    path = f"/api/commercial/spaces/{ids['space']}/radar-work/signals/{signal['id']}"
    return req, ids, src, path, signal, acc


def match(req, path, acc, lot="A", action="reuse", opp=None, actor="admin", key="choose"):
    data = ok(req(actor, "GET", path))["identity_match"]
    entry = next(row for row in data["lots"] if row["lot_id"] == lot)
    cmd = {"action": action, "account_id": acc["id"], "lot_id": lot, "opportunity_id": opp,
           "expected_revision": entry["revision"], "token": entry["token"], "idempotency_key": key}
    return req(actor, "POST", path + "/match", cmd)


def test_compare_two_projects_two_lots_and_one_correction(team):
    req, ids, src, path, _, acc = setup(team, True)
    capture(req, src, "更正公告", "change", evidence(acc["name"], identifier(1), lots=("A",)))

    def counts():
        with db_factory()() as db:
            return [db.scalar(select(func.count()).select_from(model)) for model in (CommercialAccount, CommercialOpportunity)]

    assert counts() == [1, 2]
    result = ok(req("admin", "GET", path))["identity_match"]
    assert len(result["match_candidates"]) == 1 and len(result["lots"]) == 2
    candidate = result["match_candidates"][0]
    yes, no = sorted(candidate["projects"], key=lambda row: not row["same_project"])
    assert [p["changed"] for p in yes["lots"]] == [True, False]
    assert all(not p["eligible"] for p in no["lots"])
    assert yes["owner_id"] == ids["editor"]
    assert match(req, path, acc, action="link", opp=no["opportunity_id"]).status_code == 409
    selected = ok(match(req, path, acc, action="link", opp=yes["opportunity_id"]))
    assert selected["data"]["opportunity_id"] == yes["opportunity_id"]
    assert counts() == [1, 2]
    assert ok(req("editor", "GET", path))["identity_match"]["lots"][0]["selection"]["action"] == "link"
    with db_factory()() as db:
        db.get(CommercialAccount, UUID(acc["id"])).revision += 1
        db.commit()
    stale = {"action": "reuse", "account_id": acc["id"], "lot_id": "A", "token": result["lots"][0]["token"],
             "expected_revision": 1, "idempotency_key": "stale"}
    assert req("editor", "POST", path + "/match", stale).status_code == 409


def test_conflicting_strong_names_branch_and_legacy_alias(team):
    req, _, src, path, _, acc = setup(team)
    for i, name in enumerate(("合成数字技术有限公司", "合成数字科技股份有限公司", "合成数字科技有限公司分公司"), 2):
        signal = capture(req, src, "采购公告", f"other-{i}", evidence(name, identifier(i)))
        row = account(team, signal, name, f"company-{i}", identifier(i))
        assert match(req, path, row).status_code == 409
        ok(match(req, path, row, action="verify", key=f"review-{i}"))
    alias = account(team, signal, "合成原名", "legacy", legacy_slug=acc["name"])
    assert match(req, path, alias).status_code == 409
    candidates = ok(req("admin", "GET", path))["identity_match"]["match_candidates"]
    assert candidates[0]["account_id"] == acc["id"]
    assert sum("identifier" in c["conflicts"] for c in candidates) == 3
    assert any("legacy_alias" in c["conflicts"] for c in candidates)
    assert all(not row["merged_into_id"] for row in ok(req("admin", "GET", "/api/commercial/accounts?space_id=" + acc["space_id"])))


def test_external_space_and_restricted_derived_account_never_appear(team):
    req, ids, src, path, _, acc = setup(team)
    external = ok(req("external", "GET", "/api/me"))
    foreign = ok(req("external", "POST", "/api/commercial/accounts", {
        "space_id": external["spaces"][0]["space_id"], "name": acc["name"], "signal_ids": [],
        "idempotency_key": "foreign",
    }))
    response = ok(req("editor", "GET", path))["identity_match"]
    assert len(response["match_candidates"]) == 1 and foreign["id"] not in str(response)
    other = source(team, "company")
    origin = capture(req, other, "采购公告", "other", evidence(acc["name"], identifier(1)))
    other_path = f"/api/commercial/spaces/{ids['space']}/radar-work/signals/{origin['id']}"
    assert len(ok(req("editor", "GET", other_path))["identity_match"]["match_candidates"]) == 1
    restrict(req, src)
    result = ok(req("editor", "GET", other_path))["identity_match"]
    assert not result["match_candidates"] and acc["id"] not in str(result)
