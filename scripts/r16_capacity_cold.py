"""PG cold application waves and unfiltered authorization controls for 2.158.

One clean cluster per trial, rotated order of levels. Compilation, session pool and
the ASGI application are new for each data size. ANALYZE necessarily warms PG;
these are not host disk cold-cache measurements. Never drop the OS cache.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from unittest.mock import patch
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

from r16_capacity import Probe, TRIALS, access, base, fingerprint, measure, observe_duration


class PageProbe(Probe):
    """Break out first-pass row fetching from proof validation."""
    @contextmanager
    def active(self):
        original = access.checked_batches
        service = base.memory.CommercialMemoryService
        authorize = service._authorize

        def timed_authorize(db, *args, **kw):
            start = perf_counter()
            try:
                return authorize(db, *args, **kw)
            finally:
                if "probe" in db.info and "first" not in db.info["probe"]:
                    observe_duration(db.info["probe"], "role_ms", start)

        def batches(service, db, scope, principal, cursor, **kw):
            stats = db.info["probe"]

            class ObservedCursor:
                def partitions(self, size):
                    partitions = iter(cursor.partitions(size))
                    while True:
                        start = perf_counter()
                        part = next(partitions, None)
                        if "first" not in stats:
                            observe_duration(stats, "fetch_ms", start)
                        if part is None:
                            break
                        yield part

            yield from original(service, db, scope, principal, ObservedCursor(), **kw)

        with (patch.object(access, "checked_batches", batches),
              patch.object(service, "_authorize", staticmethod(timed_authorize)),
              super().active()):
            yield self

    def observe(self, conn, cursor, stmt, params, *args):
        super().observe(conn, cursor, stmt, params, *args)
        stats = conn.info.get("probe")
        if stats and "first" not in stats and "commercial_memory_records" in stmt:
            stats["_open"] = perf_counter()

    def finish(self, conn, cursor, stmt, params, *_):
        stats = conn.info.get("probe")
        if stats and "_open" in stats:
            observe_duration(stats, "open_ms", stats.pop("_open"))
        super().finish(conn, cursor, stmt, params, *_)



def full_control(probe, size, actor):
    """An ordinary domain query should match every authorized fixture card."""
    tag = base.LABEL[actor]
    stats = {"actor": tag, "selects": 0, "duplicates": 0}
    probe.calls[tag] = stats
    start = perf_counter()
    response = probe.client.post(
        probe.route, headers={"authorization": "Bearer " + probe.tokens[actor], "x-fixture": tag},
        json={"query": "核实移交资料和资格依据", "limit": 50},
    )
    stats["ms"] = base.now(start)
    probe.calls.pop(tag)
    stats.pop("_cpu", None)
    authorized = stats.pop("ids")
    expected = base.expected(size, actor)
    actual = [UUID(r["id"]) for r in response.json()["items"]]
    stats.update(
        status=response.status_code, missing=len(expected - authorized),
        leaked=len((set(actual) | authorized) - expected),
        expected_sha256=base.digest(expected), result_sha256=base.digest(actual),
        wrong_order=actual != sorted(expected)[:50],
    )
    stats["ok"] = all((
        response.status_code == 200, not stats["leaked"], not stats["missing"],
        not stats["wrong_order"], not stats["duplicates"], stats["rankable"] == len(expected),
    ))
    return stats


def wave(url, trial):
    base.upgrade(url, "head")
    loader = base.create_engine(url)
    samples = []
    try:
        tokens = base.actors(loader)
        previous = 0
        for size in base.SIZES:
            with loader.begin() as conn:
                base.insert(conn, previous + 1, size)
                conn.exec_driver_sql("ANALYZE")
            previous = size
            levels = base.LEVELS[trial:] + base.LEVELS[:trial]
            waves = []
            for level in levels:
                engine = base.create_engine(url, pool_size=14, pool_timeout=45)
                try:
                    with PageProbe(engine, tokens).active() as probe:
                        waves.append(measure(probe, size, level, cold=True))
                        if level == levels[-1]:
                            checks = [full_control(probe, size, actor) for actor in (base.OWNER, base.PEER)]
                            print("full", size, [c["ok"] for c in checks], flush=True)
                            samples.append({"size": size, "waves": waves, "full": checks})
                finally:
                    engine.dispose()
    finally:
        loader.dispose()
    return {"samples": samples}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    src = fingerprint()
    data = {"driver": sha256(Path(__file__).read_bytes()).hexdigest(), "seed": base.SEED,
            "source": src, "trials": []}
    for trial in range(TRIALS):
        with TemporaryDirectory(prefix="af158-", dir="/tmp") as d:
            result = base.pg_rehearsal(Path(d), args.pg_bin.resolve(), lambda url, _: wave(url, trial))
        data["trials"].append({"trial": trial+1, **result})
        assert fingerprint() == src
        args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"))+"\n")
    assert all(not any(w["failed"] for w in s["waves"]) and all(c["ok"] for c in s["full"])
               for t in data["trials"] for s in t["samples"])


if __name__ == "__main__":
    main()
