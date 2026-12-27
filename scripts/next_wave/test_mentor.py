import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mentor import STEPS, load, train
from mentor_case import Case, case_review, example_case
from mentor_trial import (
    Outcomes,
    Trial,
    plan,
    sample_attempts,
    sample_trial,
    score,
    tenure,
)


@pytest.fixture
def baseline():
    return example_case()


def confirm(case, prior):
    return case_review(
        Case.model_validate(case), confirm=prior["fingerprint"], checked=prior["checks"]
    )


def test_case_procedure_matches_real_structure(baseline):
    info = case_review(Case.model_validate(baseline))
    assert info["review_pool"] == "awaiting_review" and "content" not in info
    assert {v["category"] for v in info["redactions"]} == {
        "person",
        "customer",
        "project",
        "quote",
    }
    result = confirm(baseline, info)
    assert result["content"].startswith("适用岗位：售前\n适用情形：")
    assert (
        "停止或转人工的条件：" in result["content"]
        and "交给下一岗的产物：" in result["content"]
    )
    for aliases in baseline["aliases"].values():
        for v in aliases:
            assert v not in json.dumps(result, ensure_ascii=False)
    assert "〔待核〕" in result["content"] and result["external_write"] is False


def test_missing_manual_check(baseline):
    info = case_review(Case.model_validate(baseline))
    info["checks"].remove("quote")
    with pytest.raises(ValueError, match="review_not_current"):
        confirm(baseline, info)


@pytest.mark.parametrize(
    "change,expected",
    [
        (lambda d: d["grants"][0].update(person="a"), "self_review"),
        (lambda d: d["grants"][0].update(deputy_for="a"), "self_review"),
        (lambda d: d["grants"][0].update(job="销售"), "mentor_unavailable"),
        (lambda d: d["grants"][0].update(revoked=True), "mentor_unavailable"),
        (lambda d: d.update(grants=[]), "mentor_unavailable"),
        (lambda d: d["target"].update(job="交付"), "wrong_job"),
        (lambda d: d["target"].update(industry="finance"), "wrong_industry"),
        (lambda d: d["target"].update(scale="small"), "wrong_scale"),
        (lambda d: d["target"].update(situation="expired"), "forbidden"),
    ],
)
def test_live_conditions_block_even_fresh_fingerprint(baseline, change, expected):
    old = case_review(Case.model_validate(baseline))
    change(baseline)
    latest = case_review(Case.model_validate(baseline))
    assert expected in latest["blockers"] and latest["review_pool"] == "held"
    for original in (old, latest):
        with pytest.raises(ValueError, match="review_not_current"):
            confirm(baseline, original)


def test_lease_cutoff(baseline):
    now = datetime(2039, 12, 31, 23, 59, 59, tzinfo=UTC)
    case = Case.model_validate(baseline)
    prior = case_review(case, now=now)
    with pytest.raises(ValueError, match="review_not_current"):
        case_review(
            case,
            now=datetime(2040, 1, 1, tzinfo=UTC),
            confirm=prior["fingerprint"],
            checked=prior["checks"],
        )


def test_confirmation_cannot_follow_changed_material(baseline):
    old = case_review(Case.model_validate(baseline))
    baseline["procedure"]["condition"] = "已改写"
    new = case_review(Case.model_validate(baseline))
    assert old["revision"] != new["revision"] and not new["blockers"]
    with pytest.raises(ValueError, match="review_not_current"):
        confirm(baseline, old)


def test_failure_preserves_revision_and_stops_reuse(baseline):
    old = case_review(Case.model_validate(baseline))
    baseline["failures"] = [
        {"revision": old["revision"], "reason": "unsafe", "record": "r3"}
    ]
    result = case_review(Case.model_validate(baseline))
    assert (
        result["revision"] == old["revision"]
        and result["failure_reasons"] == ["unsafe"]
        and result["blockers"] == ["withdrawn"]
    )
    baseline["procedure"]["revision"] += 1
    assert (
        "unresolved_revision" in case_review(Case.model_validate(baseline))["blockers"]
    )


def test_normalization_of_sensitive_tokens(baseline):
    baseline["procedure"]["verify"] = (
        "ＤＥＭＯ－００４ 及李\u200b示例 123@example.com 13800000000"
    )
    output = confirm(baseline, case_review(Case.model_validate(baseline)))[
        "content"
    ].split("复核问题：")[1]
    assert output.count("〔待核〕") == 4 and "@" not in output


def test_repeated_key_and_unknown_fields(tmp_path):
    document = tmp_path / "case.json"
    document.write_text('{"space":"x","space":"y"}')
    with pytest.raises(ValueError, match="duplicate_field"):
        load(document, Case)
    with pytest.raises(ValueError):
        Case.model_validate(dict(example_case(), extra=True))


def test_fading_scaffold():
    assert [len(train(STEPS[:i])["hints"]) for i in range(6)] == [2, 2, 1, 1, 0, 0]
    assert [train(STEPS[:i])["role"] for i in range(6)] == [
        "销售",
        "销售",
        "售前",
        "售前",
        "交付",
        "服务",
    ]
    assert train(STEPS)["complete"] and not train(STEPS)["handoff"][0].isdigit()
    assert train(["S3"])["retry"]
    with pytest.raises(ValueError):
        train(["BAD"])


