"""Offline consistency checks for the current release and historical field trials. Does not run production tests."""

import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/acceptance/evidence"
MEDIA = ROOT / "docs/media/field-notes"
VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
CURRENT = ROOT / "docs/releases" / VERSION


def require(ok, name):
    if not ok:
        raise ValueError(f"Candidate evidence mismatch: {name}")


def read(name):
    return json.loads((EVIDENCE / f"{name}.json").read_text(encoding="utf-8"))


def source(side):
    """Match regression input bytes, independent of absolute paths and Git metadata."""
    if side == "fe":
        bases = ["src", "public/commercial-art"]
        extra = [
            "package.json",
            "package-lock.json",
            "next.config.ts",
            "eslint.config.mjs",
            "tsconfig.json",
        ]
    else:
        bases = ["backend/app", "backend/tests", "backend/alembic"]
        extra = ["backend/requirements.txt", "backend/alembic.ini"]
    files = {ROOT / p for p in extra + ["scripts/check_commercial_release.py"]}
    for base in bases:
        files.update(
            p
            for p in (ROOT / base).rglob("*")
            if p.is_file()
            and not set(p.relative_to(ROOT).parts)
            & {"__pycache__", ".pytest_cache", ".ruff_cache"}
            and p.suffix not in {".pyc", ".log", ".sqlite", ".db"}
            and p.name != ".DS_Store"
        )
    records = {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in files
    }
    return len(records), sha256(
        json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def check_upgrades():
    receipt = json.loads((CURRENT / "upgrade.json").read_text(encoding="utf-8"))
    require(receipt["synthetic"] and receipt["result"] == "passed", "upgrade trial")
    starts = {"20261118_0048", "20261213_0052"}
    cases = receipt["cases"]
    pairs = {(r["start"], r["engine"]) for r in cases}
    expected = {(s, db) for s in starts for db in ("sqlite", "postgresql")}
    require(pairs == expected and len(cases) == len(expected), "upgrade matrix")
    for case in cases:
        require(
            case["result"] == "passed"
            and case["before"] == case["after"]
            and case["before"]["total_rows"] > 0
            and case["before"]["outsider_status"] == 403
            and case["head"] == "20261227_0055"
            and case["reapply_head_unchanged"]
            and case["restored_identical"]
            and case["queue_index_verified"],
            "upgrade " + case["start"] + " " + case["engine"],
        )


def check_regression():
    for side in ("fe", "be"):
        # The original V3–V5 test receipts belong to bebf603 and stay immutable.
        result = json.loads(
            (CURRENT / f"final-{side}.json").read_text(encoding="utf-8")
        )
        require(result["stable"] and result["code"] == 0, side)
        require((result["files"], result["source"]) == source(side), side + " source")
        require(
            int(result["tests"]) > 0 and int(result["skipped"]) == 0, side + " suite"
        )
        if side == "fe":
            require(
                result["passed"] == result["tests"] and not any(result["codes"]),
                "front end",
            )
        else:
            require(
                not result["failures_detail"]
                and not int(result["failures"])
                and not int(result["errors"]),
                "back end",
            )


def check_media():
    items = json.loads((MEDIA / "screens.json").read_text(encoding="utf-8"))
    require(
        len(items) == len({item["sha256"] for item in items}) == 20, "screenshot set"
    )
    require(
        {p.name for p in MEDIA.glob("*.png")} == {i["file"] for i in items},
        "screenshot names",
    )
    for item in items:
        path = MEDIA / item["file"]
        require(sha256(path.read_bytes()).hexdigest() == item["sha256"], path.name)
    scenes = read("browser")
    require(all(row["passed"] for row in scenes), "browser status")
    coverage = [
        {r["name"] for r in scenes if r["engine"] == engine}
        for engine in ("chromium", "webkit")
    ]
    require(
        coverage[0] == coverage[1] and len(coverage[0]) == 7 and len(scenes) == 14,
        "browser coverage",
    )


def check_transactions():
    for name in ("volume", "volume-restricted", "volume-pg", "volume-pg-restricted"):
        r = read(name)
        require(r["status"] == "passed" and r["failed_writes"] == 0, name)
        require(
            r["verified_commits"] == r["request"]["count"] == 1200
            and r["pages"] == 600,
            name,
        )
        require(
            r.get("restricted_lots", False) == name.endswith("-restricted"),
            name + " grant",
        )
        require(
            r["checkpoints"] == [599, 600, 599, 600] and r["stale_checksum"] == 409,
            name + " reassign",
        )
        if "-pg" in name:
            require(
                r["distinct_transaction_ids"] == 1200 and r["restored_approved"] == 600,
                name + " restore",
            )
            require(
                r["revision_summary"][:3] == [r["final_revision"]] * 3,
                name + " revisions",
            )
    h = read("history-pg")
    require(
        h["digest_before"] == h["digest_after"] == h["digest_restored"]
        and h["cold_restore"],
        "migration",
    )
    require(
        h["verified_after_restart"][-1] == sum(h["families"].values()) == h["expected"],
        "resume",
    )
    require(
        all(
            h[k] == 0
            for k in ("duplicates", "foreign_links", "missing", "content_changes")
        ),
        "migration integrity",
    )
    office = read("office")
    require(
        sum(v["pages"] for v in office["volumes"].values()) == office["max_pages"] == 5
        and office["rejected_limit"] == 4
        and office["revoke"] == 409,
        "office pagination",
    )


def check_comparisons():
    ocr = read("v4-ocr")["pages"]
    require(
        sum(p["characters"] for p in ocr) == 102 and all(p["edits"] == 0 for p in ocr),
        "OCR",
    )
    mem = read("v4-memos")
    require(
        [
            mem[k]["hit5"]
            for k in ("lexical", "hybrid", "memos_bm25", "hybrid_plus_memos")
        ]
        == [6, 12, 6, 12],
        "memory",
    )
    crm = read("v5-django")
    require(crm["sha256_before"] == crm["sha256_after"], "CRM write isolation")
    require(len(crm["departments"]) == 2, "CRM departments")
    for item in crm["departments"].values():
        require(
            item["original"]["matched"] == 2
            and item["outside_department"]["matched"] == 0,
            "CRM scope",
        )
        require(
            sorted(
                f
                for issue in item["changed_expectations"]["issues"]
                for f in issue["fields"]
            )
            == ["amount", "currency", "stage"],
            "CRM mismatch",
        )
    finance = read("v5-postgres")
    require(
        finance["cold_restore"]
        and finance["sql"]["verified"] == 2
        and finance["sql"]["credited_minor"] == 150000,
        "receipts",
    )
    require(
        len(finance["rounds"]) == 8
        and all(row["requests"] == 8 for row in finance["rounds"]),
        "concurrency",
    )
    roi = read("v5-roi")
    require(
        roi["population"] == "synthetic"
        and roi["cash_roi"] is None
        and not roi["automatic_rollout"],
        "ROI scope",
    )


if __name__ == "__main__":
    check_media()
    check_comparisons()
    check_transactions()
    check_upgrades()
    check_regression()
    print(
        "Source inputs and local acceptance records agree. Production acceptance is outstanding."
    )
