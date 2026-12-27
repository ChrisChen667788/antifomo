"""Run the regular commercial checks against an empty, disposable PostgreSQL cluster."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from r5_migration_rehearsal import pg_rehearsal

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True, help="Local initdb, pg_ctl and postgres directory")
    parser.add_argument("--receipt", type=Path, required=True, help="Output file for the check:commercial receipt")
    args = parser.parse_args()
    env = dict(os.environ, COMMERCIAL_CHECK_OUTPUT=str(args.receipt.resolve()), NEXT_TELEMETRY_DISABLED="1",
               ANTIFOMO_TEST_PG_BIN=str(args.pg_bin.resolve()),
               LLM_PROVIDER="mock", STRATEGY_LLM_PROVIDER="mock", WECHAT_AGENT_AUTO_START="false")

    def check(url, _restore):
        subprocess.run(["npm", "run", "check:commercial"], cwd=ROOT,
                       env={**env, "COMMERCIAL_TEST_POSTGRES_URL": str(url)}, check=True)
        return {"status": "passed"}

    # PostgreSQL socket names on macOS have a short path limit.
    with tempfile.TemporaryDirectory(prefix="af-r6-", dir="/tmp") as temp:
        print(pg_rehearsal(Path(temp), args.pg_bin.resolve(), check))


if __name__ == "__main__":
    main()
