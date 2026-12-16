"""Synthetic entities, source-bound evidence, regional and expiry counterexamples."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


from app.services import commercial_policy_checks as checks
from test_commercial_r7_radar import capture, ok, ref, restrict, source
from test_r5_commercial_journey import sample_opportunity, team as team


def policy_case(team, monkeypatch):
    req, people = team
    _, opp = sample_opportunity(team)
    base = "/api/commercial/opportunities/" + opp["id"]
    clock = [datetime(2027, 2, 1, 23, 59, tzinfo=ZoneInfo("Asia/Shanghai"))]
    monkeypatch.setattr(checks, "now", lambda: clock[0])
    law = source(team, "policy")
    criteria = {
        "subject": "独立法人可申请",
        "region": "本地注册，排除异地分支",
        "industry": "支持软件服务",
        "materials": "需交法人证照",
        "window": "北京时间 2027-01-10 至 2027-02-01",
    }
    policy = capture(
        req, law, "软件行业扶持", "period", "\n".join(criteria.values()) + "\n政策有效至 2027-03-03"
    )
    supplier = source(team, "company")
    proof = {}
    accounts = {"合成工厂": opp["account_id"]}
    for index, (name, description) in enumerate(
        [
            ("合成工厂", "本地注册，独立法人，软件服务，证照齐全"),
            ("合成分公司", "异地分支，软件服务，证照齐全"),
            ("合成子公司", "本地注册，独立法人，软件服务，待核文件"),
        ]
    ):
        proof[name] = capture(
            req, supplier, "客户资质", f"proof-{index}", f"申报主体：{name}\n{description}"
        )
        if index:
            accounts[name] = ok(
                req(
                    "editor",
                    "POST",
                    "/api/commercial/accounts",
                    {
                        "space_id": people["space"],
                        "name": name,
                        "parent_id": opp["account_id"],
                        "idempotency_key": f"child-{index}",
                    },
                )
            )["id"]

    def packet(name="合成工厂"):
        rows = []
        for dim, phrase in criteria.items():
            p = ref(policy, phrase)
            row = dict(
                dimension=dim, reason=f"{name}已核对", state="met", quote=p["quote"], span_id=p["span_id"]
            )
            if dim != "window":
                if name == "合成子公司" and dim == "materials":
                    row.update(state="unknown", owner_id=people["editor"])
                elif name == "合成分公司" and dim in ("subject", "region"):
                    row.update(state="failed", counter_refs=[ref(proof[name], "软件服务")])
                else:
                    row["proof_refs"] = [ref(proof[name], "软件服务")]
            rows.append(row)
        return dict(
            applicant_id=accounts[name],
            applicant_revision=1,
            subject=name,
            signal_id=policy["id"],
            revision_id=policy["revision_id"],
            region="异地" if name == "合成分公司" else "本地",
            industry="软件",
            as_of="2027-02-01",
            criteria=rows,
            window_start="2027-01-10",
            window_end="2027-02-01",
            valid_until="2027-03-03",
            valid_span_id=ref(policy, "有效")["span_id"],
            window_tz="Asia/Shanghai",
            idempotency_key=name,
        )

    def action(row):
        return dict(
            check_id=row["id"],
            owner_id=people["editor"],
            disposition="pursue",
            next_step="确认材料",
            expected_revision=0,
            idempotency_key="pursue-" + row["id"],
        )

    return (
        req,
        people,
        base + "/policy-checks",
        base + "/policy-opportunity-actions",
        clock,
        packet,
        action,
        proof,
        supplier,
        law,
        policy,
    )


def test_three_applicants_contradiction_and_deadline(team, monkeypatch):
    req, people, url, actions, clock, packet, action, proof, *_ = policy_case(team, monkeypatch)
    for invalid, code in [
        ({"applicant_revision": 2}, 409),
        ({"window_tz": "UTC"}, 422),
        ({"subject": "别的主体"}, 409),
        ({"window_end_time": "10:00"}, 422),
        ({"valid_until": "2027-02-01"}, 422),
    ]:
        assert req("editor", "POST", url, {**packet(), **invalid}).status_code == code
    for changes in [
        {"proof_refs": []},
        {"counter_refs": [ref(proof["合成工厂"], "软件服务")]},
        {"proof_refs": [ref(proof["合成分公司"], "软件服务")]},
        {"state": "unknown", "owner_id": None},
    ]:
        body = packet()
        body["criteria"][0].update(changes)
        assert req("editor", "POST", url, body).status_code == 422
    rows = [ok(req("editor", "POST", url, packet(name))) for name in proof]
    assert [r["data"]["outcome"] for r in rows] == [
        "ready_for_review",
        "not_applicable",
        "needs_verification",
    ]
    assert all(len(r["data"]["criteria"]) == 5 for r in rows)
    assert rows[2]["data"]["criteria"][3]["assignment_id"]
    assert rows[2]["data"]["criteria"][3]["owner_id"] == people["editor"]
    assert proof["合成工厂"]["id"] not in str(rows[1])
    assert len(ok(req("editor", "GET", url))["applicants"]) == 3
    for row in rows[1:]:
        assert req("editor", "POST", actions, action(row)).status_code == 409
    old = packet()
    for k in ("applicant_id", "applicant_revision", "window_tz"):
        old.pop(k)
    for criterion in old["criteria"]:
        criterion.pop("proof_refs", None)
    historic = ok(req("editor", "POST", url, {**old, "idempotency_key": "legacy"}))
    assert historic["data"]["outcome"] == "needs_verification"
    assert req("editor", "POST", actions, action(historic)).status_code == 409
    ok(req("editor", "POST", actions, action(rows[0])))
    clock[0] += timedelta(minutes=1)
    assert req("editor", "POST", actions, action(rows[0])).status_code == 409
    assert not any(r["status"] == "eligible" for r in ok(req("editor", "GET", actions))["items"])


def test_policy_correction_partial_review_and_proof_revocation(team, monkeypatch):
    req, people, url, actions, _, packet, action, proof, supplier, law, policy = policy_case(
        team, monkeypatch
    )
    old = ok(req("editor", "POST", url, packet()))
    changed = capture(
        req,
        law,
        "软件行业扶持",
        "period",
        "\n".join(s["text"] for s in policy["spans"] if "证照" not in s["text"]),
        "new-law",
    )
    assert req("editor", "POST", actions, action(old)).status_code == 409
    body = {
        **packet(),
        "revision_id": changed["revision_id"],
        "idempotency_key": "revision-2",
        "expected_revision": 1,
        "valid_span_id": ref(changed, "有效")["span_id"],
    }
    for c in body["criteria"]:
        if c["dimension"] == "materials":
            c.update(state="unknown", span_id=None, quote=None, owner_id=people["editor"], proof_refs=[])
        else:
            c["span_id"] = ref(changed, c["quote"])["span_id"]
    assert req("editor", "POST", url, body).status_code == 409
    for c in body["criteria"]:
        c["reconfirmed"] = True
    newer = ok(req("editor", "POST", url, body))
    assert newer["id"] == old["id"] and newer["revision"] == 2
    assert newer["data"]["outcome"] == "needs_verification"
    assert req("editor", "POST", actions, action(newer)).status_code == 409
    restrict(req, supplier)
    for path in (url, actions):
        response = req("editor", "GET", path)
        assert not ok(response)["items"] and "证照齐全" not in response.text
    assert req("editor", "POST", url, body).status_code in (403, 404)
    assert req("editor", "POST", actions, action(old)).status_code == 404
    assert req("external", "GET", url).status_code == 403


def test_precise_cutoff_and_subject_source_drift(team, monkeypatch):
    req, _, url, actions, clock, packet, action, _, supplier, law, policy = policy_case(team, monkeypatch)
    clock[0] = clock[0].replace(hour=16, minute=59)
    revised = capture(
        req,
        law,
        "软件行业扶持",
        "period",
        "\n".join(s["text"].replace("至 2027-02-01", "至 2027-02-01 17:00") for s in policy["spans"]),
        "timed",
    )
    body = {
        **packet(),
        "revision_id": revised["revision_id"],
        "valid_span_id": ref(revised, "有效")["span_id"],
    }
    for c in body["criteria"]:
        anchor = ref(revised, c["quote"])
        c.update(quote=anchor["quote"], span_id=anchor["span_id"])
    assert req("editor", "POST", url, body).status_code == 422
    ready = ok(req("editor", "POST", url, {**body, "window_end_time": "17:00"}))
    ok(req("editor", "POST", actions, action(ready)))
    clock[0] += timedelta(minutes=2)
    assert req("editor", "POST", actions, action(ready)).status_code == 409
    capture(req, supplier, "客户资质", "proof-0", "申报主体：合成工厂\n撤回了旧资质。", "proof-correction")
    latest = req("editor", "GET", url)
    assert ok(latest)["items"][0]["status"] == "recheck"
    assert "证照齐全" not in latest.text
