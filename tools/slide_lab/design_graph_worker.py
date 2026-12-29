"""Native MemOS graph component probe. Run only from design_graph_trial."""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

TENANT = "design_trial"
REASONS = ("tone", "balance", "icon")


def _check(value, operation):
    if not value:
        raise RuntimeError(f"graph check failed: {operation}")


def _state(graph):
    nodes = {n["id"]: {**n, "current": ""} for n in graph["nodes"]}
    edges = {(e["source"], e["type"], e["target"]) for e in graph["edges"]}
    for source, rel, target in edges:
        if rel == "CURRENT":
            nodes[source]["current"] = target
    return nodes, edges


def _vector(reason):
    # Exact categorical lookup only. No learned semantic representation.
    return [int(reason == label) for label in REASONS] + [int(reason not in REASONS)]


def _sync(db, before, after, stats):
    old, links = _state(before)
    new, desired = _state(after)
    for a, rel, b in sorted(links - desired):
        db.delete_edge(a, b, rel, user_name=TENANT)
        stats["delete_edge"] += 1
    for key in sorted(old.keys() - new.keys()):
        db.delete_node(key, user_name=TENANT)
        stats["delete_node"] += 1
        _check(db.get_node(key, user_name=TENANT) is None, "purge")
        _check(not db.get_edges(key, user_name=TENANT), "purge edges")
    for key, n in new.items():
        if key not in old:
            value = n["value"]
            db.add_node(
                key,
                f"{n['kind']} {value}",
                {
                    "kind": n["kind"],
                    "current": n["current"],
                    "value": value,
                    "status": "activated",
                    "memory_type": "LongTermMemory",
                    "embedding": _vector(value if n["kind"] == "reason" else None),
                },
                user_name=TENANT,
            )
            stats["add_node"] += 1
        elif old[key] != n:
            db.update_node(key, {"current": n["current"]}, user_name=TENANT)
            stats["update_node"] += 1
    for a, rel, b in sorted(desired - links):
        db.add_edge(a, b, rel, user_name=TENANT)
        stats["add_edge"] += 1


def _verify(db, graph, stats):
    nodes, edges = _state(graph)
    found = set()
    for k, n in nodes.items():
        row = db.get_node(k, user_name=TENANT)
        _check(
            row
            and all(
                row["metadata"].get(key) == n[key]
                for key in ("kind", "current", "value")
            ),
            "stored fields",
        )
        _check(not db.get_node(k, user_name="other_trial"), "tenant read")
        found.update(
            (e["from"], e["type"], e["to"])
            for e in db.get_edges(k, direction="OUTGOING", user_name=TENANT)
        )
        stats["verified_nodes"] += 1
    _check(found == edges, "topology")
    stats["verified_edges"] += len(found)
    # Traverse the DB itself, not the expected graph. A past reason must not
    # match the active subject after a correction.
    for label in REASONS:
        matches = db.search_by_embedding(_vector(label), TENANT, top_k=5)
        expected = {
            n["id"]
            for n in nodes.values()
            if n["kind"] == "reason" and n["value"] == label
        }
        _check({row["id"] for row in matches} == expected, "vector lookup")
        _check(
            not db.search_by_embedding(_vector(label), "other_trial"), "tenant search"
        )
        actual = {}
        for match in matches:
            for step in db.get_neighbors(match["id"], "BECAUSE", "in"):
                for subject in db.get_neighbors(step, "CURRENT", "in"):
                    read = lambda key: db.get_node(key, user_name=TENANT)["metadata"][
                        "value"
                    ]
                    actual[read(subject)] = [
                        read(key) for key in db.get_neighbors(subject, "ADOPTED")
                    ]
        reference = {
            s["subject"]: [s["adopted"]] if s["adopted"] else []
            for s in graph["stories"]
            if label in s["history"][-1]["reason"]
        }
        _check(actual == reference, "active reason to adopted draft")
        stats["reason_queries"] += 1
    return {"nodes": len(nodes), "edges": len(edges), **graph["summary"]}


def run(source, phase, user, deps):
    work = Path.cwd()
    _check(
        re.fullmatch(r"af_trial_[a-f0-9]{32}", user)
        and phase in ("populate", "resume")
        and work.stat().st_uid == os.geteuid()
        and not work.stat().st_mode & 0o077
        and (work / ".s.PGSQL.5432").is_socket()
        and (work / "db/postmaster.pid").read_text().splitlines()[1]
        == str(work / "db"),
        "trial workspace",
    )
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/acceptance"))
    from v4_memos import PIN, block, verify

    sys.addaudithook(block)
    verify(source)
    sys.path[:0] = [str(source), *deps]
    from memos import __version__
    from memos.configs.graph_db import PostgresGraphDBConfig
    from memos.graph_dbs.postgres import PostgresGraphDB

    _check(
        __version__ == "2.0.36"
        and Path(sys.modules[PostgresGraphDB.__module__].__file__)
        .resolve()
        .is_relative_to(source),
        "pinned MemOS source",
    )
    cfg = PostgresGraphDBConfig(
        host=str(work),
        port=5432,
        user=user,
        password="",
        user_name=TENANT,
        db_name="postgres",
        shard_count=1,
        schema_name="design_trial",
        minconn=1,
        maxconn=2,
        fulltext_config="simple",
        embedding_dimension=len(REASONS) + 1,
    )
    db = PostgresGraphDB(cfg)
    try:
        conn = db._get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT current_setting('server_version'), current_setting('listen_addresses'), "
                    "extversion FROM pg_extension WHERE extname='vector'"
                )
                pg, address, vector = cur.fetchone()
                _check(not address, "no TCP")
        finally:
            db._put_conn(conn)
        result = work / "stats.json"
        series = json.loads((work / "stages.json").read_text())
        previous = {"nodes": [], "edges": []}
        if phase == "populate":
            report = {
                "memos": __version__,
                "source_sha256": PIN,
                "postgres": pg,
                "pgvector": vector,
                "tcp": False,
                "embedding": "one-hot synthetic reason tags",
                "stages": {},
                "counts": {},
            }
            names = ("initial", "correction")
        else:
            report = json.loads(result.read_text())
            names = ("revoke", "reconsent", "withdraw", "clear")
            previous = series["correction"]
        stats = Counter(report["counts"])
        if phase == "resume":
            report["stages"]["restart"] = _verify(db, previous, stats)
            _check(
                report["stages"]["restart"] == report["stages"]["correction"], "restart"
            )
        for name in names:
            current = series[name]
            _sync(db, previous, current, stats)
            report["stages"][name] = _verify(db, current, stats)
            previous = current
        if phase == "resume":
            _check(
                not db.get_all_memory_items(scope="LongTermMemory", user_name=TENANT),
                "empty database",
            )
        report["counts"] = dict(stats)
        result.write_text(json.dumps(report, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4:])
