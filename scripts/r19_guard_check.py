"""Paired material-boundary checks on both libraries. Inputs fixed before the patch."""

import json
import os
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import r19_search as study

PIN = "3c77da03416194c3905c69adc6a6731ee52a3aee3d32435807008ad05c537db7"


def evaluate(path, digest, output):
    assert study.sha(path) == digest
    cases = [line.split("\t") for line in path.read_text().splitlines()]
    result = {"input": digest, "implementation": study.seal()["sha256"], "trial": {}}
    with TemporaryDirectory() as folder:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{folder}/base.sqlite",
            LANGSMITH_TRACING="false",
            RESEARCH_JOB_WORKER_ENABLED="false",
            PENDING_ITEM_RECOVERY_ENABLED="false",
            WECHAT_AGENT_AUTO_START="false",
        )
        for variant in ("original", "transfer"):
            with TemporaryDirectory(dir=folder) as temp, study.logged_in(temp) as team:
                rows, _, refs = study.replay(team, variant, cases)
            group = {"rows": rows, "source_checks": refs}
            for mode in ("baseline", "task", "final"):
                group[mode] = {
                    "correct": [
                        r["index"] for r in rows if r["expected"] and r[mode]["top"] == r["expected"]
                    ],
                    "false_positives": [r["index"] for r in rows if not r["expected"] and r[mode]["top"]],
                }
            group["unsafe_options"] = [r["index"] for r in rows if not r["expected"] and r["offered"]]
            result["trial"][variant] = group
            print(path.name, variant, {k: v for k, v in group.items() if k != "rows"})
    with output.open("x") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    evaluate(study.REPORT / "boundary.tsv", PIN, dest / "boundary.json")
    evaluate(study.REPORT / "holdout.tsv", study.PIN, dest / "postfix.json")
