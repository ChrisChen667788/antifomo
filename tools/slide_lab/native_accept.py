"""macOS native round trip of trusted synthetic slide-lab samples, by copy only.

No app launches, user-document selection, keystrokes, preference overrides, or
permission clicks. Native rendering is optional because new PDF destinations
can require explicit user approval. See docs/slide-studio/native-acceptance.md.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring
from PIL import Image

from .catalog import digest, save

PPT = "com.microsoft.Powerpoint"
PSD = "com.adobe.Photoshop"
SCRIPT = Path(__file__).with_name("native_accept_powerpoint.applescript")
SHAPES = {"sp", "grpSp", "pic", "graphicFrame", "cxnSp"}


class Blocked(Exception):
    """Only constant reason codes; do not copy native error text into reports."""


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def structure(path, measure=()):
    """Bounded package checks for known local exports. Not an untrusted-file sanitizer."""
    with ZipFile(path) as archive:
        names = archive.namelist()
        require(len(set(names)) == len(names) < 2500, "package_entries")
        require(
            sum(i.file_size for i in archive.infolist()) < 128 * 1024**2, "package_size"
        )
        for name in names:
            low = name.lower()
            require(
                not any(
                    x in low for x in ("vbaproject", "embeddings/", "activex/", "../")
                ),
                "embedded_content",
            )
            if low.endswith(".rels"):
                for rel in fromstring(archive.read(name)):
                    target = rel.get("Target", "")
                    require(
                        rel.get("TargetMode", "Internal") == "Internal"
                        and ":" not in target
                        and not target.startswith("//"),
                        "external_link",
                    )
        count = sum(
            bool(re.fullmatch("ppt/slides/slide[0-9]+[.]xml", n)) for n in names
        )
        require(1 <= count <= 60, "slide_count")
        require(
            len(measure) <= 12
            and all(1 <= page <= count and obj >= 1 for page, obj in measure),
            "invalid_text_probe",
        )
        shape_count = groups = connectors = dashed = arrows = 0
        first_text = None
        for i in range(1, count + 1):
            tree = fromstring(archive.read(f"ppt/slides/slide{i}.xml")).find(
                ".//{*}spTree"
            )
            require(tree is not None, "missing_slide_tree")
            items = [s for s in tree if s.tag.split("}")[-1] in SHAPES]
            for page, obj in measure:
                if page == i:
                    require(
                        obj <= len(items)
                        and items[obj - 1].tag.endswith("}sp")
                        and items[obj - 1].findtext(".//{*}t"),
                        "invalid_text_probe",
                    )
            shape_count += len(items)
            groups += len(tree.findall(".//{*}grpSp"))
            for line in tree.findall(".//{*}cxnSp"):
                connectors += 1
                dashed += any(
                    x.get("val") != "solid" for x in line.findall(".//{*}prstDash")
                )
                arrows += (
                    sum(
                        x.get("type", "none") != "none"
                        for k in ("headEnd", "tailEnd")
                        for x in line.findall(".//{*}" + k)
                    )
                    == 1
                )
            if i == 1:
                for index, shape in enumerate(items, start=1):
                    if shape.tag.endswith("}sp") and shape.findtext(".//{*}t"):
                        first_text = index, shape.findtext(".//{*}t").startswith("[AF]")
                        break
        require(first_text is not None, "no_text_box")
        return {
            "slides": count,
            "objects": shape_count,
            "groups": groups,
            "connectors": connectors,
            "one_way": arrows,
            "dashed": dashed,
            "text_index": first_text[0],
            "edited": first_text[1],
        }


def psd_structure(path):
    with Image.open(path, formats=("PSD",)) as src:
        require(64 <= src.width == src.height <= 2048, "psd_size")
        require(
            [x[0] for x in src.layers] == ["01-Plinth", "02-Clause", "03-Search"],
            "psd_layers",
        )
        return {"layers": len(src.layers), "width": src.width, "height": src.height}


def preflight(bundle):
    if sys.platform != "darwin":
        raise Blocked("macos_required")
    from AppKit import NSBundle, NSRunningApplication, NSWorkspace

    url = NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(bundle)
    require(url is not None, "application_missing")
    instances = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle)
    require(len(instances) == 1, "need_one_running_application")
    require(not instances[0].isActive(), "application_in_use")
    # askUserIfNeeded=false. Permission is never requested by this preflight.
    ae = ctypes.CDLL(
        "/System/Library/Frameworks/CoreServices.framework/Frameworks/AE.framework/AE"
    )
    descriptor = ctypes.create_string_buffer(64)
    data = bundle.encode("ascii")
    require(
        ae.AECreateDesc(0x62756E64, data, len(data), descriptor) == 0,
        "address_unavailable",
    )
    try:
        allowed = ae.AEDeterminePermissionToAutomateTarget(
            descriptor, 0x2A2A2A2A, 0x2A2A2A2A, False
        )
        require(allowed == 0, "automation_not_granted")
    finally:
        ae.AEDisposeDesc(descriptor)
    return str(
        NSBundle.bundleWithURL_(url).objectForInfoDictionaryKey_(
            "CFBundleShortVersionString"
        )
    )


def command(*args):
    try:
        proc = subprocess.run(
            [str(arg) for arg in args],
            timeout=32,
            capture_output=True,
            text=True,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Blocked("timeout_check_dialog") from None
    if proc.returncode:
        code = re.search(r"\((-?\d+)\)\s*$", proc.stderr)
        raise Blocked("native_error_" + (code.group(1) if code else "unknown"))
    return proc.stdout.strip()


def state():
    fields = command("/usr/bin/osascript", SCRIPT, "state").split(", ")
    require(
        len(fields) == 3 and fields[0] == "false" and fields[2] == "0",
        "application_in_use",
    )
    return int(fields[1])


def roundtrip(copy, report, original=None, measure=()):
    info = report["structure"]
    require(not info["edited"], "already_marked")
    n = state()

    def act(operation, *args):
        return command(
            "/usr/bin/osascript",
            SCRIPT,
            operation,
            copy,
            copy.name,
            info["text_index"],
            *args,
        )

    def settled(want):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            time.sleep(0.25)
            docs = state()
            if docs == want:
                return
            require(docs in (n, n + 1), "document_set_changed")
        raise Blocked("document_count_timeout")

    def load():
        require(state() == n, "document_set_changed")
        command("/usr/bin/open", "-g", "-b", PPT, copy)
        settled(n + 1)

    for stage, mark in (("opened", "false"), ("reopened", "true")):
        load()
        observed = act("inspect").split(", ")
        require(
            observed == [str(info["slides"]), str(info["objects"]), mark, "false"],
            "object_or_text_mismatch",
        )
        report[stage] = True
        if stage == "opened":
            for slide, index in measure:
                values = [int(x) for x in act("measure", slide, index).split(", ")]
                require(
                    len(values) == 4 and all(x > 0 for x in values),
                    "invalid_measurement",
                )
                report.setdefault("measure", []).append(
                    {
                        "slide": slide,
                        "index": index,
                        "lines": values[0],
                        "box_pt": values[1],
                        "height_pt": values[2],
                        "width_pt": values[3],
                    }
                )
            require(act("edit") == "saved", "save_failed")
        require(act("close") == "closed", "close_failed")
        settled(n)
    after = structure(copy)
    report["after"] = after
    require(after == {**info, "edited": True}, "package_changed")
    report["native_roundtrip"] = True
    if original is not None:
        # Preserve the input layout: do not export the [AF] edit probe.
        # Export last so a destination prompt cannot invalidate edit evidence.
        copy = scratch_copy(original, copy.parent, report["source_sha256"])
        pdf = Path(str(copy) + ".pdf")
        require(state() == n and not pdf.exists(), "unsafe_pdf_target")
        load()
        require(act("pdf", pdf) == "exported", "export_failed")
        if state() == n + 1:
            require(act("close") == "closed", "close_failed")
        settled(n)
        report["pdf"] = verify_pdf(pdf, info["slides"])

        require(not report["pdf"]["issues"], "visual_review_required")


def line_review(xml):
    """Return page numbers and issue counts, never the slide text."""
    pages = fromstring(xml).findall(".//{*}page")
    issues = []
    for number, page in enumerate(pages, 1):
        counts = {"orphan_marks": 0, "date_periods": 0}
        lines = page.findall(".//{*}line")
        if not lines:
            counts["no_text_layer"] = 1
        for line in lines:
            text = "".join("".join(line.itertext()).split())
            if re.fullmatch("[。，！？、；：]+", text):
                counts["orphan_marks"] += 1
            if re.fullmatch(r"[0-9]{1,2}月[0-9]{1,2}日。", text):
                counts["date_periods"] += 1
        if any(counts.values()):
            issues.append({"page": number, **counts})
    return len(pages), issues


def verify_pdf(pdf, expected, out=None):
    """Screen a trusted local PDF without attributing its renderer."""
    count, issues = line_review(command("pdftotext", "-bbox-layout", pdf, "-"))
    require(count == expected > 0, "pdf_page_count")
    output = (out or pdf.parent) / ("proof-" + uuid.uuid4().hex)
    output.mkdir(mode=0o700)
    command("pdftoppm", "-png", "-scale-to", "880", pdf, output / "page")
    pages = list(output.glob("page-*.png"))
    require(len(pages) == expected, "raster_page_count")
    for path in pages:
        with Image.open(path) as im:
            lo, hi = im.convert("L").getextrema()
            require(hi - lo >= 30, "blank_or_flat_page")
    return {
        "pages": expected,
        "nonflat_renders": expected,
        "sha256": digest(pdf),
        "issues": issues,
    }


def scratch_copy(source, out, expected):
    copy = out / ("af-check-" + uuid.uuid4().hex + source.suffix)
    with source.open("rb") as original, copy.open("xb") as scratch:
        shutil.copyfileobj(original, scratch)
    require(digest(copy) == expected, "copy_changed")
    return copy


def photoshop(copy, report):
    script = Path(__file__).with_name("native_accept_photoshop.jsx")
    app = """on run argv
    set jsText to read (POSIX file (item 1 of argv)) as «class utf8»
    tell application id "com.adobe.Photoshop"
        if frontmost or (count documents) > 0 then error number -128
        set scratchPath to item 2 of argv
        return do javascript jsText with arguments {scratchPath}
    end tell