def test_trial_deterministic_full_crossover():
    trial = Trial.model_validate(sample_trial())
    schedule = plan(trial)["schedule"]
    assert (
        schedule == plan(trial)["schedule"]
        and len({tuple(r["arms"]) for r in schedule}) >= 2
    )
    assert all(set(row["arms"]) == {"local", "hybrid", "optional"} for row in schedule)
    result = score(trial, Outcomes.model_validate(sample_attempts()))
    assert not result["auto_enable"] and len(result["reports"]) == 12
    assert sum(r["matched"] for r in result["reports"]) == 12
    assert result["kind"] == "synthetic"


@pytest.mark.parametrize(
    "day,band", [(0, "0-29"), (29, "0-29"), (30, "30-89"), (89, "30-89"), (90, "90+")]
)
def test_boundaries(day, band):
    assert tenure(day) == band


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("origin", "p0", "project"),
        ("project", "p0", "project"),
        ("prompt", "如何核对 预算来源!", "prompt"),
    ],
)
def test_training_leakage(field, value, reason):
    data = sample_trial()
    task = {
        "task": "tr",
        "assignment": "train",
        "project": "train",
        "origin": "base",
        "prompt": "A heavy rewrite",
        "role": "销售",
    }
    task[field] = value
    data["tasks"].append(task)
    result = plan(Trial.model_validate(data))
    assert not result["schedule"] and result["blocked"][0]["reason"] == reason
    with pytest.raises(ValueError):
        score(Trial.model_validate(data), Outcomes.model_validate(sample_attempts()))


def test_an_incomplete_triplet_cannot_inflate_results():
    attempts = sample_attempts()
    attempts["observations"].pop()
    attempts["observations"][-1]["can_stop"] = False
    result = score(
        Trial.model_validate(sample_trial()), Outcomes.model_validate(attempts)
    )
    incomplete = [r for r in result["reports"] if r["incomplete"]]
    assert result["decision"] == "blocked" and len(incomplete) == 1
    assert all(
        c["rate"] is None and c["p95_ms"] is None
        for c in incomplete[0]["arms"].values()
    )


def test_failed_effort_is_included_in_unit_cost():
    trial = sample_trial()
    trial["participants"][1]["days"] = 10
    model = Trial.model_validate(trial)
    raw = sample_attempts()
    roster = plan(model)
    raw["plan_sha256"] = roster["plan_sha256"]
    for n, a in enumerate(raw["observations"][:6]):
        a.update(
            completed=n >= 3,
            hints=0,
            cost_minor=3 if n >= 3 else 7,
            latency_ms=1000 if n < 3 else 2000,
        )
    results = score(model, Outcomes.model_validate(raw))
    group = next(r for r in results["reports"] if r["matched"] == 2)
    assert all(
        a["per_independent_minor"] == 10 and a["rate"] == 0.5 and a["p95_ms"] == 2000
        for a in group["arms"].values()
    )


@pytest.mark.parametrize("tamper", ["duplicate", "actor", "period", "snapshot"])
def test_trial_integrity(tamper):
    data = sample_attempts()
    row = data["observations"][0]
    if tamper == "duplicate":
        data["observations"].append(row)
    elif tamper == "actor":
        row["actor"] = "unknown"
    elif tamper == "period":
        row["period"] = 2
    else:
        data["plan_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        score(Trial.model_validate(sample_trial()), Outcomes.model_validate(data))


def test_exit_drill_isolated_and_no_config_db(tmp_path):
    fake = tmp_path / "not-used.sqlite"
    p = subprocess.run(
        [
            sys.executable,
            "-E",
            "-B",
            str(Path(__file__).with_name("mentor.py").resolve()),
            "exit-drill",
        ],
        cwd=tmp_path,
        env={**os.environ, "DATABASE_URL": "sqlite:///" + str(fake)},
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    assert p.returncode == 0 and not fake.exists(), p.stderr
    out = json.loads(p.stdout)
    assert (
        out["unchanged"]
        and out["rows"] == 52
        and out["targeted"] == 40
        and len(out["roles"]) == 4
    )
    assert out["rehearsal"]["external"] == "not_connected" and not out["auto_enable"]


def test_near_duplicate_blocks_renamed_task():
    data = sample_trial()
    data["tasks"][0]["prompt"] = (
        "如何在商业报价前获得销售组织的报价授权并逐项核对所有例外条款？"
    )
    data["tasks"].append(
        {
            "task": "z",
            "project": "z",
            "origin": "z",
            "assignment": "train",
            "role": "销售",
            "prompt": "怎样在商业报价前获得销售组织的报价授权并逐项核对所有例外条款？",
        }
    )
    result = plan(Trial.model_validate(data))
    assert result["blocked"][0]["reason"] == "near_duplicate"


def test_metadata_does_not_reprint_sensitive_alias(baseline):
    baseline["aliases"]["project"].append("expired")
    with pytest.raises(ValueError, match="unsafe_condition_label"):
        case_review(Case.model_validate(baseline))


def test_refuse_injected_fields(baseline):
    baseline["procedure"]["question"] = "ask\n办理步骤：other"
    with pytest.raises(ValueError, match="multiline_field"):
        case_review(Case.model_validate(baseline))
