"""Local page, table, dates and rescan review. No network or business credentials."""

import argparse
import json
import shutil
import sys
from hashlib import file_digest, sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services.commercial_wave_scan_images import (  # noqa: F401
    MAX_BATCH,
    MAX_BYTES,
    MAX_PIXELS,
    Batch,
    Block,
    Box,
    Mark,
    Page,
    Patch,
    Picture,
    Record,
    Row,
    Vote,
    binding,
    decode,
    inspect,
    intersection,
    red_count,
    unique,
)
from PIL import Image, ImageDraw
from scan_reading import assessment, html_preview
from scan_reading import target as block_target
from scan_rows import HEAD, merge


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
    return decode(data, item, clockwise, remaining)


def annotate(folder, page, out, remaining):
    image, meta = picture(folder, page, page.clockwise, remaining)
    findings, reading, remaining = inspect(
        page, image, remaining, lambda patch, limit: picture(folder, patch, 0, limit)
    )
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
