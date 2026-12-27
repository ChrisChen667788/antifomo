"""Run the same ten-person synthetic pilot against a selected checkout, without a live DB or network."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from time import perf_counter, sleep

PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument(
    "--checkout", type=Path, default=Path(__file__).resolve().parents[1]
)
PARSER.add_argument("--mode", choices=("baseline", "candidate"), required=True)
PARSER.add_argument("--out", type=Path, required=True)
ARGS = PARSER.parse_args()
ROOT = ARGS.checkout.resolve()
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
os.environ.update(
    DATABASE_URL="sqlite://",
    COMMERCIAL_TEAM_MODE="true",
    WECHAT_AGENT_AUTO_START="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    LLM_PROVIDER="mock",
    STRATEGY_LLM_PROVIDER="mock",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.main import app
from app.db.session import get_db, configure_sqlite_connection
from app.services.commercial_identity import bootstrap_identity
from test_commercial_r12_bid import build_workflow, signed
from test_commercial_r7_radar import capture, ref

NAMES = {
    "s1": "宋宁",
    "s2": "唐可",
    "s3": "姚林",
    "s4": "金羽",
    "a1": "苏禾",
    "a2": "秦澄",
    "a3": "季原",
    "a4": "傅岚",
    "delivery": "顾淮",
    "service": "姜遥",
}
DAYS = [
    date(2026, 12, 14) + timedelta(days=i)
    for i in range(12)
    if (date(2026, 12, 14) + timedelta(days=i)).weekday() < 5
]
PROJECTS = ["企业数仓", "知识检索", "园区运维", "采购审计"]


def check(response):
    if not response.is_success:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text[:300]}"
        )
    return response.json()


def run(tmp, *, before_day=None):
    url = "sqlite:///" + str(tmp / "pilot.sqlite")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT / "backend",
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
    )
    engine = create_engine(
        url, connect_args={"check_same_thread": False, "timeout": 20}
    )
    event.listen(engine, "connect", configure_sqlite_connection)
    credentials, user_ids, timeline, trace, loads = {}, {}, [], [], []
    with Session(engine) as db:
        space = None
        for key in [
            "delivery",
            "service",
            "s1",
            "s2",
            "s3",
            "s4",
            "a1",
            "a2",
            "a3",
            "a4",
        ]:
            credentials[key] = secrets.token_urlsafe(24)
            persona = (
                key
                if key in {"delivery", "service"}
                else "sa"
                if key.startswith("a")
                else "sales"
            )
            params = (
                {
                    "space_id": space.id,
                    "role": "editor" if key != "service" else "reviewer",
                }
                if space
                else {"space_name": "R13模拟周期"}
            )
            user, space = bootstrap_identity(
                db,
                username="trial." + key,
                password=credentials[key],
                persona=persona,
                name=NAMES[key],
                **params,
            )
            user_ids[key] = str(user.id)
        space_id = str(space.id)

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session
    casefiles = []
    with ExitStack() as stack:
        clients = {}
        for key, pwd in credentials.items():
            client = stack.enter_context(TestClient(app, raise_server_exceptions=False))
            token = check(
                client.post(
                    "/api/commercial/auth/login",
                    json={"username": "trial." + key, "password": pwd},
                )
            )["access_token"]
            client.headers["Authorization"] = "Bearer " + token
            clients[key] = client

        def request(actor, method, path, body=None):
            start = perf_counter()
            response = clients[actor].request(method, path, json=body)
            trace.append(
                (
                    actor,
                    method,
                    response.status_code,
                    round((perf_counter() - start) * 1000, 2),
                    len(response.content),
                )
            )
            return response

        def task(d, actor, case, label, outcome=True, **details):
            timeline.append(
                {
                    "day": str(DAYS[d]),
                    "actor": actor,
                    "case": case,
                    "task": label,
                    "success": bool(outcome),
                    **details,
                }
            )

        def setup_alias(i):
            # Scenario variants share the same source registration, not their notices, accounts or deals.
            code = f"R13-{i}"

            def req(k, m, path, b=None):
                if b and m == "POST":
                    b = dict(b)
                    if path.endswith("/imports"):
                        b.update(
                            url=b["url"] + "-" + code,
                            body=b["body"].replace("2026-BOOK", code),
                            idempotency_key=b["idempotency_key"] + "-" + code,
                        )
                    if path in (
                        "/api/commercial/accounts",
                        "/api/commercial/opportunities",
                    ):
                        b["idempotency_key"] += code
                        key = "name" if path.endswith("/accounts") else "title"
                        b[key] = PROJECTS[i - 1]
                return request("delivery" if k == "admin" else f"a{i}", m, path, b)

            return req, {
                "space": space_id,
                "admin": user_ids["delivery"],
                "editor": user_ids[f"a{i}"],
            }

        for i in range(1, 5):
            fixture = setup_alias(i)
            w = build_workflow(fixture)
            reply = capture(
                fixture[0],
                w["src"],
                "采购人答复",
                "reply",
                w["header"] + "采购人答复：接受电子报告。",
            )
            casefiles.append(
                dict(
                    w=w,
                    root="/api/commercial/opportunities/" + w["op"]["id"],
                    reply=reply,
                )
            )
        # SQLite uses second precision for creation; ensure the distraction wave is actually newer.
        sleep(1.1)
        for j in range(105):
            capture(
                casefiles[0]["w"]["req"],
                casefiles[0]["w"]["src"],
                f"无关维护采购 {j}",
                f"noise-{j}",
                f"独立设备维护例 {j}。",
            )
        for di in range(10):
            for i, c in enumerate(casefiles, 1):
                w, root = c["w"], c["root"]
                sa, sales = f"a{i}", f"s{i}"

                def call(k, m, path, b=None):
                    return check(request(k, m, path, b))

                if before_day is not None:
                    before_day(di, i, c, request, space_id)

                if di == 0:
                    row = call(sales, "GET", root)
                    task(
                        di, sales, i, "认领后核对项目", row["title"] == PROJECTS[i - 1]
                    )
                elif di == 1:
                    for role, key in [("sales", sales), ("sa", sa)]:
                        guide = call(key, "GET", root + "/meeting-guide?role=" + role)[
                            "questions"
                        ]
                        task(di, key, i, "找到本岗三个首访问题", len(guide) == 3)
                elif di == 2:
                    b = {
                        "role": "sales",
                        "customer_facts": "合成客户要求审计追踪",
                        "next_action": c.get("meeting_next_action", "补交审计口径"),
                        "owner_id": user_ids[sa],
                        "idempotency_key": "visit-" + str(i),
                    }
                    a = call(sales, "POST", root + "/meetings", b)
                    two = call(sales, "POST", root + "/meetings", b)
                    meetings = call(sa, "GET", root + "/meetings")["items"]
                    task(di, sales, i, "登记并重试首访", a["id"] == two["id"])
                    task(
                        di,
                        sa,
                        i,
                        "接手销售问题",
                        any(x["id"] == a["id"] for x in meetings),
                    )
                elif di == 3:
                    path = (
                        w["url"] + "/clarifications"
                        if ARGS.mode == "candidate"
                        else "/api/intelligence/signals?space_id=" + space_id
                    )
                    response = call(sa, "GET", path)
                    entries = (
                        response["items"] if ARGS.mode == "candidate" else response
                    )
                    ids = [x.get("signal_id", x["id"]) for x in entries]
                    found = c["reply"]["id"] in ids
                    wrong = sum(
                        x["title"] == "采购人答复"
                        and x.get("signal_id", x["id"]) != c["reply"]["id"]
                        for x in entries
                    )
                    task(
                        di,
                        sa,
                        i,
                        "从答疑候选找回本包旧答复",
                        found,
                        wrong_scope_candidates=wrong,
                        returned=len(ids),
                    )
                elif di == 4:
                    _, receipt = signed(w)
                    res = request(
                        sa, "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
                    )
                    task(
                        di,
                        sa,
                        i,
                        "下载独立签发稿",
                        res.is_success
                        and sha256(res.content).hexdigest() == receipt["sha256"],
                    )
                    c["receipt"] = receipt
                elif di == 5:
                    fixture = setup_alias(i)
                    buyer = capture(
                        fixture[0],
                        w["src"],
                        "首访核实",
                        "buyer",
                        "信息部确认审计需求和时间。",
                    )
                    award = capture(
                        fixture[0], w["src"], "合成中选", "award", "采购人选定本方。"
                    )
                    buyer_ref = ref(buyer, "信息部")
                    proof = ref(w["proof"], "已实测")
                    draft = call(
                        sa,
                        "POST",
                        "/api/commercial/drafts",
                        {
                            "space_id": space_id,
                            "title": "演练能力",
                            "kind": "capability",
                            "content": {"evidence": proof},
                            "idempotency_key": f"cap-{i}",
                        },
                    )
                    rv = call(
                        "delivery",
                        "POST",
                        "/api/reviews",
                        {"draft_id": draft["id"], "expected_revision": 1},
                    )
                    call(
                        "delivery",
                        "POST",
                        "/api/reviews/" + rv["id"] + "/decision",
                        {
                            "expected_revision": 1,
                            "expected_digest": draft["content_digest"],
                            "decision": "approved",
                            "reason": "独立模拟复核",
                        },
                    )
                    facts = {
                        k: {"value": "yes", "evidence": [buyer_ref]}
                        for k in (
                            "pain_value",
                            "data_authorized",
                            "stakeholder_path",
                            "timing",
                        )
                    }
                    facts["capability_fit"] = {"value": "yes", "evidence": [proof]}
                    for stage in (
                        "discovery",
                        "qualified",
                        "solution",
                        "proposal",
                        "won",
                    ):
                        o = call(sa, "GET", root)
                        if stage != "won":
                            call(
                                sa,
                                "POST",
                                root + "/assessments",
                                {
                                    "expected_revision": o["revision"],
                                    "idempotency_key": "assess-" + stage,
                                    "problem": "调阅耗时",
                                    "problem_type": "process",
                                    "facts": facts,
                                    "capability_review_id": rv["id"],
                                },
                            )
                            o = call(sa, "GET", root)
                        o = call(
                            sa,
                            "POST",
                            root + "/stage",
                            {
                                "expected_revision": o["revision"],
                                "stage": stage,
                                "reason": "合成材料逐项通过",
                                "exit_evidence": [
                                    ref(award, "选定") if stage == "won" else buyer_ref
                                ],
                                "idempotency_key": stage,
                            },
                        )
                    task(di, sa, i, "按五个阶段完成合成项目", o["stage"] == "won")
                elif di == 6:
                    d = call(
                        "delivery",
                        "POST",
                        root + "/delivery-projects",
                        {
                            "delivery_owner_id": user_ids["delivery"],
                            "title": "审计交付",
                            "idempotency_key": "new",
                        },
                    )
                    dp = root + "/delivery-projects/" + d["id"]
                    c["dp"] = dp
                    ci = {
                        "owner_id": user_ids["delivery"],
                        "acceptance_criteria": "按追踪号回放一份样本",
                        "expected_revision": d["revision"],
                        "idempotency_key": "adopt",
                    }
                    if ARGS.mode == "candidate":
                        choices = call(sa, "GET", dp + "/signed-commitments")["items"]
                        match = [
                            x
                            for x in choices
                            if x["source"]["receipt_id"] == c["receipt"]["id"]
                        ]
                        assert len(match) == 1
                        ci["source"] = match[0]["source"]
                        d = call(sa, "POST", dp + "/signed-commitments", ci)
                        again = call(sa, "POST", dp + "/signed-commitments", ci)
                        assert len(again["data"]["items"]) == len(d["data"]["items"])
                    else:
                        ci.update(
                            title="签发稿人工摘录",
                            deliverable="提交可核验的审计报告。",
                            audience="internal",
                            prerequisites="提供审计数据",
                            exclusions="真实客户数据",
                            source={
                                "bid_id": w["url"].split("/")[-1],
                                "bid_revision": w["read"]()["bid_revision"],
                                "row_id": w["row"],
                            },
                        )
                        d = call(sa, "POST", dp + "/handoffs", ci)
                    c["d"] = d
                    item = d["data"]["items"][-1]
                    c["item"] = item
                    task(
                        di,
                        sa,
                        i,
                        "移交带有签发快照的承诺",
                        item["source"].get("receipt_id") == c["receipt"]["id"],
                        manual_copy=ARGS.mode == "baseline",
                    )
                elif di == 7:
                    d = c["d"]
                    dp = c["dp"]
                    item = c["item"]
                    ack = call(
                        "delivery",
                        "POST",
                        dp + "/handoffs/" + item["id"] + "/review",
                        {
                            "decision": "accept",
                            "reason": c.get("handoff_review", "已核对审计范围"),
                            "expected_revision": d["revision"],
                            "idempotency_key": "accept",
                        },
                    )
                    fr = call(
                        "delivery",
                        "POST",
                        dp + "/freeze",
                        {
                            "purpose": "service",
                            "reason": "提交服务",
                            "expected_revision": ack["revision"],
                            "idempotency_key": "freeze",
                        },
                    )
                    c["freeze"] = fr
                    task(
                        di,
                        "delivery",
                        i,
                        "独立接受并冻结可验收项",
                        len(fr["data"]["items"]) == 1,
                    )
                elif di == 8:
                    fr = c["freeze"]
                    body = {
                        "title": "合成上线回访",
                        "impact": "核实采用与遗留",
                        "owner_id": user_ids["service"],
                        "delivery_id": fr["id"],
                        "delivery_revision": fr["revision"],
                        "purpose": "service",
                        "item_id": c["item"]["id"],
                        "idempotency_key": "case",
                    }
                    case = call("delivery", "POST", root + "/service-cases", body)
                    c["case"] = case["id"]
                    task(di, "delivery", i, "从冻结项创建服务工单", bool(case["id"]))
                else:
                    rows = call("service", "GET", root + "/service-cases")["items"]
                    task(
                        di,
                        "service",
                        i,
                        "跨天接收正确的项目工单",
                        any(row["id"] == c["case"] for row in rows),
                    )
        # Fixed workload, no think-time, distinct logged-in callers. Scope is in-process HTTP plus on-disk SQLite.
        for concurrency in (1, 4, 10):
            plan = [
                (
                    list(NAMES)[j % 10],
                    casefiles[j % 4]["root"]
                    + (
                        "/meetings"
                        if j % 3 == 0
                        else "/service-cases"
                        if j % 3 == 1
                        else ""
                    ),
                )
                for j in range(80)
            ]
            start = perf_counter()

            def read(pair):
                t = perf_counter()
                response = request(pair[0], "GET", pair[1])
                return round((perf_counter() - t) * 1000, 2), response.status_code

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                results = list(pool.map(read, plan))
            elapsed = perf_counter() - start
            ms = sorted(row[0] for row in results)
            loads.append(
                {
                    "workers": concurrency,
                    "requests": len(ms),
                    "http": dict(Counter(row[1] for row in results)),
                    "seconds": round(elapsed, 3),
                    "requests_per_second": round(len(ms) / elapsed, 2),
                    "p50_ms": ms[ceil(len(ms) * 0.5) - 1],
                    "p95_ms": ms[ceil(len(ms) * 0.95) - 1],
                    "max_ms": ms[-1],
                }
            )

        # Mobile retry burst: four salespeople, each sends the same own command five times.
        def duplicate(i):
            actor = f"s{i}"
            data = {
                "role": "sales",
                "customer_facts": "重复网络请求演练",
                "next_action": "核对记录是否只有一条",
                "owner_id": user_ids[f"a{i}"],
                "idempotency_key": f"retry-wave-{i}",
            }
            response = request(
                actor, "POST", casefiles[i - 1]["root"] + "/meetings", data
            )
            return {
                "case": i,
                "status": response.status_code,
                "receipt": response.json().get("id") if response.is_success else None,
            }

        with ThreadPoolExecutor(max_workers=10) as pool:
            attempts = list(pool.map(duplicate, [1, 2, 3, 4] * 5))
        persisted = []
        for i, c in enumerate(casefiles, 1):
            rows = check(request(f"s{i}", "GET", c["root"] + "/meetings"))["items"]
            matches = [
                x
                for x in rows
                if x.get("data", {}).get("customer_facts") == "重复网络请求演练"
            ]
            persisted.append(len(matches))
        write_load = {
            "requests": len(attempts),
            "workers": 10,
            "commands": 4,
            "http": dict(Counter(x["status"] for x in attempts)),
            "distinct_success_receipts": len(
                {x["receipt"] for x in attempts if x["receipt"]}
            ),
            "persisted_per_command": persisted,
        }
        app.dependency_overrides.pop(get_db, None)
    engine.dispose()
    return {
        "mode": ARGS.mode,
        "clock": "10 scripted business days over 2 weeks; system time and leases use wall clock",
        "days": [str(d) for d in DAYS],
        "actors": NAMES,
        "cases": PROJECTS,
        "background_notices": 105,
        "seed": "R13-paired-v1",
        "real_people": 0,
        "wall_measured_human_minutes": None,
        "human_five_minute_gate": None,
        "cash_roi": None,
        "requests_excluding_logins": len(trace),
        "status_codes": dict(Counter(row[2] for row in trace)),
        "actors_requests": dict(Counter(row[0] for row in trace)),
        "tasks": timeline,
        "load": loads,
        "retry_burst": write_load,
        "measured_at": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="r13-team-") as temp:
        data = run(Path(temp))
    ARGS.out.parent.mkdir(parents=True, exist_ok=True)
    ARGS.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(ARGS.mode, len(data["tasks"]), len(data["load"]))
