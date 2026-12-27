"""Reproducible, isolated project API replay. Run from backend with PYTHONPATH=.:tests:../scripts."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from r17_transfer import BANK, ROOT, ROLES, cohort, write

PIN = "f11c3b6ef94510a4d4f8d55c943135f2d365839c4d79215aeef2c2c4fd7304d2"
REPORT = ROOT / "docs/r18/search"
ARMS = ("baseline", "task")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def seal():
    service = ROOT / "backend/app/services"
    paths = sorted(service.glob("commercial_experience_*.py")) + [
        service / "commercial_memory.py", service / "commercial_skill_search.py",
        service / "commercial_skill_view.py", service / "commercial_authority_guard.py",
        ROOT / "backend/app/schemas/commercial_memory.py", ROOT / "docs/r15/memos/cycle.json",
        BANK, ROOT / "scripts/r18_search.py", ROOT / "scripts/r17_transfer.py",
    ]
    return dict(expected_sha256=PIN, rows=40, arms=list(ARMS), default="baseline",
                criteria="task top1 > baseline, zero positive-to-wrong or lost, zero negative recommendations; never switch automatically",
                sha256={str(p.relative_to(ROOT)): digest(p) for p in paths})


def source(kind):
    raw, roles = cohort()
    if kind == "development":
        return raw["cards"], digest(BANK), list(zip(raw["cycle"]["expected"], raw["queries"], roles, strict=True))
    if seal() != json.loads((REPORT / "seal.json").read_bytes()):
        raise ValueError("Implementation or evaluation script changed since seal")
    bank = REPORT / "holdout.tsv"
    if digest(bank) != PIN:
        raise ValueError("Changed holdout")
    cases = []
    allowed = {c["id"] for c in raw["cards"]} | {x + "-" for x in ROLES}
    for row in bank.read_text().splitlines():
        label, query = row.split("\t")
        assert label in allowed and query.strip()
        cases.append((None if "-" in label else label, query, ROLES[label[0]]))
    unique = {x[1] for x in cases}
    assert len(unique) == 40 and not unique.intersection(raw["queries"])
    return raw["cards"], PIN, cases


def replay(team, raw, cases):
    from test_commercial_r15_search import ok, review_procedure, setup
    req, _ = team
    _, lookup, notice, base, scope = setup(team)
    ref = dict(resource_type="evidence", resource_id=notice["revision_id"],
               revision=notice["version"], content_digest=notice["content_sha256"])
    mapping = {}
    for card in raw:
        item = ok(req("admin", "POST", base+"/candidates"+scope,
                      dict(idempotency_key=card["id"], content=card["content"],
                           audience="project", kind="procedure", source_refs=[ref])))
        review_procedure(req, "admin", "editor", base+"/"+item["id"], item, scope)
        mapping[item["id"]] = card["id"]
    rows = []
    times = {key: [] for key in ARMS}
    for index, (expected, q, role) in enumerate(cases, 1):
        row = dict(index=index, expected=expected, role=role)
        for key in ARMS:
            begin = perf_counter()
            answer = lookup(q, method_mode=key)
            times[key].append((perf_counter() - begin) * 1000)
            assert not answer["provider_status"]
            ids = [mapping[r["id"]] for r in answer["items"]]
            if key == "task":
                assert all(r["method_evidence"] for r in answer["items"])
            row[key] = dict(top=next(iter(ids), None), choice=answer["choice"], route=answer["route"])
        rows.append(row)
    return rows, {k: round(median(v), 1) for k, v in times.items()}


def metrics(rows):
    def counts(key):
        outcomes = Counter()
        for row in rows:
            e, got = row["expected"], row[key]["top"]
            if e:
                outcomes["hit" if got == e else "wrong" if got else "withheld"] += 1
            else:
                outcomes["false" if got else "abstain"] += 1
        return {name:outcomes[name] for name in ("hit", "wrong", "withheld", "false", "abstain")}
    lost, recovered, new_wrong = [], [], []
    for row in rows:
        e = row["expected"]
        a, b = (row[k]["top"] for k in ARMS)
        if e and b and b != e and b != a:
            new_wrong.append(row["index"])
        if e and (a == e) != (b == e):
            (recovered if b == e else lost).append(row["index"])
    base, task = map(counts, ARMS)
    return dict(baseline=base, task=task, lost=lost, recovered=recovered,
                new_wrong=new_wrong,
                passed=task["hit"] > base["hit"] and not lost and not new_wrong and not task["false"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["seal","development","holdout"])
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.kind == "seal":
        write(args.out, seal())
        raise SystemExit()
    raw, pin, cases = source(args.kind)
    with TemporaryDirectory() as folder:
        url = f"sqlite:///{folder}/team.sqlite"
        os.environ.update(DATABASE_URL=f"sqlite:///{folder}/base.sqlite",
                          LANGSMITH_TRACING="false", RESEARCH_JOB_WORKER_ENABLED="false",
                          PENDING_ITEM_RECOVERY_ENABLED="false")
        import pytest
        from test_r5_commercial_journey import migrated_team
        with pytest.MonkeyPatch.context() as patch:
            generator = migrated_team(url, patch)
            try:
                rows, latency = replay(next(generator), raw, cases)
            finally:
                generator.close()
    summary = metrics(rows)
    print(summary)
    write(args.out, dict(kind=args.kind, bank_sha256=pin, count=len(rows), summary=summary,
                         roles={role:metrics([r for r in rows if r["role"] == role]) for role in ROLES.values()},
                         median_api_ms=latency, rows=rows))
