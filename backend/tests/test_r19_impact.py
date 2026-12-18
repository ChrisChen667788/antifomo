from datetime import timedelta
from uuid import uuid4

from test_commercial_r12_success import setup_plan
from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from app.services.commercial_r12_success import business_date


def command(row, **kw):
    return dict(expected_revision=row["revision"], idempotency_key=str(uuid4()), **kw)


def observation(offset):
    return dict(
        action="observe",
        observed_on=str(business_date() - timedelta(days=offset)),
        active=8,
        eligible=10,
        successful=49,
        requests=50,
        evidence="隔离计量台账",
    )


def prepare(roles):
    call, ids, *_ = roles
    base, row = setup_plan(roles)
    path = base + "/" + row["id"]
    for fields in (dict(action="targets", adoption=70, reliability=90), observation(5), observation(3)):
        row = call("service", "POST", path, command(row, **fields))
    sample = dict(
        process="逐包核对",
        baseline=observation(5)["observed_on"],
        observed=observation(3)["observed_on"],
        reference="脱敏计时批次 E-07",
        definition="同口径核验并含退回耗时",
        same_scope=True,
        hourly_fen=12000,
        cost_fen=36000,
        volume=60,
        pairs=[
            dict(key="A", before=30, after=10, rework=2, quality="met"),
            dict(key="B", before=30, after=32, rework=2, quality="met"),
            dict(key="C", before=30, after=24, rework=1, quality="met"),
        ],
    )
    return call, ids, path, row, sample


def preview(call, path, row, sample, code=200, name="delivery"):
    return call(
        name, "POST", path + "/impact", dict(expected_revision=row["revision"], sample=sample), code
    )


def test_240_preview_validation_and_241_net(roles):
    call, ids, path, row, sample = prepare(roles)
    preview(call, path, row, sample, 403, "editor")
    for patch in [
        dict(same_scope=False),
        dict(reference=" "),
        dict(hourly_fen=0),
        dict(volume=2),
        dict(pairs=[sample["pairs"][0], dict(sample["pairs"][0], key="a")]),
        dict(pairs=[sample["pairs"][0], dict(sample["pairs"][1], before=0)]),
    ]:
        preview(call, path, row, {**sample, **patch}, 422)
    preview(call, path, row, dict(sample, baseline=observation(8)["observed_on"]), 409)
    result = preview(call, path, row, sample)
    sums = result["stats"]
    assert (sums["credit"], sums["median"], sums["slower"], sums["without_best"]) == (19, 5, 1, 1)
    assert sums["scenarios"][-1] == dict(share=100, gross_fen=76000, net_fen=40000, break_even=29)
    assert sums["scenarios"][0]["gross_fen"] == 7000
    call(
        "service",
        "POST",
        path,
        command(
            row, action="impact_submit", sample=dict(sample, volume=80), fingerprint=result["fingerprint"]
        ),
        409,
    )


def test_242_submit_review_243_export_and_supersede(roles):
    call, ids, path, row, sample = prepare(roles)
    calc = preview(call, path, row, sample)
    cmd = command(row, action="impact_submit", sample=sample, fingerprint=calc["fingerprint"])
    submitted = call("delivery", "POST", path, cmd)
    assert submitted["impact"]["state"] == "pending" and "impact_trials" not in submitted["data"]
    param = dict(trial_revision=submitted["revision"], reason="核对抽样台账")
    confirm = command(submitted, action="impact_confirm", **param)
    call("delivery", "POST", path, confirm, 403)
    call("editor", "POST", path, {**confirm, "trial_revision": 2}, 409)
    checked = call("editor", "POST", path, confirm)
    assert checked["impact"]["state"] == "confirmed" and not checked["data"].get("value")
    assert "核对抽样台账" not in str(checked["data"])
    assert checked["impact"]["latest"]["review"]["reason"] == "核对抽样台账"
    assert call("delivery", "POST", path, cmd)["revision"] == checked["revision"]
    url = path + "/impact?expected_revision="
    report = call("editor", "GET", url + str(checked["revision"]))
    assert report["credit"] == 19 and "E-07" not in str(report) and "hourly_fen" not in report
    call("editor", "GET", url + str(submitted["revision"]), code=409)
    observed = command(checked, **observation(0))
    changed = call("service", "POST", path, observed)
    assert changed["impact"]["state"] == "stale"
    call("editor", "GET", url + str(changed["revision"]), code=409)


def test_242_calendar_reversion_replay_and_quality(roles):
    call, _, path, row, sample = prepare(roles)
    term = dict(
        action="calendar",
        expires_on=str(business_date() + timedelta(days=180)),
        notice_days=10,
        lead_days=20,
        reference="合成条款",
    )
    row = call("service", "POST", path, command(row, **term))
    value = preview(call, path, row, sample)
    pending = call(
        "delivery",
        "POST",
        path,
        command(row, action="impact_submit", sample=sample, fingerprint=value["fingerprint"]),
    )
    checked = call(
        "editor",
        "POST",
        path,
        command(pending, action="impact_confirm", trial_revision=pending["revision"], reason="已检查"),
    )
    step = command(checked, **dict(term, notice_days=15))
    shifted = call("service", "POST", path, step)
    reverted = call("service", "POST", path, command(shifted, **term))
    assert reverted["impact"]["state"] == "stale"
    assert call("service", "POST", path, step)["revision"] == reverted["revision"]
    bad = dict(observation(0), successful=0)
    latest = call("service", "POST", path, command(reverted, **bad))
    preview(call, path, latest, dict(sample, observed=bad["observed_on"]), 422)


def test_241_rework_242_quality_and_243_intervention(roles):
    call, ids, path, row, sample = prepare(roles)
    sample["pairs"][0]["quality"] = "failed"
    calc = preview(call, path, row, sample)
    assert calc["stats"]["credit"] == 1 and calc["stats"]["scenarios"][0]["break_even"] is None
    check = call(
        "service",
        "POST",
        path,
        command(row, action="impact_submit", sample=sample, fingerprint=calc["fingerprint"]),
    )
    details = dict(trial_revision=check["revision"], reason="质量没有达标")
    call("editor", "POST", path, command(check, action="impact_confirm", **details), 409)
    back = call("editor", "POST", path, command(check, action="impact_return", **details))
    values = dict(
        action="impact_improve",
        owner_id=ids["delivery"],
        measure="复核退回样本",
        due_on=str(business_date()),
        trial_revision=check["revision"],
    )
    changed = call("service", "POST", path, command(back, **values))
    assert changed["impact"]["latest"]["intervention_id"] == changed["data"]["interventions"][-1]["id"]
    assert "干预措施尚未全部验真" in changed["blocking"]
    call("service", "POST", path, command(changed, **values), 409)


def test_242_revoke_and_withdraw(roles):
    call, ids, path, row, sample = prepare(roles)
    calc = preview(call, path, row, sample)
    cmd = command(row, action="impact_submit", sample=sample, fingerprint=calc["fingerprint"])
    sent = call("delivery", "POST", path, cmd)
    reason = command(sent, action="impact_withdraw", reason="重核", trial_revision=sent["revision"])
    call("service", "POST", path, reason, 403)
    pulled = call("delivery", "POST", path, reason)
    assert pulled["impact"]["state"] == "withdrawn"
    source = roles[4]
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["source_id"],
        {**info["config"], "expected_revision": info["revision"], "access_revoked": True},
    )
    err = call("editor", "GET", path + "/impact?expected_revision=" + str(pulled["revision"]), code=403)
    assert "E-07" not in str(err)
    preview(call, path, pulled, sample, 403)
