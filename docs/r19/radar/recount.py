"""Offline count verification on the public, redacted receipts. No requests or original texts."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
data = json.loads((HERE / "fresh.json").read_bytes())
history = json.loads((HERE / "../../r18/radar/public.json").read_bytes())["rows"]
secondary = set(data["history_secondary"])
for row in history:
    row["priority"] = row["first_and_rescue"] and row["sha256"] not in secondary
for row in data["rows"]:
    assert row["priority"] == (row["first_and_rescue"] and not row["secondary_reason"])
all_rows = history + data["rows"]
assert len(all_rows) == len({r["sha256"] for r in all_rows})
assert not {r["url"] for r in history} & {r["url"] for r in data["rows"]}
assert secondary <= {r["sha256"] for r in history}
for group, rows in (("history", history), ("fresh", data["rows"])):
    for key, receipt in data[group].items():
        counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "outside": 0}
        for item in rows:
            verdict = item["verdict"]
            if verdict == "valid":
                counts["tp" if item[key] else "fn"] += 1
            elif verdict == "invalid":
                counts["fp" if item[key] else "tn"] += 1
            else:
                counts["outside"] += 1
        assert counts == receipt, (group, key, counts, receipt)
        print(group, key, counts)
for r in json.loads((HERE / "attachment-audit.json").read_bytes()):
    assert any(t["url"] == r["url"] and t["verdict"] == "uncertain" for t in history)
    assert r["state"] == "same_revision" and r["links"] == 0 and not r["files"]
