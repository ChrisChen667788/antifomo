"""Bounded in-memory inspection shared by the web preview and CLI."""

import json
import warnings
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal

from PIL import Image, ImageChops, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.commercial_wave_scan_reading import layout
from app.services.commercial_wave_scan_rows import HEAD

MAX_PIXELS = 20_000_000
MAX_BYTES = 24 * 1024 * 1024
MAX_BATCH = 100_000_000
Coordinate = Annotated[int, Field(ge=0, le=100_000)]
Cell = Annotated[str, Field(max_length=512)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Picture(Record):
    file: str = Field(min_length=1, max_length=200)
    sha256: Digest


class Box(Record):
    rect: list[Coordinate] = Field(min_length=4, max_length=4)

    def checked(self, size):
        left, top, right, bottom = self.rect
        if not (left < right <= size[0] and top < bottom <= size[1]):
            raise ValueError("outside_page")
        return tuple(self.rect)


class Patch(Picture):
    source_sha256: Digest
    # Last review must have used this exact orientation and region.
    target_sha256: Digest


class Mark(Box):
    rescan: Patch | None = None


class Row(Record):
    cells: list[Cell] = Field(min_length=len(HEAD), max_length=len(HEAD))
    continuation: bool = False


class Vote(Record):
    reviewer: str = Field(min_length=1, max_length=48, pattern=r"^[\p{L}\p{N}_.-]+$")
    choice: Literal["accept", "reject"]
    target_sha256: Digest


class Block(Box):
    raw: str = Field(min_length=1, max_length=512)
    truth: str | None = Field(default=None, min_length=1, max_length=512)
    kind: Literal["body", "note", "code"]
    votes: list[Vote] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def bounded_code(self):
        if self.kind == "code" and len(self.raw) > 48:
            raise ValueError("long_code")
        return self


class Page(Picture):
    blocks: list[Block] = Field(default_factory=list, max_length=250)
    gutter: int | None = None
    dpi: int | None = Field(default=None, ge=1, le=9600)
    background: Box | None = None
    order: int = Field(ge=1, le=100)
    clockwise: int = 0
    rows: list[Row] = Field(default_factory=list, max_length=500)
    text: list[Box] = Field(default_factory=list, max_length=200)
    seals: list[Mark] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def check_rotation(self):
        if self.clockwise not in (0, 90, 180, 270):
            raise ValueError("rotation")
        return self


class Batch(Record):
    schema_version: Literal["scan/1"]
    pages: list[Page] = Field(min_length=1, max_length=100)
    declared_total: Cell | None = None

    @model_validator(mode="after")
    def check_order(self):
        if sorted(p.order for p in self.pages) != list(range(1, len(self.pages) + 1)):
            raise ValueError("page_order")
        if len({p.file for p in self.pages}) != len(self.pages):
            raise ValueError("repeated_file")
        blocks = [b for p in self.pages for b in p.blocks]
        if sum(len(b.raw) * len(b.truth or "") for b in blocks) > 5_000_000:
            raise ValueError("cer_budget")
        if sum(len(b.raw) for b in blocks if b.kind == "code") > 12000:
            raise ValueError("code_budget")
        return self


def decode(data, item, clockwise, remaining, formats=("JPEG", "PNG", "TIFF")):
    if sha256(data).hexdigest() != item.sha256:
        raise ValueError("changed_file")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(data), formats=formats) as source:
            if source.width * source.height > min(MAX_PIXELS, remaining):
                raise ValueError("pixel_budget")
            if (
                getattr(source, "n_frames", 1) != 1
                or source.mode not in ("1", "L", "RGB")
                or "transparency" in source.info
            ):
                raise ValueError("unsupported_layer")
            exif = source.getexif().get(274, 1)
            if exif not in range(1, 9):
                raise ValueError("orientation")
            if source.format == "TIFF" and exif != 1:
                # TIFF decoders may already apply orientation during load.
                raise ValueError("ambiguous_tiff")
            image = ImageOps.exif_transpose(source).convert("RGB")
            if clockwise:
                image = image.rotate(-clockwise, expand=True)
            image.info.clear()
            return image, {
                "encoded_size": source.size,
                "exif_orientation": exif,
                "clockwise": clockwise,
                "result_size": image.size,
            }


def intersection(a, b):
    region = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    if region[2] > region[0] and region[3] > region[1]:
        return region
    return None


def red_count(tile):
    r, g, b = tile.split()
    delta = ImageChops.subtract(r, ImageChops.lighter(g, b))
    return sum(delta.histogram()[60:])


def binding(page, rect):
    key = [page.sha256, page.order, page.clockwise, rect]
    return sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()


def inspect(page, image, remaining, load):
    remaining -= image.width * image.height
    reading = layout(page, image)
    boxes = list(
        dict.fromkeys(
            t.checked(image.size)
            for t in [*page.text, *page.blocks]
            if getattr(t, "kind", None) != "note"
        )
    )
    seals = [s.checked(image.size) for s in page.seals]
    findings = []
    for i, (mark, rect) in enumerate(zip(page.seals, seals, strict=True)):
        if any(intersection(rect, other) for other in seals[:i]):
            raise ValueError("overlapping_marks")
        hits = [
            {"text": j, "intersection": hit}
            for j, box in enumerate(boxes, 1)
            if (hit := intersection(rect, box))
        ]
        digest = binding(page, rect)
        before = image.crop(rect)
        result = {
            "seal": i + 1,
            "rect": rect,
            "text_hits": hits,
            "target_sha256": digest,
            "red_pixels": red_count(before),
            "rescan": None,
            "review_required": bool(hits),
        }
        if patch := mark.rescan:
            if (
                not hits
                or patch.source_sha256 != page.sha256
                or patch.target_sha256 != digest
            ):
                raise ValueError("stale_rescan")
            tile, patch_meta = load(patch, remaining)
            if tile.size != before.size:
                raise ValueError("rescan_size")
            remaining -= tile.width * tile.height
            image.paste(tile, rect)
            result["rescan"] = {
                **patch.model_dump(),
                **patch_meta,
                "red_pixels": red_count(tile),
            }
        findings.append(result)
    return findings, reading, remaining


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("repeated_key")
    return obj
