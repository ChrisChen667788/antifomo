"""Compare actual Anti-FOMO local memory recall with the same synthetic cases used in the MemOS component probe."""

import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
os.environ.update(
    DATABASE_URL="sqlite://",
    WECHAT_AGENT_AUTO_START="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
)
from test_commercial_memory import approved, candidate, context


def run():
    data = json.loads((ROOT / "docs/r13/memos/role-skill-cases.json").read_text())
    with closing(context.__wrapped__()) as fixture:
        ctx = next(fixture)
        db, service, scope, principal, _ = ctx
        names = {}
        for key, role, name, steps, boundary in data["fixtures"]:
            row = approved(
                ctx,
                candidate(
                    key,
                    content="；".join((name, role, steps, boundary)),
                    kind="procedure",
                    audience="project",
                ),
            )
            names[row.id] = key

        def recall(query):
            result = service.recall(
                db, scope=scope, principal=principal, query=query, limit=3
            )
            return [
                {"id": names[x.id], "overlap": x.lexical_overlap} for x in result.items
            ]

        trials = []
        for expected, query, group in data["queries"]:
            results = recall(query)
            ids = [r["id"] for r in results]
            trials.append(
                {
                    "expected": expected,
                    "query": query,
                    "type": group,
                    "top1": ids[:1] == [expected],
                    "inFirst3": expected in ids,
                    "candidates": results,
                }
            )
        pending = service.propose(
            db,
            scope=scope,
            principal=principal,
            request=candidate(
                "pending",
                content="候选示例草稿仅供评审。",
                audience="project",
                kind="procedure",
            ),
        )
        names[pending.id] = "draft"
        assert "draft" not in [x["id"] for x in recall("候选示例草稿")]
        control = recall("古代乐器箜篌")
        service.revoke(
            db,
            scope=scope,
            principal=principal,
            memory_id=next(k for k, v in names.items() if v == "delivery"),
            reason="演练撤回",
        )
        assert "delivery" not in [x["id"] for x in recall("验收口径")]
        assert "presales" in [x["id"] for x in recall("技术偏离表")]

        def summary(rows):
            return {
                "queries": len(rows),
                "top1": sum(x["top1"] for x in rows),
                "inFirst3": sum(x["inFirst3"] for x in rows),
            }

        report = {
            "implementation": "CommercialMemoryService.recall on 8 approved local project procedures; same names, guides, queries as Tier-1",
            "scope": "In-memory SQLite, synthetic source guard from the project fixture; SQL approval gating and ranking are production code",
            "summary": {
                "all": summary(trials),
                **{
                    t: summary([r for r in trials if r["type"] == t])
                    for t in ["term", "paraphrase"]
                },
            },
            "trials": trials,
            "controls": {
                "unrelatedQueryResultIds": [x["id"] for x in control],
                "pendingExcluded": True,
                "revokedExcluded": True,
                "otherSkillPreserved": True,
            },
        }
        return report


def main(out):
    results = [run() for _ in range(12)]
    first = dict(results[0])
    first["independent_rebuilds"] = {
        "count": len(results),
        "why": "Equal lexical overlaps are ordered by fresh application-assigned UUID. Rebuilds repeat the same 8 questions, not additional business samples.",
        "all_top1_distribution": dict(Counter(r["summary"]["all"]["top1"] for r in results)),
        "all_top3_distribution": dict(Counter(r["summary"]["all"]["inFirst3"] for r in results)),
        "summaries": [r["summary"] for r in results],
    }
    out.write_text(json.dumps(first, ensure_ascii=False, indent=2) + "\n")
    print(first["independent_rebuilds"]["all_top1_distribution"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    main(parser.parse_args().out)
