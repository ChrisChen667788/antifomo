"""Isolated workload, recovery and lease checks with no live services."""

import base64
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import timedelta
from threading import Barrier
from uuid import UUID

import enterprise_ops as ops
import enterprise_restore as restore_cli
import pytest
from forecast_io import instant

OWNER, WORKER, SPACE, PROJECT, OTHER = (str(UUID(int=n)) for n in range(1, 6))
NOW = "2026-12-30T00:00:00+00:00"
SOURCE = {"revision": 7, "title": "授权演练", "stage": "lead", "next_action": "复核"}
DOC = {"label": "review", "source": "PRIVATE-source", "attachment": "ZW50ZXJwcmlzZQ=="}


def context():
    return {
        "actor": OWNER,
        "admins": [OWNER],
        "space": SPACE,
        "project": PROJECT,
        "region": "SG",
        "now": NOW,
        "editors": [OWNER, WORKER],
        "_tickets": {OWNER: "a" * 64, WORKER: "b" * 64},
        "basis": "c" * 64,
    }


def later(ctx, seconds):
    return dict(ctx, now=(instant(ctx["now"]) + timedelta(seconds=seconds)).isoformat())


def run(ctx, state, action, **fields):
    return ops.run(ctx, state, dict(action=action, **fields))


def refuse(ctx, state, action, **fields):
    previous = deepcopy(state)
    with pytest.raises(ValueError):
        run(ctx, state, action, **fields)
    assert state == previous


def submit(ctx, state, label="review", priority="normal"):
    run(ctx, state, "document", **dict(DOC, label=label))
    return run(ctx, state, "enqueue", label=label, priority=priority)["job"]


def sample(ctx, n):
    # 25 independent 8 KiB attachments per project. Exercise the actual write path.
    items = []
    for i in range(0, n, 25):
        project = str(UUID(int=100 + i))
        owner = dict(ctx, project=project)
        state = {}
        for k in range(i, min(i + 25, n)):
            payload = k.to_bytes(4, "big") * 2048
            run(
                owner,
                state,
                "document",
                label=f"ref-{k}",
                source=f"sample-{k}",
                attachment=base64.b64encode(payload).decode("ascii"),
            )
        records = {name: (0, {}) for name in ops.MODULES}
        records["ops"] = (len(state["documents"]), state)
        items.append((project, dict(SOURCE), records))
    return ops.snapshot(ctx, items)


def verify(pack, **kw):
    return ops.restore(pack, region="SG", space=SPACE, expected=pack["digest"], **kw)


def reseal(pack):
    pack["digest"] = ops.digest({k: v for k, v in pack.items() if k != "digest"})


@pytest.mark.parametrize("n", [1, 100, 300])
def test_540_541_restore_measurements(tmp_path, n):
    package = sample(context(), n)
    current = deepcopy(package)
    row = current["projects"][-1]
    row["source"].update(revision=8, next_action="已交接")
    row["source_hash"] = ops.digest(row["source"])
    reseal(current)
    target = tmp_path / "export.sqlite"
    report = verify(package, current=current, path=target)
    assert report["projects"] == (n + 24) // 25
    assert report["attachments"] == n and report["objects"] == 6 * report["projects"]
    assert report["differences"] == [
        {"project": row["project"], "module": "source", "backup": 7, "live": 8}
    ]
    with closing(sqlite3.connect(f"file:{target}?mode=ro", uri=True)) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        assert db.execute("select region,space,digest from manifest").fetchone() == (
            "SG",
            SPACE,
            package["digest"],
        )
        records = [
            json.loads(x[0])
            for x in db.execute("select payload from objects where kind='ops'")
        ]
        assert sum(len(r["documents"]) for r in records) == n
    print(
        json.dumps(
            {**report, "differences": len(report["differences"])}, sort_keys=True
        )
    )


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate",
        "encoded",
        "source",
        "module",
        "digest",
        "label",
        "payload",
        "revision",
        "region",
        "scope",
        "current",
    ],
)
def test_540_tampering_is_atomic_even_with_recomputed_envelope(tmp_path, fault):
    package = sample(context(), 1)
    current = deepcopy(package)
    row = package["projects"][0]
    unit = row["modules"]["ops"]
    doc = unit["data"]["documents"]["ref-0"]
    if fault == "duplicate":
        package["projects"].append(deepcopy(row))
    elif fault == "encoded":
        doc["attachment"] = "@@@"
    elif fault == "source":
        row["source"]["stage"] = "stale"
    elif fault == "module":
        row["modules"].pop("commerce")
    elif fault == "digest":
        unit["digest"] = "x"
    elif fault == "label":
        doc["label"] = "other"
    elif fault == "payload":
        doc["attachment"] = "YQ=="
    elif fault == "revision":
        unit["revision"] = True
    elif fault == "region":
        package["region"] = "GB"
    elif fault == "scope":
        row["project"] = OTHER
        for name, entry in row["modules"].items():
            entry["digest"] = ops.digest(
                [OTHER, name, entry["revision"], entry["data"]]
            )
    elif fault == "current":
        current["projects"][0]["source"]["title"] = "changed"
    if fault != "digest":
        unit["digest"] = ops.digest(
            [row["project"], "ops", unit["revision"], unit["data"]]
        )
    reseal(package)
    target = tmp_path / "target"
    with pytest.raises(ValueError):
        verify(package, path=target, current=current)
    assert not target.exists()


