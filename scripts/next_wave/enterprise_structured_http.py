"""Check V20 HTTP parity on one frozen synthetic cohort without peer suggestions."""

import argparse
import json
import os
from collections import Counter
from contextlib import closing
from tempfile import TemporaryDirectory

from enterprise_finder import search
from enterprise_structured_trial import BATCHES, HERE, load
from forecast_io import ensure

FIELDS = ("routes", "comparison", "guidance", "events")


def replay(name, *, inputs=None):
    ensure(
        os.getenv("AF_ENTERPRISE_TEST") == "1"
        and os.getenv("DATABASE_URL") == "sqlite://"
        and os.getenv("WECHAT_AGENT_AUTO_START") == "false"
        and os.getenv("WECHAT_URL_SEARCH_ENABLED") == "false"
        and not os.getenv("AF_FINDER_BGE_DIR")
        and os.getenv("AF_ORDER_ENABLED") != "1"
    )
    from app.main import app
    from enterprise_app import VERSIONS, structured_app
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from test_enterprise_team import pack, session
    from test_r5_commercial_journey import migrated_team

    cases = list(load(name)) if inputs is None else list(inputs)
    counts = Counter(row[0] for row in cases)
    ensure(counts == BATCHES if inputs is None else bool(cases))
    matched = Counter()
    errors = []
    with (
        TemporaryDirectory() as tmp,
        MonkeyPatch.context() as patch,
        closing(migrated_team("sqlite:///" + tmp + "/synthetic.db", patch)) as seed,
    ):
        team = next(seed)
        url, auth = session(team)
        url += "finder"
        patch.setenv("AF_ENTERPRISE_REGION", "LAB")
        patch.setenv("AF_ENTERPRISE_SPACES", team[1]["space"])
        candidate = structured_app()
        ensure(candidate.version == VERSIONS[20])
        candidate.dependency_overrides.update(app.dependency_overrides)
        with TestClient(candidate) as client:

            def snapshot():
                r = client.get(url, headers=auth["editor"])
                ensure(
                    r.status_code == 200 and "no-store" in r.headers["cache-control"]
                )
                return r.json()

            initial = snapshot()
            ensure(not initial["state"]["enabled"])
            denied = {}
            for group, pos, q, role, _ in cases:
                body = pack(
                    initial,
                    "query",
                    question=q,
                    role=role,
                    selected=[],
                    outcome="全部结果",
                )
                if not denied:
                    for who, statuses in (
                        ("anonymous", (401,)),
                        ("external", (403, 404)),
                    ):
                        r = client.post(url, headers=auth.get(who, {}), json=body)
                        denied[who] = r.status_code
                        if (
                            r.status_code not in statuses
                            or "no-store" not in r.headers.get("cache-control", "")
                            or q in r.text
                        ):
                            errors.append({"auth": who, "status": r.status_code})

                expected = search({"_generation": 20}, q, role)
                response = client.post(url, headers=auth["editor"], json=body)
                failures = []
                if response.status_code != 200:
                    failures.append("http_status")
                if "no-store" not in response.headers.get("cache-control", ""):
                    failures.append("cache_control")
                if response.headers.get("x-af-contract") != VERSIONS[20]:
                    failures.append("contract")
                data = response.json() if response.status_code == 200 else {}
                if q in response.text or q in str(data):
                    failures.append("raw_question")
                if data.get("ctx", {}).get("rev") != initial["ctx"]["rev"]:
                    failures.append("revision")
                result = data.get("result", {})
                if result.get("role") != role or result.get("cards") != []:
                    failures.append("role_or_cards")
                for field in FIELDS + (
                    (
                        "operations",
                        "transitions",
                        "role_assisted",
                        "proof",
                        "handoff",
                        "more_tasks",
                    )
                    if inputs is not None
                    else ()
                ):
                    if (
                        field not in FIELDS
                        and field not in expected
                        and field not in result
                    ):
                        continue
                    if (
                        field in expected
                        and field in result
                        and result[field] == expected[field]
                    ):
                        matched[field] += 1
                    else:
                        failures.append(field)
                if failures:
                    errors.append(
                        {
                            "group": group,
                            "index": pos,
                            "status": response.status_code,
                            "fields": failures,
                        }
                    )
            final = snapshot()
            if (
                final["state"] != initial["state"]
                or final["ctx"]["rev"] != initial["ctx"]["rev"]
            ):
                errors.append({"fields": ["finder_state"]})
    return {
        "set": name,
        "contract": candidate.version,
        "mode": "local",
        "synthetic": True,
        "production_approved": False,
        "requests": len(cases),
        "groups": counts,
        "matched": {field: matched[field] for field in FIELDS},
        "auth": denied,
        "mismatches": errors,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "batch",
        choices=sorted(
            p.name for p in (HERE / "structured_sets").iterdir() if p.is_dir()
        ),
    )
    report = replay(parser.parse_args().batch)
    print(json.dumps(report, indent=2))
    raise SystemExit(int(bool(report["mismatches"])))
