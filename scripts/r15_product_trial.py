"""Use only with a fresh, disposable, synthetic loopback Product service. No personal credentials."""
import argparse
import csv
from contextlib import closing
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import secrets
import tempfile
from time import perf_counter
from uuid import uuid4

import r14_paired as trial
from r15_inheritance import QUESTIONS

BOOK = trial.ROOT / "docs/r15/questions.tsv"


def run(port, folder, patch, group, client):
    base, people = group
    call = trial.add_colleagues(folder, people, client, base)
    cube = "isolated-" + str(uuid4())
    runtime, opp, labels, _, ref, root, suffix = trial.setup(
        call, people, ("http://127.0.0.1:" + str(port), secrets.token_hex(24)), patch, 0,
        binding_options=dict(cube_id=cube, remote_user_id=cube, memos_add_mode="fast",
                             memos_search_mode="mixture", timeout_seconds=60))
    url = f"/api/commercial/opportunities/{opp['id']}/assessments"
    rows = []
    rev = opp["revision"]
    approved = {card[0]: trial.body(card) for card in trial.DATA["cards"]}
    for i, (role, kind, target, query) in enumerate(QUESTIONS):
        case = dict(role=role, kind=kind, target=target, query=query)
        stable = []
        for arm in (["local","memos"] if i % 2 else ["memos","local"]):
            payload = dict(expected_revision=rev, idempotency_key=f"r15-{rev}", problem=query,
                           problem_type="knowledge")
            if arm == "memos":
                payload["memory_mode"] = arm
            begin = perf_counter()
            res = trial.ok(call(trial.ROLES[role], "POST", url, payload))
            latency = round(1000*(perf_counter()-begin), 2)
            rev += 1
            assert rev == res["opportunity_revision"] and res["input"]["memory_mode"] == arm
            assert not res["result"]["memory"]["items"] and not res["result"]["delivery_commitment"]
            stable.append({k:v for k,v in res["result"].items() if k != "memory"})
            ctx = res["private_memory_context"]
            if arm == "local":
                assert not ctx["requested_providers"] and not ctx["provider_status"]
            hits = ctx["items"]
            for h in hits:
                assert h["content"] == approved[labels[h["id"]]] and h["source_refs"] == [ref]
            case[arm] = dict(ids=[labels[h["id"]] for h in hits], ms=latency,
                             provider=ctx["provider_status"].get("memos"),
                             matched_provider=sum(h["retrieval_mode"] == "provider_ranked" for h in hits))
        assert stable[0] == stable[1]
        rows.append(case)
    history = trial.ok(call("editor","GET",url))
    assert "适用岗位" not in json.dumps(history,ensure_ascii=False)
    # The adapter must remain dispensable with a published index and receipts still on disk.
    off = replace(runtime, bindings=())
    patch.setattr(trial.app.state, "commercial_memory_runtime", off)
    fallback = trial.ok(call("service","POST",root+"/recall"+suffix,dict(query="工单计时",use_providers=True)))
    assert labels[fallback["items"][0]["id"]] == "C2" and not fallback["provider_status"]
    detached = trial.ok(call("service","POST",url,dict(expected_revision=rev,
        idempotency_key="disconnected",problem="工单计时",problem_type="knowledge",memory_mode="memos")))
    ctx = detached["private_memory_context"]
    assert ctx["provider_status"] == {"memos":"local_only_provider_unavailable"}
    assert labels[ctx["items"][0]["id"]] == "C2"
    summary = {}
    for arm in ("local","memos"):
        yes = [r for r in rows if r["target"] != "-"]
        correct = [r for r in yes if r[arm]["ids"][:1] == [r["target"]]]
        summary[arm] = dict(top1=len(correct),oral=sum(r["kind"]=="口语" for r in correct),
                           high_risk_recommendations=sum(bool(r[arm]["ids"]) for r in rows if r["kind"]=="高风险"),
                           negative_empty=sum(not r[arm]["ids"] for r in rows if r["target"]=="-"),
                           checked=sum(r[arm]["provider"]=="ranked_registered_ids_only" for r in rows),
                           unavailable=sum(r[arm]["provider"]=="unavailable_local_fallback" for r in rows),
                           with_registered_hits=sum(bool(r[arm]["matched_provider"]) for r in rows),
                           p95_ms=sorted(r[arm]["ms"] for r in rows)[math.ceil(len(rows)*.95)-1])
    return dict(scope="synthetic loopback Product, fast add / mixture search, SQLite authenticated workbench",
                roles=list(trial.ROLES), published=len(labels), identical_rule_outputs=len(rows),
                shared_rows_without_body=len(history), removal_fallback=True,assessment_removal_fallback=True,
                questions_sha256=hashlib.sha256(BOOK.read_bytes()).hexdigest(),
                metrics=summary,rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated-product-port",type=int,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--holdout",action="store_true")
    args = parser.parse_args()
    if args.holdout:
        BOOK = BOOK.with_name("holdout.tsv")
        QUESTIONS = list(csv.reader(BOOK.read_text().splitlines(), delimiter="\t"))[1:]
        assert len(QUESTIONS) == len({q[3] for q in QUESTIONS}) == 52
    if not __debug__ or not 1024 <= args.isolated_product_port < 65536:
        parser.error("Requires assertion checks and a test port.")
    with tempfile.TemporaryDirectory(prefix="af-r15-product-") as d, trial.MonkeyPatch.context() as patch:
        with closing(trial.team.__wrapped__(Path(d),patch)) as team, trial.TestClient(trial.app) as client:
            data = run(args.isolated_product_port,Path(d),patch,next(team),client)
    args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print(data["metrics"])
