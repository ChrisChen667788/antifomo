"""Summarize isolated release evidence; never grant production approval."""

from math import isfinite
from typing import Annotated, Literal

from forecast_io import Parser, ensure, load, run
from pydantic import BaseModel, ConfigDict, Field

Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Office = Literal["Microsoft Word", "WPS", "LibreOffice"]
Device = Literal["ios", "android", "mac"]
Action = Literal["safari", "voiceover", "touch", "ime", "large_text"]
Role = Literal["销售", "售前", "交付", "服务"]


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Document(Item):
    source: Digest
    engine: Office
    version: str = Field(min_length=1, max_length=60)
    pages: int = Field(ge=1, le=5000)
    toc: dict[str, int] = Field(min_length=1, max_length=500)
    proof: Digest


class DeviceRecord(Item):
    device: Device
    action: Action
    system_version: str = Field(min_length=1, max_length=60)
    physical: bool
    passed: bool
    proof: Digest


class Observation(Item):
    role: Role
    participants: int = Field(ge=5)
    pass_rate: float = Field(ge=0, le=1, allow_inf_nan=False)
    median_seconds: int = Field(ge=0)


class Trial(Item):
    origin: Literal["simulated", "participants"]
    minimum_group: Literal[5]
    cohorts: list[Observation]


class Receipts(Item):
    candidate: Annotated[str, Field(pattern="^[a-f0-9]{40}$")]
    documents: list[Document] = Field(default_factory=list, max_length=3)
    devices: list[DeviceRecord] = Field(default_factory=list, max_length=24)
    pilot: Trial | None = None


def matrix(data):
    evidence = Receipts.model_validate(data)
    docs = {d.engine: d for d in evidence.documents}
    ensure(len(docs) == len(evidence.documents))
    seen = set()
    proof = set()
    failures = []
    for d in docs.values():
        ensure(d.proof not in proof and d.version.strip())
        proof.add(d.proof)
        ensure(all(label.strip() and 1 <= n <= d.pages for label, n in d.toc.items()))
    if docs:
        base = next(iter(docs.values()))
        ensure(all(d.source == base.source for d in docs.values()))
        for name, d in docs.items():
            delta = sum(
                base.toc.get(k) != d.toc.get(k) for k in base.toc.keys() | d.toc.keys()
            )
            if delta or d.pages != base.pages:
                failures.append(
                    {
                        "engine": name,
                        "different_headings": delta,
                        "page_delta": d.pages - base.pages,
                    }
                )
    physical = set()
    required = {
        ("ios", "touch"),
        ("ios", "ime"),
        ("ios", "large_text"),
        ("android", "touch"),
        ("android", "ime"),
        ("android", "large_text"),
        ("mac", "safari"),
        ("mac", "voiceover"),
    }
    for row in evidence.devices:
        key = (row.device, row.action)
        ensure(
            row.system_version.strip() and key not in seen and row.proof not in proof
        )
        seen.add(key)
        proof.add(row.proof)
        if row.physical and row.passed:
            physical.add(key)
    roles = set()
    if evidence.pilot and evidence.pilot.origin == "participants":
        roles = {r.role for r in evidence.pilot.cohorts}
        ensure(len(roles) == len(evidence.pilot.cohorts))
    return {
        "candidate": evidence.candidate,
        "missing_office": sorted(
            {"Microsoft Word", "WPS", "LibreOffice"} - docs.keys()
        ),
        "render_disagreement": failures,
        "missing_device_checks": [list(x) for x in sorted(required - physical)],
        "missing_roles": sorted({"销售", "售前", "交付", "服务"} - roles),
        "proof_authenticity_verified": False,
        "production_approved": False,
    }


def upgrade(data):
    return _upgrade(data, ("sqlite", "postgresql"))


def _upgrade(data, engines):
    expected = {(e, r) for e in engines for r in ("20261118_0048", "20261213_0052")}
    ensure(data.get("result") == "passed" and data.get("synthetic") is True)
    for row in data["cases"]:
        key = (row["engine"], row["start"])
        ensure(key in expected)
        expected.remove(key)
        ensure(row["head"] == "20261227_0055" and row["result"] == "passed")
        ensure(
            all(
                row[k] is True
                for k in (
                    "reapply_head_unchanged",
                    "restored_identical",
                    "queue_index_verified",
                )
            )
        )
        before, after = row["before"], row["after"]
        ensure(
            before == after
            and before["outsider_status"] == 403
            and before["total_rows"] > 0
        )
        ensure(len(set(before["source_digests"])) == 2)
    ensure(not expected)
    return {
        "verified_legacy_paths": 2 * len(engines),
        "target": "20261227_0055",
        "v4_to_v6_validated": False,
        "production_approved": False,
    }


def rollback(data):
    return _rollback(data, upgrade(data))


