"""Local page, table, dates and rescan review. No network or business credentials."""

import argparse
import json
import shutil
import warnings
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image, ImageChops, ImageDraw, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scan_reading import assessment, html_preview, layout
from scan_reading import target as block_target
from scan_rows import HEAD, merge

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


def read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("regular_file_required")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if not 0 < len(data) <= limit:
        raise ValueError("file_size")
    return data


def picture(folder, item, clockwise, remaining):
    if (
        Path(item.file).name != item.file
        or "\\" in item.file
        or item.file in (".", "..")
    ):
        raise ValueError("local_file_required")
    data = read(folder / item.file, MAX_BYTES)
    if sha256(data).hexdigest() != item.sha256:
        raise ValueError("changed_file")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "TIFF")) as source:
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


def annotate(folder, page, out, remaining):
    image, meta = picture(folder, page, page.clockwise, remaining)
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
            tile, patch_meta = picture(folder, patch, 0, remaining)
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
    name = f"page-{page.order:03d}-review.png"
    target = out / name
    with target.open("xb") as stream:
        image.save(stream, format="PNG")
    with target.open("rb") as stream:
        result_hash = file_digest(stream, "sha256").hexdigest()
    return {
        "order": page.order,
        "source": page.file,
        "sha256": page.sha256,
        **meta,
        "derived": name,
        "derived_sha256": result_hash,
        "regions": findings,
        "layout": reading,
    }, remaining


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("repeated_key")
    return obj


def review(manifest, out):
    data = read(manifest, 4 * 1024 * 1024)
    batch = Batch.model_validate(
        json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    )
    pages = sorted(batch.pages, key=lambda p: p.order)
    table = merge(pages, batch.declared_total)
    report = {
        "preview_only": True,
        "authorization": False,
        "manifest_sha256": sha256(data).hexdigest(),
        "input_order": [p.order for p in batch.pages],
        "pages": [],
        "table": table,
    }
    out.mkdir(mode=0o700)
    try:
        remaining = MAX_BATCH
        for page in pages:
            record, remaining = annotate(manifest.parent, page, out, remaining)
            report["pages"].append(record)
        report["assessment"] = assessment(report["pages"])
        with (out / "review.html").open("x", encoding="utf-8") as html:
            html.write(html_preview(report))
        with (out / "review.json").open("x", encoding="utf-8") as fp:
            json.dump(report, fp, ensure_ascii=False, indent=2)
        return report
    except BaseException:
        # Only delete the fresh directory created above. Never overwrite an existing review.
        shutil.rmtree(out, ignore_errors=True)
        raise


def example(out):
    out.mkdir(mode=0o700)
    a = Image.new("RGB", (144, 96), "white")
    draw = ImageDraw.Draw(a)
    draw.text((8, 15), "Item A: 15.05", fill="black")
    target = [20, 8, 56, 44]
    tile = a.crop(target)
    draw.ellipse((20, 8, 55, 43), outline="red", width=3)
    a.rotate(90, expand=True).save(out / "a.png")
    tile.save(out / "rescan.png")
    b = Image.new("RGB", (96, 144), "white")
    ImageDraw.Draw(b).text((8, 12), "Item B: 5.00", fill="black")
    draw = ImageDraw.Draw(b)
    draw.text((4, 42), "B-O1", fill="black")
    draw.text((52, 42), "C-12", fill="black")
    draw.text((4, 85), "note", fill="gray")
    b.save(out / "b.png")

    def photo(file):
        return {"file": file, "sha256": sha256((out / file).read_bytes()).hexdigest()}

    first = {
        **photo("a.png"),
        "order": 1,
        "clockwise": 90,
        "text": [{"rect": [8, 15, 89, 29]}],
        "seals": [{"rect": target}],
        "rows": [
            {"cells": HEAD},
            {"cells": ["A", "15.05", "壹拾伍元", "2028-02-29", ""]},
        ],
    }
    second = {
        **photo("b.png"),
        "order": 2,
        "gutter": 48,
        "dpi": 300,
        "background": {"rect": [82, 102, 92, 112]},
        "blocks": [
            {"kind": "body", "rect": [52, 42, 84, 56], "raw": "C-12", "truth": "C-12"},
            {"kind": "code", "rect": [4, 42, 32, 56], "raw": "B-01", "truth": "B-O1"},
            {"kind": "note", "rect": [4, 85, 32, 100], "raw": "note"},
        ],
        "rows": [
            {"cells": HEAD},
            {"cells": ["", "", "零伍分", "", "2028-03-01"], "continuation": True},
            {"cells": ["B", "5.00", "陆元整", "2027-02-29", "2027-01-01"]},
        ],
    }
    b_model = Page.model_validate(second)
    fingerprint = block_target(b_model, b_model.blocks[1])
    second["blocks"][1]["votes"] = [
        {"target_sha256": fingerprint, "reviewer": "A", "choice": "accept"},
        {"target_sha256": fingerprint, "reviewer": "B", "choice": "reject"},
    ]
    manifest = {
        "schema_version": "scan/1",
        "pages": [second, first],
        "declared_total": "20.05",
    }
    (out / "source.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    first["seals"][0]["rescan"] = {
        **photo("rescan.png"),
        "source_sha256": first["sha256"],
        "target_sha256": binding(Page.model_validate(first), target),
    }
    (out / "replacement.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("example").add_argument("directory", type=Path)
    run = commands.add_parser("review")
    run.add_argument("manifest", type=Path)
    run.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.cmd == "example":
            example(args.directory)
        else:
            report = review(args.manifest, args.out)
            table = report["table"]
            print(
                json.dumps(
                    {
                        "pages": len(report["pages"]),
                        "rows": len(table["rows"]),
                        "row_issues": sum(bool(row["issues"]) for row in table["rows"]),
                        "region_reviews": sum(
                            item["review_required"]
                            for page in report["pages"]
                            for item in page["regions"]
                        ),
                        "agrees": table["agrees"],
                        "adjudications_due": len(report["assessment"]["needs_third"]),
                        "preview_only": True,
                    }
                )
            )
    except FileExistsError:
        parser.error("Destination exists. Choose a new directory.")
    except (
        OSError,
        ValueError,
        OverflowError,
        RecursionError,
        TypeError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        code = (
            str(exc)
            if type(exc) is ValueError
            and str(exc).replace("_", "").isalpha()
            and len(str(exc)) < 40
            else "invalid input or inaccessible output"
        )
        parser.error(code)


if __name__ == "__main__":
    main()