def test_541_cli_large_package_no_overwrite_and_no_identifiers(tmp_path, capsys):
    package = sample(context(), 100)
    source = tmp_path / "pack.json"
    target = tmp_path / "restore.db"
    source.write_bytes(ops.raw({"package": package}))
    assert source.stat().st_size > 524288
    args = [
        str(source),
        str(target),
        "--space",
        SPACE,
        "--region",
        "SG",
        "--expected",
        package["digest"],
        "--compare",
        str(source),
    ]
    assert restore_cli.main(args) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["differences_by_module"] == {}
    assert SPACE not in out and "sample-" not in out
    before = target.read_bytes()
    assert restore_cli.main(args) == 2
    assert target.read_bytes() == before
    args[1] = str(tmp_path / "refused")
    args[7] = "0" * 64
    assert restore_cli.main(args) == 2
    source.write_bytes(b'{"package":{},"package":{}}')
    assert restore_cli.main(args) == 2 and not (tmp_path / "refused").exists()
    assert all(
        json.loads(line) == {"error": "restore_refused"}
        for line in capsys.readouterr().err.splitlines()
    )


def test_542_maintenance_allows_monitoring_only():
    ctx = context()
    user = dict(ctx, actor=WORKER)
    s = {}
    job = submit(ctx, s)
    refuse(user, s, "maintenance", enabled=True)
    refuse(ctx, s, "maintenance", enabled=1)
    run(ctx, s, "maintenance", enabled=True)
    assert run(user, s, "queue")["queue"][0]["status"] == "queued"
    for action, args in [
        ("document", DOC),
        ("lease", {"job": job}),
        ("enqueue", {"label": "review", "priority": "normal"}),
    ]:
        refuse(ctx, s, action, **args)
    run(ctx, s, "maintenance", enabled=False)
    assert run(user, s, "lease", job=job)["attempt"] == 1


def test_543_priority_age_and_retries():
    ctx = context()
    s = {}
    for p in ("normal", "urgent", "batch"):
        submit(ctx, s, p, p)
    report = run(later(ctx, 300), s, "queue")
    assert [r["priority"] for r in report["queue"]] == ["urgent", "normal", "batch"]
    assert [r["alert"] for r in report["queue"]] == [True, True, False]
    first = report["queue"][0]["id"]
    run(later(ctx, 301), s, "lease", job=first)
    run(later(ctx, 361), s, "lease", job=first)
    late = run(later(ctx, 426), s, "queue")
    assert late["priorities"]["urgent"] == {
        "pending": 1,
        "running": 0,
        "retries": 1,
        "alerts": 1,
        "oldest_seconds": 5,
    }
    assert late["priorities"]["normal"]["oldest_seconds"] == 426


def test_544_parallel_takeover_stale_result_and_single_commit():
    ctx = context()
    s = {}
    job = submit(ctx, s)
    run(ctx, s, "lease", job=job)
    at = later(ctx, 60)
    refuse(at, s, "finish", job=job, attempt=1)

    def race(fn):
        gate = Barrier(2)

        def compete():
            gate.wait(timeout=5)
            try:
                return fn()
            except ValueError:
                return None

        with ThreadPoolExecutor(2) as workers:
            replies = list(workers.map(lambda _: compete(), range(2)))
        assert len([x for x in replies if x]) == 1
        return next(x for x in replies if x)

    assert race(lambda: run(at, s, "lease", job=job))["attempt"] == 2
    refuse(at, s, "finish", job=job, attempt=1)
    refuse(dict(at, actor=WORKER), s, "finish", job=job, attempt=2)
    assert race(lambda: run(at, s, "finish", job=job, attempt=2))["verified"]
    assert s["events"]["finish"] == 1
    assert ops.queue(later(ctx, 3600), s)[0]["age"] == 60


