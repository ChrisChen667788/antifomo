"""Replay the frozen synthetic sets through authenticated V18/V19 without a real tenant."""

import argparse
import json
import os
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from enterprise_finder_trial import HERE, data
from forecast_io import ensure


def replay(report, model):
    from app.main import app
    from enterprise_app import create_app
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from test_enterprise_assurance_team import Desk
    from test_enterprise_team import pack, session
    from test_r5_commercial_journey import migrated_team

    mode = "hybrid" if model is not None else "local"
    ensure(report["synthetic"] is True and report["production_approved"] is False)
    generation = report.get("generation", 18)
    ensure(generation in (18, 19))
    from enterprise_reliability_trial import FILES

    for name in (
        FILES
        if generation == 19
        else (
            "enterprise_finder_language.py",
            "enterprise_finder_bge.py",
            "enterprise_balance.py",
            "enterprise_quantities.py",
            "enterprise_itemized.py",
            "enterprise_reasoning.py",
            "enterprise_variance.py",
            "enterprise_finder_seeds.json",
        )
    ):
        ensure(sha256((HERE / name).read_bytes()).hexdigest() == report["engine"][name])
    counts = {}
    with (
        TemporaryDirectory() as tmp,
        MonkeyPatch.context() as patch,
        closing(migrated_team("sqlite:///" + tmp + "/synthetic.db", patch)) as seed,
    ):
        team = next(seed)
        url, auth = session(team)
        candidate = create_app(
            "LAB", generation=generation, spaces=[team[1]["space"]], finder_model=model
        )
        candidate.dependency_overrides.update(app.dependency_overrides)
        with TestClient(candidate) as client:
            api = Desk(client, url, auth)
            initial = api.get("finder", "editor")
            ensure(initial["state"]["enabled"] is (model is not None))
            for group, roles in [
                ("sales", ("销售", "售前")),
                ("service", ("交付", "服务")),
                ("challenge", ("服务", "售前")),
            ]:
                source = HERE / (
                    f"enterprise_reliability_audit_{group}.json"
                    if generation == 19
                    else f"enterprise_final_{group}.json"
                )
                ds = report["sets"][source.name]
                cases = data(source)
                ensure(
                    len(cases) == ds["count"] == 60
                    and ds["sha256"] == sha256(source.read_bytes()).hexdigest()
                )
                expected = ds[mode]
                wrong = []
                latencies = []
                for i, (q, y) in enumerate(cases.items(), 1):
                    role = roles[i % 2]
                    body = pack(
                        initial,
                        "query",
                        question=q,
                        role=role,
                        selected=[],
                        outcome="全部结果",
                    )
                    started = perf_counter()
                    response = client.post(
                        url + "finder", headers=auth["editor"], json=body
                    )
                    latencies.append((perf_counter() - started) * 1000)
                    ensure(
                        response.status_code == 200
                        and "no-store" in response.headers["cache-control"]
                    )
                    info = response.json()
                    result = info["result"]
                    ensure(
                        info["ctx"]["rev"] == initial["ctx"]["rev"]
                        and q not in response.text
                    )
                    ensure(
                        result["model"] != "unavailable"
                        and result["role"] == role
                        and not result["cards"]
                    )
                    pred = sorted(result["routes"])
                    if pred != sorted(y.split()):
                        wrong.append(
                            {"n": i, "expected": sorted(y.split()), "predicted": pred}
                        )
                ensure(
                    wrong == expected["errors"]
                    and len(cases) - len(wrong) == expected["exact"]
                )
                counts[group] = {
                    "requests": len(cases),
                    "exact": len(cases) - len(wrong),
                    "p95_ms": round(sorted(latencies)[int(0.95 * (len(cases) - 1))], 2),
                }
            ensure(initial["state"] == api.get("finder", "editor")["state"])
    return {
        "mode": mode,
        "groups": counts,
        "read_only": True,
        "same_predictions": True,
        "synthetic": True,
        "production_approved": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--bge-dir", type=Path)
    args = p.parse_args()
    ensure(
        os.getenv("AF_ENTERPRISE_TEST") == "1"
        and os.getenv("WECHAT_AGENT_AUTO_START") == "false"
        and os.getenv("DATABASE_URL") == "sqlite://"
    )
    model = None
    if args.bge_dir:
        from enterprise_finder_bge import from_directory

        model = from_directory(args.bge_dir)
        ensure(callable(model))
    print(json.dumps(replay(json.loads(args.report.read_text()), model), indent=2))


if __name__ == "__main__":
    main()