def sqlite_rollback(data):
    ensure(
        data["tested_engines"] == ["sqlite"] and data["production_approved"] is False
    )
    return _rollback(data, _upgrade(data, ("sqlite",)))


def _rollback(data, result):
    for row in data["cases"]:
        proof = row.get("rollback")
        ensure(isinstance(proof, dict))
        ensure(
            all(
                proof.get(key) is True
                for key in (
                    "pre_upgrade_backup",
                    "old_application_verified",
                    "head_only_write_absent",
                )
            )
        )
        ensure(
            proof.get("restored_revision") == row["start"]
            and proof.get("reupgraded_revision") == row["head"]
        )
        ensure(proof.get("restored") == proof.get("reupgraded") == row["before"])
        app = proof.get("old_application")
        ensure(
            isinstance(app, dict)
            and app.get("versions") == [row["start"]]
            and app.get("outsider_status") == 403
            and app.get("source_digests") == row["before"]["source_digests"]
        )
    return dict(
        result,
        cold_restore_paths=result["verified_legacy_paths"],
        post_backup_writes_retained=False,
    )


def volume(data):
    ensure(
        data["status"] == "passed"
        and data["restricted_lots"] is True
        and data["engine"] == "SQLite"
    )
    ensure(data["pages"] == data["respond"]["count"] == data["review"]["count"] == 600)
    ensure(
        data["verified_commits"] == data["request"]["count"] == 1200
        and data["failed_writes"] == 0
    )
    ensure(
        data["replay"] == "no extra revision"
        and data["integrity"] == "quick_check ok, foreign_key_check clean"
    )
    ensure(
        all(
            data[k] == 409
            for k in ("forged_checksum", "stale_checksum", "changed_input_same_key")
        )
    )
    costs = [data["request"][k] for k in ("p50_ms", "p95_ms", "p99_ms", "p100_ms")]
    ensure(
        all(type(n) in (int, float) and isfinite(n) and n >= 0 for n in costs)
        and costs == sorted(costs)
    )
    reopened = "reopened_revision" in data or "reopened_approved" in data
    if reopened:
        ensure(
            data["reopened_revision"]
            == data["final_revision"]
            == data["setup_revisions"] + 1205
        )
        ensure(data["reopened_approved"] == 600)
    return {
        "reopened_verified": reopened,
        "restricted_lot_writes": 1200,
        "p95_ms": costs[1],
        "concurrent_writers_tested": False,
        "production_approved": False,
    }


def reopened_volume(data):
    result = volume(data)
    ensure(result["reopened_verified"])
    for key in (
        "reopened_revision",
        "reopened_approved",
        "final_revision",
        "setup_revisions",
        "verified_commits",
        "pages",
        "failed_writes",
    ):
        ensure(type(data[key]) is int and data[key] >= 0)
    ensure(all(type(data[k]["count"]) is int for k in ("review", "respond", "request")))
    return result


def value(data):
    stages = []
    for k in ("first", "first_and_rescue"):
        row = data["all"][k]
        vals = [
            row[f]
            for f in (
                "tp",
                "fp",
                "fn",
                "tn",
                "total",
                "excluded",
                "selected",
                "selected_excluded",
            )
        ]
        ensure(all(type(x) is int and x >= 0 for x in vals))
        tp, fp, fn, tn, total, excluded, selected, outside = vals
        ensure(
            total == tp + fp + fn + tn + excluded
            and selected == tp + fp + outside
            and outside <= excluded
        )
        params = data["assumptions"]
        time = params["seconds_per_selected"]
        hourly = params["labor_fen_per_hour"]
        collection = params["collection_fen_per_observed"]
        ensure(
            all(type(x) is int and 0 <= x <= 10**9 for x in (time, hourly, collection))
        )
        cost = round((time * selected * hourly / 3600 + total * collection) / 100, 2)
        ensure(data["estimated"] is True and float(row["estimated_cny"]) == cost)
        stages.append(
            {
                "base": [total, tp + fn, excluded],
                "selected": selected,
                "valid": tp,
                "false_positive": fp,
                "missed": fn,
                "estimated_cost_cny": cost,
            }
        )
    a, b = stages
    ensure(a["base"] == b["base"])
    return {
        "estimated": True,
        "first": a,
        "including_rescue": b,
        "added_valid": b["valid"] - a["valid"],
        "added_review_minutes": (b["selected"] - a["selected"]) * time / 60,
        "organizational_roi": None,
        "production_approved": False,
    }


CHECKS = {
    "matrix": matrix,
    "upgrade": upgrade,
    "rollback": rollback,
    "volume": volume,
    "reopened-volume": reopened_volume,
    "value": value,
}


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=sorted(CHECKS))
    cli.add_argument("path")
    args = cli.parse_args()
    return CHECKS[args.mode](load(args.path))


if __name__ == "__main__":
    run(main)
