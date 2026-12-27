"""Production service queue response from a migrated, synthetic HTTP project."""

import json
import sys
from pathlib import Path

from service_review import main

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "tests"))
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def test_native_service_closure_to_approved_customer_export(
    service_basis,  # noqa: F811
    tmp_path,
    capsys,
):
    call, ids, path, inp, _ = service_basis
    row = call("editor", "POST", path, inp)
    events = path + "/" + row["id"] + "/events"
    reviews = path + "/" + row["id"] + "/reviews"
    for action in ("wait", "resume", "resolve", "verify"):
        row = post(
            call, "editor", events, row, {"action": action, "note": "SENSITIVE-NOTE"}
        )
    row = post(
        call,
        "editor",
        reviews,
        row,
        {
            "action": "submit",
            "scope": "team",
            "cause": "SENSITIVE-CAUSE",
            "measure": "Rebuilt",
            "verification": "Test passed",
            "remaining": "Track cases",
            "conditions": "Local only",
            "reviewer_id": ids["admin"],
        },
    )
    rid = row["data"]["reviews"][-1]["id"]
    row = post(
        call,
        "admin",
        reviews,
        row,
        {"action": "approve", "reason": "SENSITIVE-DECISION", "review_id": rid},
    )
    queue = call(
        "admin", "GET", "/api/commercial/spaces/" + ids["space"] + "/service-cases"
    )
    current = queue["items"][0]
    plan = {
        "schema": "service-review-1",
        "space_id": ids["space"],
        "opportunity_id": row["opportunity_id"],
        "observed_at": current["clocks"]["as_of"],
        "roster": [],
        "cases": [
            {
                "id": row["id"],
                "revision": row["revision"],
                "complaint": False,
                "release": {"review_id": rid, "publish_verified_status": True},
            }
        ],
    }
    q = tmp_path / "queue.json"
    p = tmp_path / "plan.json"
    out = tmp_path / "customer.html"
    q.write_text(json.dumps(queue))
    p.write_text(json.dumps(plan))
    opts = ["--queue", str(q), "--plan", str(p)]
    capsys.readouterr()
    assert main(["check", *opts]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["export_confirmation"]
    assert (
        main(
            [
                "export",
                *opts,
                "--confirm",
                result["export_confirmation"],
                "--output",
                str(out),
            ]
        )
        == 0
    )
    page = out.read_text()
    assert (
        "已验证关闭" in page and "SENSITIVE" not in page and ids["editor"] not in page
    )
