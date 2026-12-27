"""Four synthetic logins, two independent approved libraries, paired API trials.

Run in backend with PYTHONPATH=.:tests:../scripts. The second-turn simulator
has no access to the expected label. No user data, model, or provider is used.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

from r17_transfer import ROOT, ROLES, write

PIN = "7a0a4daac4cf3262f6f503574718d1214fb9c278979742892135ff57fa454ec0"
REPORT = ROOT / "docs/r19/search"
OLD = ROOT / "docs/r18/search/holdout.tsv"
CYCLE = ROOT / "docs/r15/memos/cycle.json"
# A second normalised procedure library, not the old bodies with new titles.
TRANSFER = {
    "SA": ("机会报备冲突", "按采购主体与项目序号查重，逐一核对标段和归属。", "同名但立项不同别合并", "商机归属核对单"),
    "SB": ("首次访谈的决策角色", "梳理业务发起人、经费归口部门和资金审批人，预约复访核实。", "缺少预算批文", "决策关系图"),
    "PA": ("渠道代理资格", "检查制造商授权函的适用对象、包件、期限和签章。", "主体不一致就暂停", "资格复核表"),
    "PB": ("技术响应证据定位", "按采购规格写出每条参数的验证依据和偏离，记录报告页码。", "未验证时禁止承诺", "条款证据索引"),
    "DA": ("交接时出现范围外事项", "核对生效附件，列明签约责任、变更流程和例外项。", "未签发不执行", "范围差异单"),
    "DB": ("复测环境漂移", "按验收基线固化用例、机器配置、指标单位与脚本版本，前后比较。", "缺少样本时暂缓", "条件对照表"),
    "CA": ("支持工单起算", "按本单服务合同和工作日历检查首响、暂停、恢复事件。", "缺少有效时限", "计时核对单"),
    "CB": ("检修停服审批", "逐一确认运维授权、维护窗口、升级和回退预案。", "未获授权不得排期", "停机清单"),
}
PERSONAS = {"销售": "sales", "售前": "sa", "交付": "delivery", "服务": "service"}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def seal():
    service = ROOT / "backend/app/services"
    ui = ROOT / "src/components/commercial"
    paths = [*sorted(service.glob("commercial_experience_*.py")),
             service / "commercial_memory.py", service / "commercial_skill_search.py",
             service / "commercial_skill_view.py", service / "commercial_authority_guard.py",
             service / "commercial_memory_access.py", ROOT / "backend/app/schemas/commercial_memory.py",
             ui / "r19-memory.tsx", ui / "memory-panel.tsx", ui / "memory-sources.tsx",
             ROOT / "src/lib/api/commercial-memory.ts", CYCLE, OLD,
             ROOT / "scripts/r19_search.py", ROOT / "scripts/r18_search.py"]
    return dict(expected_sha256=PIN, rows=40, variants=["original", "transfer"],
                policy="single offered procedure only, never use gold to clarify",
                criteria="both libraries: improve top1 vs baseline without losses, new mistakes or negative hits on either turn; never auto-enable",
                sha256={str(p.relative_to(ROOT)):sha(p) for p in paths})


def read_cases(kind):
    path = OLD if kind == "development" else REPORT / "holdout.tsv"
    if path != OLD:
        if json.loads((REPORT / "seal.json").read_text()) != seal() or sha(path) != PIN:
            raise ValueError("Changed inputs; inspect version and frozen digest")
    entries = [line.split("\t") for line in path.read_text().splitlines()]
    valid = set(TRANSFER) | {x+"-" for x in ROLES}
    qs = {q for _, q in entries}
    assert len(qs) == len(entries) == 40
    assert all(label in valid and q.strip() for label, q in entries)
    if path != OLD:
        prior = (OLD, ROOT / "docs/r17/memory/questions.tsv")
        assert not qs.intersection(line.split("\t")[1] for p in prior for line in p.read_text().splitlines())
    return entries, sha(path)


@contextmanager
def logged_in(directory):
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.commercial_identity import bootstrap_identity
    from test_r5_commercial_journey import migrated_team
    from test_commercial_r7_radar import ok

    db_url = f"sqlite:///{directory}/team.sqlite"
    with pytest.MonkeyPatch.context() as patch:
        team = migrated_team(db_url, patch)
        try:
            req, ids = next(team)
            pwd = token_urlsafe(24)
            engine = create_engine(db_url)
            try:
                with Session(engine) as db:
                    for role, name in PERSONAS.items():
                        bootstrap_identity(db, username="trial."+name, password=pwd, name="演练"+role,
                                           persona=name, role="editor", space_id=UUID(ids["space"]))
            finally:
                engine.dispose()
            with TestClient(app) as client:
                headers = {}
                for role, name in PERSONAS.items():
                    login = ok(client.post("/api/commercial/auth/login",
                                           json={"username":"trial."+name, "password":pwd}))
                    headers[role] = {"Authorization":"Bearer "+login["access_token"]}

                def call(role, method, path, body=None):
                    if role in headers:
                        return client.request(method, path, json=body, headers=headers[role])
                    return req(role, method, path, body)
                yield call, ids
        finally:
            team.close()


def library(team, variant):
    from test_commercial_r15_search import ok, review_procedure, setup
    call, _ = team
    add, _, notice, base, scope = setup(team)
    labels = {}
    if variant == "original":
        for card in json.loads(CYCLE.read_bytes())["cards"]:
            ref = dict(resource_type="evidence", resource_id=notice["revision_id"],
                       revision=notice["version"], content_digest=notice["content_sha256"])
            item = ok(call("admin", "POST", base+"/candidates"+scope,
                           dict(idempotency_key=card["id"], content=card["content"],
                                audience="project", kind="procedure", source_refs=[ref])))
            review_procedure(call, "admin", "editor", base+"/"+item["id"], item, scope)
            labels[item["id"]] = card["id"]
    else:
        for key, fields in TRANSFER.items():
            labels[add("transfer-"+key, ROLES[key[0]], *fields)] = key
    assert set(labels.values()) == set(TRANSFER)
    return labels, base+"/recall"+scope


def replay(team, variant, cases):
    from test_commercial_r7_radar import ok
    call, ids = team
    labels, path = library(team, variant)
    latency = {"baseline":[], "task":[], "choice":[]}
    rows = []
    checked = 0

    def ask(role, q, mode, choice=None):
        nonlocal checked
        payload = dict(query=q, method_mode=mode, limit=3)
        if choice is not None:
            payload["method_choice"] = choice
        start = perf_counter()
        result = ok(call(role, "POST", path, payload))
        latency["choice" if choice else mode].append((perf_counter()-start)*1000)
        assert not result["provider_status"]
        first = next(iter(result["items"]), None)
        if first:
            ref = first["source_refs"][0]
            evidence = ok(call(role, "GET", "/api/intelligence/evidence/"+ref["resource_id"]+"?memory_id="+first["id"]))
            assert (evidence["space_id"] == ids["space"] and evidence["revision_id"] == ref["resource_id"]
                    and evidence["content_digest"] == ref["content_digest"] and evidence["raw_text"].strip())
            checked += 1
            if mode == "task":
                assert first["method_evidence"] and first["audience"] == "project"
        return dict(top=labels[first["id"]] if first else None,
                    route=result["route"], choice=result["choice"]), result["method_options"]

    for i, (label, query) in enumerate(cases, 1):
        role = ROLES[label[0]]
        baseline, _ = ask(role, query, "baseline")
        task, options = ask(role, query, "task")
        # No gold, no optimistically selecting one of several possible answers.
        final = task
        if len(options) == 1:
            final, more = ask(role, query, "task", options[0]["choice"])
            assert not more
        rows.append(dict(index=i, role=role, expected=None if "-" in label else label,
                         baseline=baseline, task=task, offered=len(options), final=final))
    return rows, {k:round(median(v),1) if v else None for k,v in latency.items()}, checked


def score(rows):
    from r18_search import metrics
    a = metrics(rows)
    b = metrics([{**row,"task":row["final"]} for row in rows])
    next_turn = [r for r in rows if r["offered"] == 1]
    return dict(first=a, cumulative=b, interactions=len(next_turn),
                second_correct=[r["index"] for r in next_turn if r["expected"] and r["final"]["top"] == r["expected"]],
                needs_manual_selection=[r["index"] for r in rows if r["offered"] > 1],
                passed=a["passed"] and b["passed"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["development", "seal", "holdout"])
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Use a new output path")
    if args.kind == "seal":
        write(args.out, seal())
        return
    cases, digest = read_cases(args.kind)
    trials = {}
    with TemporaryDirectory() as folder:
        os.environ.update(DATABASE_URL=f"sqlite:///{folder}/base.sqlite",
                          LANGSMITH_TRACING="false", RESEARCH_JOB_WORKER_ENABLED="false",
                          PENDING_ITEM_RECOVERY_ENABLED="false", WECHAT_AGENT_AUTO_START="false")
        for variant in ("original", "transfer"):
            with TemporaryDirectory(dir=folder) as temp, logged_in(temp) as team:
                rows, latency, refs = replay(team, variant, cases)
            summary = score(rows)
            print(variant, summary, flush=True)
            trials[variant] = dict(summary=summary, median_api_ms=latency, source_checks=refs,
                                   roles={role:score([r for r in rows if r["role"] == role]) for role in PERSONAS},
                                   rows=rows)
    write(args.out, dict(kind=args.kind, synthetic=True, bank_sha256=digest, trial=trials,
                         passed=all(t["summary"]["passed"] for t in trials.values())))


if __name__ == "__main__":
    main()
