"""Isolated diagnostic for the issued-pair read path. No SQL or bound values in the output."""
from collections import Counter
from contextlib import closing
from functools import wraps
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import argparse
import json
import os

import pytest
from sqlalchemy import event


def probe(url):
    from app.services import commercial_bid_publication as publication
    from r15_field_load import build
    from test_commercial_bid_publication import conversion, finalize, offers
    from test_r12_radar import db_factory
    from test_r5_commercial_journey import migrated_team

    fingerprint = build()
    with pytest.MonkeyPatch.context() as patch, closing(migrated_team(str(url), patch)) as generator:
        team = next(generator)
        offer, _ = offers(team, 2)
        command, status = conversion(offer, finalize(offer), "bid_technical")
        engine = db_factory().kw["bind"]
        path = offer["url"] + "/formats/issued/zip"

        def fetch():
            reply = offer["req"]("editor", "POST", path, command)
            assert reply.status_code == 200 and sha256(reply.content).hexdigest() == status["zip_sha256"]

        fetch()
        stages = ("prepare", "current", "issued_bundle", "request")
        stage = "request"
        times = Counter()
        queries = Counter()
        signatures = Counter()

        def measured(name):
            fn = getattr(publication, name)

            @wraps(fn)
            def timed(*args, **kwargs):
                nonlocal stage
                previous, stage = stage, name
                start = perf_counter_ns()
                try:
                    return fn(*args, **kwargs)
                finally:
                    times[name] += perf_counter_ns() - start
                    stage = previous

            return timed

        def count(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                signatures[sha256((statement + repr(parameters)).encode()).digest()] += 1
                queries[stage] += 1

        for name in stages[:-1]:
            patch.setattr(publication, name, measured(name))
        samples = []
        event.listen(engine, "before_cursor_execute", count)
        try:
            for _ in range(3):
                times.clear()
                queries.clear()
                signatures.clear()
                start = perf_counter_ns()
                fetch()
                times["request"] = perf_counter_ns() - start - sum(times.values())
                samples.append({
                    "ms": {name: round(times[name] / 1e6, 3) for name in stages},
                    "selects": {name: queries[name] for name in stages},
                    "total_selects": sum(queries.values()),
                    "distinct_statement_and_parameters": len(signatures),
                })
        finally:
            event.remove(engine, "before_cursor_execute", count)
        if fingerprint != build():
            raise ValueError("build changed during diagnostic")
        return {"build_sha256": fingerprint, "verified_downloads": len(samples), "serial_probes": samples}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pg-bin", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    os.environ.update(
        DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false", COMMERCIAL_MEMORY_CONFIG_PATH="",
        RESEARCH_JOB_WORKER_ENABLED="false", PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
    )
    import r15_field_load  # The same application and fixture imports as the five-endpoint protocol.
    from r5_migration_rehearsal import pg_rehearsal

    with TemporaryDirectory(prefix="af-diagnose-", dir="/tmp") as wd:
        report = pg_rehearsal(Path(wd), args.pg_bin.resolve(), lambda url, _: probe(url))
    with args.out.open("x") as dest:
        json.dump(report, dest, indent=2)
        dest.write("\n")
