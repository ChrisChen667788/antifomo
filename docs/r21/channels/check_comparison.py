"""Offline mutation checks on copies of the recorded fields. Does not change evidence."""

import json
from copy import deepcopy
from pathlib import Path

from compare import compare


def verify():
    data = json.loads(Path(__file__).with_name("comparison.json").read_bytes())
    cases = [
        ("lot_ids", "06ef14", lambda r: r["notices"][-1]["lots"][0].update(lot="FAKE")),
        (
            "deadline",
            "06ef14",
            lambda r: r["notices"][-1]["lots"][0].update(
                deadline="2099-12-31T23:00:00Z"
            ),
        ),
        (
            "lot_value",
            "06ef14",
            lambda r: r["notices"][-1]["lots"][0].update(
                budget={"amount": "100", "currency": "GBP", "amount_gross": None}
            ),
        ),
        (
            "unsafe_screen",
            "06ef14",
            lambda r: r["current"][0].update(decision="screen"),
        ),
        ("missed_total_delta", "06ef14", lambda r: r.update(budget_changed=False)),
        (
            "missed_amendment",
            "07b973",
            lambda r: r["notices"][-1].update(stage="invitation"),
        ),
        (
            "missed_lot_cancellation",
            "03bedb",
            lambda r: next(
                x for n in r["notices"] for x in n["lots"] if x["stage"] == "withdrawn"
            ).update(stage="invitation"),
        ),
    ]
    for name, ocid, edit in cases:
        altered = deepcopy(data)
        row = next(r for r in altered["rows"] if r["ocid"].endswith("-" + ocid))
        edit(row)
        if name not in compare(altered)["differences"].get(row["ocid"], []):
            raise ValueError(name)
    print(len(cases), "corruptions correctly flagged")


if __name__ == "__main__":
    verify()
