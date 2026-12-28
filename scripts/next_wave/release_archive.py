"""Freeze approved delivery terms and verify a deterministic three-volume restore, offline."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from pydantic import BaseModel, ConfigDict, Field, StrictStr

FORMATS = {"bid_summary", "bid_technical", "bid_sources"}
LIMIT = 64 * 1024 * 1024


def require(ok):
    if not ok:
        raise ValueError("unverified snapshot")


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def seal(value):
    return sha256(encode(value)).hexdigest()


class Terms(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    lot: StrictStr = Field(min_length=1, max_length=300)
    receipt: StrictStr = Field(min_length=1, max_length=120)
    scope: list[StrictStr] = Field(min_length=1, max_length=100)
    exclusions: list[StrictStr] = Field(max_length=100)
    acceptance: list[StrictStr] = Field(min_length=1, max_length=100)


def freeze(view, terms, manifest_digest, now):
    item = view["release"]
    receipt = view["receipt"]
    plan = Terms.model_validate(terms)
    require(
        now.tzinfo
        and item["live"] is True
        and not item.get("revoked")
        and item.get("approved")
        and item.get("by")
        and item["by"] != item["approved"]
        and datetime.fromisoformat(item["expires"]) > now
    )
    require(
        receipt["id"] == item["receipt"] == plan.receipt and view["lot"] == plan.lot
    )
    require(
        not view["stops"]
        and not any(c["status"] == "different" for c in view["commitments"])
    )
    text = {k: v["wording"] for v in view["sections"] if (k := v["id"])}
    require(len(text) == len(view["sections"]))
    used = set()
    for group in [plan.scope, plan.exclusions, plan.acceptance]:
        for key in group:
            require(key not in used and key in text and text[key].strip())
            used.add(key)
    require(len(item["formats"]) == 3 and set(item["formats"]) == FORMATS)
    names = [
        "response.md",
        *(f"{f}.{ext}" for f in item["formats"] for ext in ("docx", "pdf")),
    ]
    lines = item["manifest"]
    require([r["name"] for r in lines] == names and seal(lines) == manifest_digest)
    require(
        receipt["sha256"] == lines[0]["sha256"]
        and item["files"] == [r["sha256"] for r in lines]
    )
    require(
        all(
            type(r["bytes"]) is int
            and r["bytes"] > 0
            and re.fullmatch("[a-f0-9]{64}", r["sha256"])
            for r in lines
        )
    )
    require(
        all(
            type(r["pages"]) is int and r["pages"] > 0
            if r["name"].endswith(".pdf")
            else r["pages"] is None
            for r in lines
        )
    )
    require(
        sum(r["pages"] or 0 for r in lines) <= item["pages"]
        and sum(r["bytes"] for r in lines) <= min(LIMIT, item["size"])
    )
    return {
        "schema": "af.delivery.1",
        "terms": {
            field: [
                {"section": key, "wording_digest": seal(text[key])}
                for key in getattr(plan, field)
            ]
            for field in ("scope", "exclusions", "acceptance")
        },
        "manifest": manifest_digest,
        "basis": seal(
            [
                view["revision"],
                view["dispatch_revision"],
                view["bid_revision"],
                plan.lot,
                plan.receipt,
                item["approved"],
                item["by"],
                item["recipient"],
                item["expires"],
                view["sections"],
                view["commitments"],
            ]
        ),
        "requires_manual_review": True,
    }


def restore(package, view, terms, manifest_digest, expected_snapshot, now):
    frozen = freeze(view, terms, manifest_digest, now)
    require(seal(frozen) == expected_snapshot)
    require(len(package) <= LIMIT + 65536)
    lines = view["release"]["manifest"]
    rebuilt = BytesIO()
    with ZipFile(BytesIO(package)) as original, ZipFile(rebuilt, "w") as dest:
        require(original.namelist() == [r["name"] for r in lines])
        for row, info in zip(lines, original.infolist(), strict=True):
            require(
                info.compress_type == ZIP_STORED
                and info.file_size == row["bytes"]
                and not info.flag_bits & 1
            )
            data = original.read(info)
            require(sha256(data).hexdigest() == row["sha256"])
            dest.writestr(ZipInfo(info.filename), data)
    require(package == rebuilt.getvalue())
    return frozen, rebuilt.getvalue()


def read(path, limit):
    with path.open("rb") as f:
        b = f.read(limit + 1)
    require(0 < len(b) <= limit)
    return b


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("view", type=Path)
    cli.add_argument("terms", type=Path)
    cli.add_argument("--manifest", required=True)
    cli.add_argument("--package", type=Path, required=True)
    cli.add_argument("--expected")
    cli.add_argument("--restore-to", type=Path)
    args = cli.parse_args()
    if args.restore_to and not args.expected:
        cli.error("Supply a previously verified snapshot digest.")
    try:
        view, terms = [json.loads(read(p, 8_000_000)) for p in (args.view, args.terms)]
        now = datetime.now(UTC)
        frozen = freeze(view, terms, args.manifest, now)
        digest = seal(frozen)
        frozen, data = restore(
            read(args.package, LIMIT + 65536),
            view,
            terms,
            args.manifest,
            args.expected if args.expected is not None else digest,
            now,
        )
        if args.restore_to:
            with open(
                args.restore_to, "xb", opener=lambda p, f: os.open(p, f, 0o600)
            ) as out:
                out.write(data)
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        AttributeError,
        RuntimeError,
        RecursionError,
        BadZipFile,
        OSError,
        OverflowError,
    ):
        cli.error(
            "Cannot verify or recreate this package. Recheck authorization, revisions and output path."
        )
    print(
        json.dumps(
            {
                "snapshot": digest,
                "scope": frozen,
                "package_digest": sha256(data).hexdigest(),
                "files": 7,
                "delivery_allowed": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
