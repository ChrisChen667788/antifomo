"""Run a synthetic, paired three-arm assessment through the authenticated workbench."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
os.environ.update(
    DATABASE_URL="sqlite://",
    COMMERCIAL_TEAM_MODE="true",
    COMMERCIAL_MEMORY_CONFIG_PATH="",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    WECHAT_AGENT_AUTO_START="false",
    LLM_PROVIDER="mock",
    STRATEGY_LLM_PROVIDER="mock",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
)
from app.main import app
from app.services.commercial_memory_policy import requires_current_evidence
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_memory_transport import MemoryBindingSettings
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from test_commercial_memory_role_workflows import review_procedure
from test_commercial_r7_radar import capture, ok, project, ref, source
from test_r5_commercial_journey import team

BOOK = ROOT / "docs/r14/questions.json"
DATA = json.loads(BOOK.read_text())
ROLES = {"销售": "admin", "售前": "editor", "交付": "delivery", "服务": "service"}
ARMS = ["none", "local", "assisted"]


def body(card):
    _, role, name, action, stop, deliverable = card
    return (
        f"适用岗位：{role}\n适用情形：{name}\n停止或转人工的条件：{stop}\n"
        f"办理步骤：\n{action}\n交给下一岗的产物：{deliverable}"
    )


@contextmanager
def bridge(root, tmp):
    log = tmp / "skill.log"
    token = secrets.token_urlsafe(32)
    with log.open("w") as output:
        proc = subprocess.Popen(
            [
                "node",
                "--import",
                str(root / "node_modules/tsx/dist/loader.mjs"),
                str(ROOT / "scripts/r14_skill_bridge.mjs"),
                str(root / "apps/memos-local-plugin"),
                str(tmp),
            ],
            stdout=output,
            stderr=subprocess.STDOUT,
            env=dict(os.environ, R14_TEMP_TOKEN=token),
        )
        try:
            for _ in range(300):
                if (tmp / "port").exists() and (tmp / "port").stat().st_size:
                    break
                if proc.poll() is not None:
                    raise RuntimeError(log.read_text()[-1800:])
                time.sleep(0.05)
            yield ("http://127.0.0.1:" + (tmp / "port").read_text(), token)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def add_colleagues(tmp, ids, client, base):
    engine = create_engine(f"sqlite:///{tmp / 'r5.sqlite'}")
    password = secrets.token_urlsafe(24)
    headers = {}
    try:
        for role, name in [("delivery", "顾淮"), ("service", "姜遥")]:
            with Session(engine) as db:
                bootstrap_identity(
                    db,
                    username="role." + role,
                    password=password,
                    name=name,
                    persona=role,
                    space_id=UUID(ids["space"]),
                )
            token = ok(
                client.post(
                    "/api/commercial/auth/login",
                    json={"username": "role." + role, "password": password},
                )
            )
            headers[role] = {"Authorization": "Bearer " + token["access_token"]}
    finally:
        engine.dispose()

    def request(actor, method, path, data=None):
        if actor in headers:
            return client.request(method, path, headers=headers[actor], json=data)
        return base(actor, method, path, data)

    return request


def setup(call, people, origin, patch, round_index, *, binding_options=None):
    ok(
        call(
            "admin",
            "PUT",
            "/api/organization/profile",
            {
                "space_id": people["space"],
                "expected_revision": 0,
                "idempotency_key": "r14-profile",
                "profile": {
                    "name": "合成商业团队",
                    "domains": [{"key": "ai", "name": "知识检索"}],
                    "memory_policy": {
                        "memmy_enabled": False,
                        "memos_enabled": True,
                        "team_promotion_enabled": True,
                    },
                },
            },
        )
    )
    src = source((call, people), "procurement")
    baseline = "客户已整理知识库文档。"
    sig = capture(
        call,
        src,
        "知识检索项目与内部演练作业规范",
        "r14-test",
        baseline + "\n客户尚未批准数据使用。\n" + "\n".join(map(body, DATA["cards"])),
    )
    opp = project((call, people), sig)
    evidence = {
        "resource_type": "evidence",
        "resource_id": sig["revision_id"],
        "revision": sig["version"],
        "content_digest": sig["content_sha256"],
    }
    binding = MemoryBindingSettings(
        provider="memos",
        enabled=True,
        binding_key="r14-test",
        space_id=people["space"],
        project_id=opp["id"],
        base_url=origin[0],
        token=origin[1],
        cube_id="r14-synthetic",
        remote_user_id="r14-synthetic",
        processing_authorized=True,
        query_export_enabled=True,
        record_export_enabled=True,
        approved_source_refs=(evidence,),
    )
    if binding_options:
        binding = MemoryBindingSettings.model_validate({**binding.model_dump(), **binding_options})
    project_id = UUID(opp["id"])
    runtime = replace(
        app.state.commercial_memory_runtime,
        bindings=(binding,),
        opportunity_projects=((project_id, project_id),),
    )
    patch.setattr(app.state, "commercial_memory_runtime", runtime)
    root = f"/api/commercial/spaces/{people['space']}/memories"
    scope = "?project_id=" + opp["id"]
    labels = {}
    cards = DATA["cards"]
    # Rotate insert order across independent databases, not across arms within a pair.
    start = (round_index * 5) % len(cards)
    for card in cards[start:] + cards[:start]:
        actor = ROLES[card[1]]
        reviewer = "admin" if actor != "admin" else "editor"
        item = ok(
            call(
                actor,
                "POST",
                root + "/candidates" + scope,
                {
                    "kind": "procedure",
                    "destination": "memos",
                    "audience": "project",
                    "content": body(card),
                    "idempotency_key": "r14-card-" + card[0],
                    "source_refs": [evidence],
                },
            )
        )
        url = root + "/" + item["id"]
        assert ok(call(reviewer, "GET", url + scope))["content"] == body(card)
        approved = review_procedure(call, actor, reviewer, url, item, scope)
        assert approved["reviewer_user_id"] != approved["owner_user_id"]
        receipt = ok(call(reviewer, "POST", url + "/publish" + scope))
        assert receipt["status"] == "written" and receipt["remote_id_count"] == 1, (
            receipt
        )
        labels[item["id"]] = card[0]
    assert len(labels) == len(cards)
    return runtime, opp, labels, sig, evidence, root, scope


def trial(tmp, origin, group, client, patch, round_index):
    base, people = group
    call = add_colleagues(tmp, people, client, base)
    runtime, opp, labels, sig, evidence, root, scope = setup(
        call, people, origin, patch, round_index
    )
    url = f"/api/commercial/opportunities/{opp['id']}/assessments"
    revision = opp["revision"]
    rows = []
    cards = {card[0]: card for card in DATA["cards"]}
    questions = DATA["questions"]
    for i in range(12):
        for role, actor in ROLES.items():
            kind, expected, query = questions[role][i]
            item = {"role": role, "kind": kind, "expected": expected, "query": query}
            shift = (len(rows) + round_index) % 3
            observed = []
            for arm in ARMS[shift:] + ARMS[:shift]:
                payload = {
                    "expected_revision": revision,
                    "idempotency_key": f"r14-{revision}",
                    "problem": query,
                    "problem_type": "knowledge",
                    "memory_mode": "memos" if arm == "assisted" else arm,
                    "facts": {
                        "data_ready": {
                            "value": "yes",
                            "evidence": [ref(sig, "客户已整理")],
                        },
                        "data_authorized": {
                            "value": "no",
                            "evidence": [ref(sig, "尚未批准")],
                        },
                    },
                }
                start = time.perf_counter()
                response = ok(call(actor, "POST", url, payload))
                elapsed = round(1000 * (time.perf_counter() - start), 2)
                revision += 1
                assert revision == response["opportunity_revision"]
                result = response["result"]
                assert (
                    not result["delivery_commitment"]
                    and result["recommended_route"] == "data_foundation"
                )
                assert not result["memory"]["items"]
                observed.append({k: v for k, v in result.items() if k != "memory"})
                ctx = response.get("private_memory_context", {})
                if arm == "none":
                    assert not ctx
                elif arm == "local":
                    assert ctx["provider_status"] == {} and ctx["status"] == "local_only"
                elif not requires_current_evidence(query):
                    assert ctx["provider_status"]["memos"] == "ranked_registered_ids_only"
                hits = ctx.get("items", [])
                for hit in hits:
                    assert hit["content"] == body(cards[labels[hit["id"]]])
                    assert hit["source_refs"] == [evidence]
                item[arm] = {
                    "ms": elapsed,
                    "ids": [labels[x["id"]] for x in hits],
                    "ranked": [
                        labels[x["id"]]
                        for x in hits
                        if x["retrieval_mode"] == "provider_ranked"
                    ],
                }
                if arm == "assisted" and i == 0:
                    replay = ok(
                        call(actor, "POST", url + "/" + response["id"] + "/replay")
                    )
                    assert replay["matches"] and replay["external_calls"] == 0
                    retry = ok(call(actor, "POST", url, payload))
                    assert retry["id"] == response["id"]
                    item["private_on_retry"] = "private_memory_context" in retry
            assert observed[0] == observed[1] == observed[2]
            rows.append(item)
    shared = ok(call("editor", "GET", url))
    assert len(shared) == 3 * len(rows)
    assert all(
        "private_memory_context" not in row and not row["result"]["memory"]["items"]
        for row in shared
    )
    assert "停止或转人工的条件：" not in json.dumps(shared, ensure_ascii=False)
    # Deliberately leave a projection searchable downstream after local revocation.
    withdrawn_id = next(uid for uid, key in labels.items() if key == "P1")
    ok(
        call(
            "admin",
            "POST",
            root + "/" + withdrawn_id + "/revoke" + scope,
            {"reason": "隔离撤证"},
        )
    )
    check = ok(
        call(
            "delivery",
            "POST",
            root + "/recall" + scope,
            {"query": "技术偏离表", "use_providers": True},
        )
    )
    assert withdrawn_id not in {value["id"] for value in check["items"]}
    raw = [
        json.loads(line) for line in (tmp / "queries.jsonl").read_text().splitlines()
    ]
    exported = [row for row in rows if not requires_current_evidence(row["query"])]
    assert len(raw) == len(exported) + 1 and withdrawn_id in raw[-1]["ids"]
    for row, response in zip(exported, raw[:-1], strict=True):
        assert row["query"] == response["query"]
        assert set(row["assisted"]["ranked"]) <= {labels[uid] for uid in response["ids"]}
    return {
        "round": round_index + 1,
        "rules_identical": len(rows),
        "shared_without_card_body": len(shared),
        "replays_checked": 4,
        "idempotent_retries_checked": 4,
        "published": len(labels),
        "external_queries_including_revocation": len(raw),
        "stale_projection_removed_locally": True,
        "results": rows,
        "bridge": json.loads((tmp / "bridge.json").read_text()),
    }


def summarize(rows):
    positive = [r for r in rows if r["expected"] != "-"]
    negative = [r for r in rows if r["expected"] == "-"]
    result = {"positive": len(positive), "negative": len(negative)}
    roles = {card[0]: card[1] for card in DATA["cards"]}
    for arm in ["local", "assisted"]:

        def ids(row, selected_arm=arm):
            return row[selected_arm]["ids"]

        result[arm] = {
            "top1": sum(row["expected"] in ids(row)[:1] for row in positive),
            "top3": sum(row["expected"] in ids(row)[:3] for row in positive),
            "top8": sum(row["expected"] in ids(row) for row in positive),
            "wrong_first": sum(
                bool(ids(row)) and row["expected"] != ids(row)[0] for row in positive
            ),
            "role_only_top1": sum(
                next((k for k in ids(r) if roles[k] == r["role"]), None)
                == r["expected"]
                for r in positive
            ),
            "noise_on_negative": sum(bool(ids(row)) for row in negative),
            "total_cards": sum(len(ids(row)) for row in rows),
        }
    result["changed_first"] = dict(
        Counter(
            ("gain" if r["expected"] in r["assisted"]["ids"][:1] else "loss")
            for r in positive
            if (r["expected"] in r["local"]["ids"][:1])
            != (r["expected"] in r["assisted"]["ids"][:1])
        )
    )
    result["plugin_nonempty"] = sum(bool(r["assisted"]["ranked"]) for r in rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "plugin_dir",
        type=Path,
        help="isolated directory with apps/memos-local-plugin and node_modules",
    )
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    assert args.rounds > 0
    report = {
        "started": datetime.now(timezone.utc).isoformat(),
        "book_sha256": sha256(BOOK.read_bytes()).hexdigest(),
        "rounds": [],
    }
    for index in range(args.rounds):
        with (
            tempfile.TemporaryDirectory(prefix="af-r14-pair-") as folder,
            MonkeyPatch.context() as patch,
        ):
            tmp = Path(folder)
            with (
                bridge(args.plugin_dir.resolve(), tmp) as origin,
                closing(team.__wrapped__(tmp, patch)) as fixture,
                TestClient(app) as client,
            ):
                run = trial(tmp, origin, next(fixture), client, patch, index)
            report["runtime"] = run.pop("bridge")
            run["metrics"] = summarize(run["results"])
            print(index + 1, run["metrics"], flush=True)
            report["rounds"].append(run)
    report["finished"] = datetime.now(timezone.utc).isoformat()
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
