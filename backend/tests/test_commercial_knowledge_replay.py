"""Frozen query set separate from the domain ranking code; this is engineering recall."""

from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
from uuid import UUID

from app.schemas.commercial_knowledge import KnowledgeReview
from app.services import commercial_knowledge as kb
from test_commercial_knowledge import answer
from test_commercial_business import ctx
from test_commercial_playbook import imported

SET = json.loads((Path(__file__).parent / "fixtures/commercial_knowledge/retrieval-contract.json").read_text())


def test_thirty_fixed_queries_and_non_usable_cases(ctx):
    db, space, (owner, reviewer, viewer, outside), *_ = ctx
    _, source = imported(ctx, "formal-report.json")
    ids = {}
    for key, (title, body, state) in SET["answers"].items():
        meta = {"title": title, "body": body, "idempotency_key": key}
        if state == "expired":
            meta["expires_at"] = datetime.now(UTC) - timedelta(days=1)
        if state == "private":
            meta["usage_scope"] = "owner"
        saved = kb.edit(db, owner, answer(space, source, **meta), kind=kb.ANSWER)
        ids[key] = saved["id"]
        if state == "usable":
            kb.review(
                db,
                reviewer,
                UUID(saved["id"]),
                KnowledgeReview(
                    space_id=space,
                    expected_revision=1,
                    idempotency_key="approve",
                    decision="approve",
                    reason="合成样本复核",
                ),
            )
    correct = 0
    failed = []
    for query, key, state in SET["cases"]:
        rows = kb.search(db, viewer, space, kind=kb.ANSWER, q=query)["items"]
        if state == "usable":
            ok = bool(rows and rows[0]["id"] == ids[key] and rows[0]["usable"])
        elif state in {"draft", "expired"}:
            ok = any(row["id"] == ids[key] and not row["usable"] and row["review_state"] == state for row in rows)
        else:
            ok = not rows
        correct += ok
        if not ok:
            failed.append(query)
    receipt = {
        "milestone": "2.15",
        "scope": "fixed synthetic questions, separate labels, no human blind review",
        "registered": len(SET["cases"]),
        "passed": correct,
        "failed": failed,
        "query_labels": dict(
            (mode, sum(c[2] == mode for c in SET["cases"])) for mode in sorted({c[2] for c in SET["cases"]})
        ),
    }
    output = os.environ.get("R5_KNOWLEDGE_RECEIPT")
    if output:
        Path(output).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    assert correct == len(SET["cases"]), failed
