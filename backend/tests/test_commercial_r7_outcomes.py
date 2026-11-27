"""Role observations are scoped and only comparable pairs contribute to saved time."""

import csv
import io
from datetime import datetime
from zoneinfo import ZoneInfo

from test_commercial_pilot import trial, prepare, pilot_payload, checked  # noqa: F401


def test_v236_owner_report_rechecks_access_environment_and_denominators(trial):
    req, ids, sid, _, _ = trial
    _, opps = prepare(trial)
    path = f"/api/commercial/spaces/{sid}"
    p = checked(
        req("sales", "POST", path + "/pilot", pilot_payload(ids, opps, "internal"))
    )
    edit = path + "/pilot/" + p["id"]
    rev = p["revision"]
    for idx, role in enumerate(["sales", "sa", "delivery"]):
        rev = checked(
            req(
                role,
                "POST",
                edit + "/confirm",
                {
                    "idempotency_key": "confirm",
                    "expected_revision": rev,
                    "note": "角色记录",
                    "attestation": "rehearsal" if role == "delivery" else "participant",
                },
            )
        )["revision"]
        rev = checked(
            req(
                role,
                "POST",
                edit + "/observation",
                {
                    "idempotency_key": "observation",
                    "expected_revision": rev,
                    "opportunity_id": opps[idx],
                    "outcome": "failed" if role == "sa" else "completed",
                    "result": 1,
                    "baseline_minutes": 5,
                    "assisted_minutes": 9,
                    "maintenance_minutes": 1,
                    "actual_cost_fen": 0 if role == "sales" else None,
                    "note": "隔离角色观测",
                },
            )
        )["revision"]
    url = path + "/outcomes"
    assert req("sa", "GET", url + "?environment=internal").status_code == 403
    assert req("another", "GET", url + "?environment=internal").status_code == 403
    page = checked(
        req("sales", "GET", url + "?environment=internal&difficulty=complex&limit=1")
    )
    assert len(page["items"]) == 1
    assert page["summary"] == dict(
        observations=3,
        completed=2,
        failed=1,
        abandoned=0,
        unattested=1,
        pairs=1,
        slower=1,
        median_saved_minutes=-4,
        known_cost_fen=0,
        cost_samples=1,
    )
    assert page["by_role"]["service"]["known_cost_fen"] is None
    day = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    export = req(
        "sales", "GET", url + f"/export?environment=internal&since={day}&until={day}"
    )
    assert export.status_code == 200
    rows = list(csv.DictReader(io.StringIO(export.content.decode("utf-8-sig"))))
    assert len(rows) == 3 and all(
        r["environment"] == "internal" and r["pilot_id"] == p["id"] for r in rows
    )
    focused = checked(req("sales", "GET", url + "?environment=internal&role=sales&cohort=slower"))
    assert focused["detail_total"] == 1 and focused["items"][0]["saved_minutes"] == -4
    assert focused["summary"]["observations"] == 3
    unpaired = checked(req("sales", "GET", url + "?environment=internal&cohort=unpaired&limit=1"))
    assert unpaired["detail_total"] == 2 and len(unpaired["items"]) == 1
    failed = checked(req("sales", "GET", url + "?environment=internal&cohort=failed&role=sa"))
    assert [row["outcome"] for row in failed["items"]] == ["failed"]
    scoped_csv = req("sales", "GET", url + f"/export?environment=internal&since={day}&role=sales&cohort=slower&include_scope=true")
    included = list(csv.DictReader(io.StringIO(scoped_csv.content.decode("utf-8-sig"))))
    assert len(included) == 1 and float(included[0]["saved_minutes"]) == -4
    assert included[0]["filter_cohort"] == "slower" and included[0]["filter_since"] == day
    assert req("sales", "GET", url + "?environment=internal&cohort=typo").status_code == 422
    for params in [
        "environment=rehearsal",
        "environment=internal&difficulty=routine",
        "environment=internal&until=2000-01-01",
    ]:
        assert (
            checked(req("sales", "GET", url + "?" + params))["summary"]["observations"]
            == 0
        )
    assert (
        req(
            "sales",
            "GET",
            url + "?environment=internal&since=2025-01-01&until=2000-01-01",
        ).status_code
        == 422
    )

    sources = checked(req("sales", "GET", "/api/intelligence/sources?space_id=" + sid))
    source = sources[0] if isinstance(sources, list) else sources["items"][0]
    checked(
        req(
            "sales",
            "PATCH",
            "/api/intelligence/sources/" + source["id"],
            {
                **source["config"],
                "expected_revision": source["revision"],
                "access_revoked": True,
            },
        )
    )
    assert (
        checked(req("sales", "GET", url + "?environment=internal"))["summary"][
            "observations"
        ]
        == 0
    )
    revoked = req("sales", "GET", url + "/export?environment=internal")
    assert revoked.status_code == 200 and p["id"] not in revoked.text
