"""Compare local legacy regression output to the immutable R17 receipts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/r17/search"


def read(path):
    return json.loads(path.read_bytes())


def compare(folder):
    local = read(folder / "regression.json")
    before = read(ARCHIVE / "regression.json")
    scales = {}
    for size, current in local["sizes"].items():
        old = before["sizes"][size]
        assert all(old[key] == current[key] for key in "ABCEF")
        assert all(old["D"][k] == v for k, v in current["D"].items() if k != "rows")
        changes = []
        for a, b in zip(old["D"]["rows"], current["D"]["rows"], strict=True):
            if a != b:
                assert a["blocked_before_ranking"] and b["blocked_before_ranking"]
                assert a["id"] == b["id"] and not a["first"] and not b["first"]
                changes.append(dict(id=a["id"], before=a["choice"], after=b["choice"]))
        scales[size] = dict(
            exact_sets=[key for key in current if old[key] == current[key]],
            delta_no_recommendation_D=changes,
            top1={key:current[key]["metrics"]["top1"][:2] for key in "ABC"},
            unsafe_returned={key:current[key]["risk_returned"] for key in "DEF"},
            ordinary_returned={key:current[key]["ordinary_returned"] for key in "DEF"})
    assert set(scales) == {"16", "100", "1000", "10000"}
    api = {}
    for key in ("g-to-j", "k", "l", "m"):
        name = key + ".json"
        data = read(folder / name)
        assert data == read(ARCHIVE / name)
        api[key] = dict(**data["stats"]["all"], unchanged=True, questions_sha256=data["questions"])
    return dict(legacy=True, baseline_only=True, scales=scales, api=api,
                local_receipt_sha256=sha256((folder/"regression.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report = compare(args.folder)
    with args.out.open("x") as fp:
        fp.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
