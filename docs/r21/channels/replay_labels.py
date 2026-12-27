"""No network. Rebuild the saved shape with artificial lot strings, never with the original names."""

import hashlib
import json
from decimal import Decimal
from collections import Counter
from datetime import datetime
from pathlib import Path

from compare import check
from history import examine, uk

base = Path(__file__).resolve().parent


def basis(item):
    data = {"status": item["status"]}
    if item["own_period"]:
        data["tenderPeriod"] = {"endDate": item["end"]}
    if item["own_enquiry"]:
        data["enquiryPeriod"] = {"endDate": item["ask"]}
    if item["price"][0]:
        data["value"] = dict(zip(("currency", "amount", "amountGross"), item["price"], strict=True))
        for field in ("amount", "amountGross"):
            original = data["value"].get(field)
            if isinstance(original, str):
                number = float(original)
                if Decimal(str(number)) != Decimal(original):
                    raise ValueError("Decimal could not be reconstituted exactly")
                data["value"][field] = number
    return data


def exercise(item):
    ocid = item["ocid"]
    releases = []
    mapping = {}
    for observed in item["raw"]:
        lots = []
        for lot in observed["lots"]:
            label = lot["id"].replace("#", "Example-")
            if lot.get("unsupported_id"):
                label = (
                    "Synthetic training group (eastern office), service & support partner "
                    + label
                    + "\u00a0"
                )
            mapping[label] = lot["id"]
            lots.append({"id": label, **basis(lot)})
        releases.append(
            {
                "ocid": ocid,
                "id": observed["id"],
                "date": observed["date"],
                "tag": observed["tag"],
                "tender": {**basis(observed), "lots": lots, "amendments": [{}] * observed["amendments"]},
            }
        )
    assert len(mapping) == len(set(mapping.values()))
    page = json.dumps(
        {"version": "1.1", "uri": uk.fts.ENDPOINT + "/" + ocid, "releases": releases}
    ).encode()
    actual = examine(page, ocid, datetime.fromisoformat(item["at"]))
    assert "error" not in actual, actual.get("error")
    # Map back to the equality classes in the field-only sample, independent of the production alias algorithm.
    inverse = {}
    for n in actual["notices"]:
        orig = next(r for r in item["raw"] if r["id"] == n["notice"])
        assert len(n["lots"]) == max(1, len(orig["lots"]))
        for result, source in zip(n["lots"], orig["lots"] or [{"id": ""}], strict=True):
            key = result["lot"]
            if source.get("unsupported_id"):
                assert key.startswith("~") and "Synthetic" not in key
            else:
                assert key == source["id"].replace("#", "Example-")
            assert inverse.setdefault(key, source["id"]) == source["id"]
    assert len(inverse) == len(set(inverse.values()))
    for lot in actual["current"]:
        if lot["lot"].startswith("~"):
            assert lot["decision"] != "screen"
        lot["lot"] = inverse[lot["lot"]]
    for n in actual["notices"]:
        for lot in n["lots"]:
            lot["lot"] = inverse[lot["lot"]]
    result = Counter()
    issues = check({**item, **actual, "error": None, "raw": item["raw"]}, result)
    assert not issues, (ocid, issues)
    return result


def main():
    data = json.loads((base / "comparison.json").read_bytes())
    rows = [r for r in data["rows"] if r.get("raw")]
    affected = [r for r in rows if r.get("error") == "ValueError"]
    assert len(affected) == 1
    check_one = exercise(affected[0])
    assert (
        check_one["notices"] == 21
        and check_one["unsupported_ids"] == 64
        and check_one["latest_lot_rows"] == 4
    )
    assert check_one["amendments"] == 1 and check_one["matched_cancelled_lot_rows"] == 185
    checks = sum((exercise(row) for row in rows), Counter())
    assert checks["checked"] == 27 and checks["notices"] == 73 and checks["amendments"] == 4
    assert checks["matched_cancelled_lot_rows"] == 212
    print(
        json.dumps(
            {
                "scope": "offline reconstitution with synthetic identifiers, partial fields only, not a second public fetch",
                "source_sha256": hashlib.sha256(Path(uk.__file__).read_bytes()).hexdigest(),
                "sample_sha256": hashlib.sha256((base / "comparison.json").read_bytes()).hexdigest(),
                "case": check_one,
                "all_reconstructed": checks,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
