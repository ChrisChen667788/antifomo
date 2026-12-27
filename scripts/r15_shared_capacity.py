"""Re-run the local arm of the archived 48-question HTTP protocol. No provider configured."""

import argparse
import hashlib
import json
import os
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory

from r14_memory_load import (
    accounts,
    measure,
    ok,
    pg_rehearsal,
    prepare,
    review_procedure,
    sessions,
    sql_sample,
    upgrade,
)
from r14_paired import BOOK, DATA, ROLES, body
from sqlalchemy import create_engine, update
from app.models.commercial_workspace import OrganizationProfile


def trial(url, folder, number):
    upgrade(url, "head")
    actors, logins = accounts(url)
    engine = create_engine(url)
    with engine.begin() as con:
        con.execute(
            update(OrganizationProfile).values(
                payload={"memory_policy": {"memos_enabled": False, "team_promotion_enabled": True}}
            )
        )
    engine.dispose()
    env = {
        **os.environ,
        "COMMERCIAL_MEMORY_CONFIG_PATH": "",
        "COMMERCIAL_TEAM_MODE": "true",
        "DATABASE_URL": str(url),
    }
    with sessions(env, folder, logins) as call:
        _, project, _, ref = prepare(call, actors, "\n" + "\n".join(map(body, DATA["cards"])))
        root = "/api/commercial/spaces/" + actors["space"] + "/memories"
        scope = "?project_id=" + project
        records = {}
        labels = {}
        for card in DATA["cards"]:
            key, actor = card[0], ROLES[card[1]]
            candidate = ok(
                call(
                    actor,
                    "POST",
                    root + "/candidates" + scope,
                    {
                        "audience": "project",
                        "destination": "local",
                        "kind": "procedure",
                        "content": body(card),
                        "idempotency_key": "r15-same-" + key,
                        "source_refs": [ref],
                    },
                )
            )
            reviewer = "editor" if actor == "admin" else "admin"
            row = review_procedure(call, actor, reviewer, root + "/" + candidate["id"], candidate, scope)
            assert row["owner_user_id"] != row["reviewer_user_id"]
            records[key] = row
            labels[row["id"]] = key

        def local(actor, query, unused=False):
            return call(
                actor,
                "POST",
                root + "/recall" + scope,
                {"query": query, "limit": 1, "use_providers": False},
            )

        # The R14 sampler calls twice. Both calls here are local; do not label the second as assisted.
        counts = list(sql_sample(folder, url, local).values())
        sequence = [(ROLES[role], *bank[j]) for j in range(12) for role, bank in DATA["questions"].items()]
        assert len({r[-1] for r in sequence}) == 48
        batches = []
        for level in (1, 4, 10):
            results = {}

            def answer(task):
                actor, kind, expected, question = task
                response = local(actor, question)
                if response.status_code != 200:
                    return response.status_code, False
                data = response.json()
                assert not data["provider_status"]
                found = "-"
                for row in data["items"]:
                    found = labels[row["id"]]
                    assert all(
                        row[k] == records[found][k] for k in ("content", "source_refs", "content_digest")
                    )
                results[question] = found
                return 200, True

            item = measure("16_local", level, sequence, answer)
            item["expected"] = [r[-2] for r in sequence]
            item["actual"] = [results.get(r[-1], "failure") for r in sequence]
            batches.append(item)
        return {"trial": number, "selects": counts, "batches": batches}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pg-bin", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    files = [Path(__file__)] + [
        root / "backend/app/services" / f"commercial_{part}.py"
        for part in ("memory", "memory_access", "memory_bridge", "experience_rank", "identity")
    ]
    result = {
        "build": hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest(),
        "seed": "r14/questions.json, original order",
        "card_count": 16,
        "sources": 1,
        "timeout_seconds": 45,
        "questions_sha256": hashlib.sha256(BOOK.read_bytes()).hexdigest(),
        "trials": [],
        "assisted": "not_run",
    }
    for number in range(1, 4):
        with TemporaryDirectory(prefix="af147same-", dir="/tmp") as d:
            result["trials"].append(
                pg_rehearsal(Path(d), args.pg_bin.resolve(), lambda url, _: trial(url, Path(d), number))
            )
        p95 = statistics.median(t["batches"][-1]["p95_ms"] for t in result["trials"])
        selects = max(max(t["selects"]) for t in result["trials"])
        result["historical_r14_local"] = {"selects": 373, "p95_10_ms": 2267.157, "path": "docs/r14/load"}
        result["p95_10_ms"] = p95
        result["reductions_pct"] = {
            "selects": round((1 - selects / 373) * 100, 2),
            "p95_10": round((1 - p95 / 2267.157) * 100, 2),
        }
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    assert result["reductions_pct"]["selects"] >= 70
    assert result["reductions_pct"]["p95_10"] >= 50
    assert all(batch["matched"] == 48 for t in result["trials"] for batch in t["batches"])


if __name__ == "__main__":
    main()
