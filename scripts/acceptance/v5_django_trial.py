"""Read-only synthetic integration test against the two-department Django CRM fixture."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.commercial_v5_assurance import CRM, compare_crm


def trial(path):
    with path.open("rb") as source:
        before = hashlib.file_digest(source, "sha256").hexdigest()
    results = {}
    for department, key in enumerate("AB", 1):
        org = UUID(int=department)
        instance = UUID(int=10 + department)
        rows = [
            {
                "project": UUID(int=100 * department + i),
                "external": f"trial{key}{i}",
                "expected": {
                    "amount": f"{4820 + i}.23",
                    "currency": "SGD",
                    "stage": "proposal",
                },
                "until": "2099-01-01T00:00:00Z",
            }
            for i in (1, 2)
        ]

        def compare(items, dept, identifier=org, crm=instance):
            plan = CRM(
                organization=identifier,
                instance=crm,
                department_id=dept,
                stages={"review": "proposal"},
                deals=items,
            )
            return compare_crm(path, plan, identifier, crm)

        ok = compare(rows, department)
        outside = compare(rows, 3 - department)
        rows[0]["expected"]["amount"] = "4821.24"
        rows[1]["expected"].update(currency="USD", stage="lead")
        drift = compare(rows, department)
        if (
            ok["matched"] != 2
            or outside["matched"]
            or drift["issues"]
            != [
                {"row": 1, "fields": ["amount"]},
                {"row": 2, "fields": ["stage", "currency"]},
            ]
        ):
            raise RuntimeError("Django CRM trial failed")
        results[key] = {
            "original": ok,
            "outside_department": outside,
            "changed_expectations": drift,
        }
    with path.open("rb") as source:
        after = hashlib.file_digest(source, "sha256").hexdigest()
    if before != after:
        raise RuntimeError("Snapshot changed")
    return {
        "fixture": "synthetic",
        "sha256_before": before,
        "sha256_after": after,
        "departments": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    print(json.dumps(trial(parser.parse_args().snapshot), indent=2))
