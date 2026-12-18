"""2.166.1 local, disposable rehearsal. No URL, password or deployment input."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory


def capture(pg_bin, dest):
    # Run this CLI in a dedicated process; never reuse a running application.
    with TemporaryDirectory(prefix="af-capacity-") as wd:
        os.environ.update(
            DATABASE_URL="sqlite:///" + wd + "/startup.db",
            WECHAT_AGENT_AUTO_START="false", COMMERCIAL_MEMORY_CONFIG_PATH="",
            RESEARCH_JOB_WORKER_ENABLED="false", PENDING_ITEM_RECOVERY_ENABLED="false",
            LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", LLM_PROVIDER="mock",
            STRATEGY_LLM_PROVIDER="mock", AF_R15_SPLIT="0",
        )
        from r15_field_load import collect

        dest.mkdir(mode=0o700, parents=True, exist_ok=False)
        raw = collect(Path(wd), dest, pg_bin=pg_bin)
        with (dest / "observations.json").open("x") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pg-bin", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    capture(args.pg_bin, args.out)