def test_544_exhausted_lease_never_restarts():
    ctx = context()
    s = {}
    job = submit(ctx, s)
    for n in range(ops.MAX_ATTEMPTS):
        assert run(later(ctx, n * 60), s, "lease", job=job)["attempt"] == n + 1
    assert run(later(ctx, 360), s, "lease", job=job) == {"stopped": "exhausted"}
    refuse(later(ctx, 361), s, "lease", job=job)


@pytest.mark.parametrize(
    "kind", ["submitter", "worker", "replacement", "source", "bytes"]
)
def test_545_grants_and_documents_are_rechecked(kind):
    ctx = context()
    s = {}
    job = submit(ctx, s)
    worker = dict(ctx, actor=WORKER)
    run(worker, s, "lease", job=job)
    expected = "revoked"
    if kind == "submitter":
        worker["editors"] = [WORKER]
    elif kind == "worker":
        worker["_tickets"] = {OWNER: "a" * 64}
        refuse(worker, s, "finish", job=job, attempt=1)
        worker["actor"] = OWNER
    elif kind == "replacement":
        worker["_tickets"] = {OWNER: "a" * 64, WORKER: "d" * 64}
    elif kind == "source":
        worker["basis"] = "e" * 64
        expected = "changed"
    elif kind == "bytes":
        s["documents"]["review"] = ops.document("review", "updated", "YQ==")
        expected = "changed"
    assert run(worker, s, "lease", job=job) == {"stopped": expected}
    refuse(ctx, s, "lease", job=job)
    assert "result" not in s["jobs"][job]


def test_546_diagnostics_no_personal_fields_or_grants():
    ctx = context()
    s = {}
    key = submit(ctx, s)
    run(ctx, s, "lease", job=key)
    result = run(ctx, s, "queue")
    body = ops.raw(result).decode()
    assert all(
        token not in body
        for token in (
            DOC["label"],
            DOC["source"],
            DOC["attachment"],
            OWNER,
            ctx["basis"],
            "a" * 64,
        )
    )
    assert result["events"] == {"document": 1, "enqueue": 1, "lease": 1}
    sanitized = deepcopy(s)
    sanitized["queue"] = result["queue"]
    sanitized["jobs"][key].pop("ticket")
    sanitized["jobs"][key].pop("authorization")
    assert "finish" in {x["cmd"]["action"] for x in ops.examples(ctx, sanitized)}
    assert ops.examples(ctx, {})[4]["cmd"]["action"] == "document"


def test_548_region_and_organization_isolation(tmp_path):
    ctx = context()
    s = {}
    submit(ctx, s)
    package = sample(ctx, 1)
    for other in (
        dict(ctx, space=OTHER),
        dict(ctx, region="GB"),
        dict(ctx, project=OTHER),
    ):
        refuse(other, s, "queue")
        refuse(other, s, "document", **DOC)
        if other["project"] == ctx["project"]:
            with pytest.raises(ValueError):
                ops.restore(
                    package,
                    space=other["space"],
                    region=other["region"],
                    expected=package["digest"],
                    path=tmp_path / "bad.db",
                )
    assert not (tmp_path / "bad.db").exists()


def test_invalid_limits_do_not_change_initial_state():
    ctx = context()
    state = {}
    for attachment in [
        "YQ=",
        "YQ==\n",
        "YR==",
        None,
        base64.b64encode(b"x" * (ops.MAX_ATTACHMENT + 1)).decode(),
    ]:
        refuse(ctx, state, "document", **dict(DOC, attachment=attachment))
    refuse(ctx, state, "enqueue", label="none", priority="urgent")
    submit(ctx, state)
    refuse(ctx, state, "enqueue", label="review", priority="normal")
    refuse(ctx, state, "document", **DOC)
    refuse(ctx, state, "document", **dict(DOC, label="constructor"))
    refuse(ctx, state, "document", **dict(DOC, source="x" * 32001))


def test_restore_rejects_incomplete_lease_and_extra_diagnostics():
    ctx = context()
    s = {}
    key = submit(ctx, s)
    run(ctx, s, "lease", job=key)
    run(ctx, s, "finish", job=key, attempt=1)

    def export():
        states = {name: (0, {}) for name in ops.MODULES}
        states["ops"] = (4, s)
        return ops.snapshot(ctx, [(PROJECT, SOURCE, states)])

    package = export()
    assert verify(package)["attachments"] == 1
    job = s["jobs"][key]
    job.pop("ticket")
    with pytest.raises(ValueError):
        export()
    job["ticket"] = "d" * 64
    job["diagnostics"] = "PII"
    with pytest.raises(ValueError):
        export()
    del job["diagnostics"]
    job["committed"] = job["until"]
    with pytest.raises(ValueError):
        export()