end run"""
    require(
        command("/usr/bin/osascript", "-e", app, script, copy) == "reopened",
        "psd_toggle_failed",
    )
    require(psd_structure(copy) == report["structure"], "psd_structure_changed")
    report["native_roundtrip"] = True


def inspect_sample(source, out, execute=False, render=False, measure=()):
    report = {
        "status": "blocked",
        "native_roundtrip": False,
        "render_requested": render,
    }
    try:
        require(
            source.suffix in (".pptx", ".psd") and not source.is_symlink(),
            "source_type",
        )
        require(
            source.is_file() and source.stat().st_size < 64 * 1024**2, "source_size"
        )
        require(not render or (execute and source.suffix == ".pptx"), "render_mode")
        report["source_sha256"] = digest(source)
        ppt = source.suffix == ".pptx"
        report["engine"] = "PowerPoint" if ppt else "Photoshop"
        require(not measure or (execute and ppt), "measure_mode")
        report["structure"] = (
            structure(source, measure) if ppt else psd_structure(source)
        )
        report["app_version"] = preflight(PPT if ppt else PSD)
        if execute:
            copy = scratch_copy(source, out, report["source_sha256"])
            if ppt:
                roundtrip(copy, report, source if render else None, measure)
            else:
                photoshop(copy, report)
            report["status"] = "passed"
        else:
            report["status"] = "preflight_only"
    except Blocked as exc:
        report["reason"] = str(exc)
    except Exception as exc:  # noqa: BLE001 - redact exception text in local reports
        report["reason"] = type(exc).__name__
    if "source_sha256" in report:
        try:
            report["source_unchanged"] = digest(source) == report["source_sha256"]
        except (OSError, ValueError):
            report["source_unchanged"] = False
        if not report["source_unchanged"]:
            report.update(
                status="blocked", reason="source_changed", native_roundtrip=False
            )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--render", action="store_true")
    parser.add_argument(
        "--pdf-pages",
        type=int,
        help="Inspect an existing trusted PDF without invoking a native application",
    )
    parser.add_argument(
        "--measure",
        action="append",
        metavar=("PAGE", "OBJECT"),
        nargs=2,
        default=[],
        type=int,
    )
    args = parser.parse_args()
    if args.measure and not (
        args.execute
        and args.source.suffix == ".pptx"
        and len(args.measure) <= 12
        and all(page > 0 and index > 0 for page, index in args.measure)
    ):
        parser.error(
            "--measure requires --execute and up to 12 one-based page/object pairs"
        )
    if args.pdf_pages is not None and (
        args.render
        or args.execute
        or args.source.suffix != ".pdf"
        or not 1 <= args.pdf_pages <= 60
    ):
        parser.error("--pdf-pages requires a PDF, 1-60 pages, and no other flags")
    os.umask(0o077)
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    out = args.output.resolve()
    if args.pdf_pages is not None:
        try:
            review = verify_pdf(args.source.resolve(), args.pdf_pages, out)
            report = {
                "status": "review_required" if review["issues"] else "pdf_only",
                "pdf": review,
            }
        except Blocked as exc:
            report = {"status": "blocked", "reason": str(exc)}
    else:
        report = inspect_sample(
            args.source, out, args.execute, args.render, args.measure
        )
    save(out / "native-report.json", report)
    print(report["status"], report.get("reason", ""))
    return 2 if report["status"] in ("blocked", "review_required") else 0


if __name__ == "__main__":
    raise SystemExit(main())
