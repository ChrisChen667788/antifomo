"""Application binding for scan/1. No filesystem, OCR service, writes or votes."""

import base64
import json
from hashlib import sha256
from io import BytesIO
from threading import BoundedSemaphore
from typing import Literal

from fastapi import HTTPException
from PIL import Image
from pydantic import Field

from app.services import commercial_business as business
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_wave_scan_images as image
from app.services import commercial_wave_scan_reading as reading
from app.services import commercial_wave_scan_rows as rows
from app.services.commercial_runtime import digest
from app.services.commercial_wave_bid_pages import readable

SLOTS = BoundedSemaphore(1)
MAX_PIXELS = 12_000_000
BATCH_PIXELS = 24_000_000


class Discover(image.Record):
    action: Literal["scan"] = "scan"


class Inspect(image.Record):
    action: Literal["inspect"]
    stamp: image.Digest
    lot: str = Field(min_length=1, max_length=300)
    start: int = Field(ge=1, le=100000)
    manifest: str = Field(min_length=1, max_length=512_000)
    files: dict[str, str] = Field(min_length=1, max_length=32)


def sources(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    view = volumes.read(db, actor, oid)
    available = [
        {
            "id": v["id"],
            "lot": v["lot"],
            "pages": v["total"],
            "parts": [
                {k: p[k] for k in ("part", "start", "end", "digest")}
                for p in v["parts"]
            ],
        }
        for v in view["volumes"]
        if readable(v)
    ]
    return digest(
        [
            str(actor.user_id),
            str(opp.space_id),
            str(oid),
            opp.revision,
            view["revision"],
            view["lot_access"],
            view["roles"],
            view["basis"],
            available,
        ]
    ), available


def validate(cmd):
    raw = cmd.manifest.encode()
    if len(raw) > 512000:
        raise ValueError("size")
    batch = image.Batch.model_validate(
        json.loads(cmd.manifest, object_pairs_hook=image.unique)
    )
    names = [p.file for p in batch.pages] + [
        m.rescan.file for p in batch.pages for m in p.seals if m.rescan
    ]
    if (
        sum(map(len, cmd.files.values())) > 6_000_100
        or len(batch.pages) > 12
        or set(names) != cmd.files.keys()
        or len(names) != len(set(names))
        or any(
            any(c in "/\\" or ord(c) < 32 for c in name) or name in {".", ".."}
            for name in names
        )
        or sum(len(p.blocks) for p in batch.pages) > 500
        or sum(len(p.rows) for p in batch.pages) > 1000
        or sum(len(b.raw) for p in batch.pages for b in p.blocks if b.kind == "code")
        > 1024
    ):
        raise ValueError("manifest")
    return batch, sha256(raw).hexdigest()


def thumbnail(original):
    preview = original.copy()
    preview.thumbnail((820, 820), Image.Resampling.LANCZOS)
    with BytesIO() as buf:
        preview.save(buf, "JPEG", quality=82)
        return base64.b64encode(buf.getvalue()).decode("ascii")


def inspect(cmd, src):
    batch, manifest = validate(cmd)
    if cmd.start + len(batch.pages) - 1 > src["pages"]:
        raise ValueError("range")

    def load(item, budget, turn=0):
        raw = base64.b64decode(cmd.files[item.file], validate=True)
        if len(raw) > 4_500_000:
            raise ValueError("image")
        return image.decode(
            raw, item, turn, min(MAX_PIXELS, budget), formats=("JPEG", "PNG")
        )

    pages = sorted(batch.pages, key=lambda p: p.order)
    report = {
        "manifest": manifest,
        "input_order": [p.order for p in batch.pages],
        "pages": [],
        "table": rows.merge(pages, batch.declared_total),
        "operator_mapping": True,
        "authenticated_votes": False,
        "external_ocr": False,
    }
    total = report["table"]["sum_fen"]
    if total is not None and total > 2**53 - 1:
        report["table"]["sum_fen"] = str(total)
    budget = BATCH_PIXELS
    for page in pages:
        n = cmd.start + page.order - 1
        part = next((r for r in src["parts"] if r["start"] <= n <= r["end"]), None)
        if not part:
            raise ValueError("range")
        bitmap, meta = load(page, budget, page.clockwise)
        before = thumbnail(bitmap) if any(m.rescan for m in page.seals) else None
        regions, layout, budget = image.inspect(page, bitmap, budget, load)
        projected = {
            "order": page.order,
            "physical": n,
            "part": part["part"],
            "document": part["digest"],
            "sha256": page.sha256,
            **meta,
            "layout": layout,
            "regions": regions,
            "before_jpeg": before,
            "preview_jpeg": thumbnail(bitmap),
        }
        report["pages"].append(projected)
        bitmap.close()
    report["assessment"] = reading.assessment(report["pages"])
    report["binding"] = digest([cmd.stamp, src["id"], cmd.start, manifest])
    return report


def analyse(db, actor, oid, command):
    model = Discover if command.get("action", "scan") == "scan" else Inspect
    cmd = model.model_validate(command)
    stamp, available = sources(db, actor, oid)
    if isinstance(cmd, Discover):
        result = {"volumes": available}
    else:
        if stamp != cmd.stamp:
            raise HTTPException(409)
        src = next((v for v in available if v["lot"] == cmd.lot), None)
        if src is None:
            raise HTTPException(403)
        if not SLOTS.acquire(blocking=False):
            raise HTTPException(429)
        try:
            result = inspect(cmd, src)
        finally:
            SLOTS.release()
        db.expire_all()
        if sources(db, actor, oid)[0] != stamp:
            raise HTTPException(409)
    return {
        "stamp": stamp,
        "action": cmd.action,
        "lot": getattr(cmd, "lot", None),
        "result": result,
        "manual_review": True,
        "write_allowed": False,
    }
