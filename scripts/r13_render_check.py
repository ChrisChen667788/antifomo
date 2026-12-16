"""Check four pinned artifacts from the independent 2.126 review and the missing-font control."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_pdf_preview import (
    PreviewUnavailable,
    _fonts,
    render_pdf,
    verify_pdf,
)


def digest(value):
    return sha256(value).hexdigest()


def run():
    fixtures = ROOT / "docs/reviews/2026-12-11/field/outputs"
    out = ROOT / "docs/r13/preview"
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "fixture_commit": "639e1c3 (business code); review fixtures are identified by hash",
        "converter": subprocess.check_output(
            ["soffice", "--version"], text=True
        ).strip(),
        "fonts": [
            {"name": p.name, "sha256": digest(p.read_bytes())} for p in sorted(_fonts())
        ],
        "documents": {},
    }
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        for kind in ("solution", "poc", "acceptance", "operations"):
            old = fixtures / (kind + ".pdf")
            try:
                verify_pdf(old, work)
            except PreviewUnavailable as error:
                reason = str(error)
            else:
                raise AssertionError("Known bad rendering passed: " + kind)
            doc = (fixtures / (kind + ".docx")).read_bytes()
            rendered = render_pdf(doc)
            pdf = out / (kind + ".pdf")
            pdf.write_bytes(rendered)
            subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-singlefile",
                    "-scale-to",
                    "900",
                    str(pdf),
                    str(out / kind),
                ],
                check=True,
                capture_output=True,
            )
            report["documents"][kind] = {
                "original_sha256": digest(doc),
                "negative_control_sha256": digest(old.read_bytes()),
                "control_rejected": reason,
                "pdf_sha256": digest(rendered),
                **verify_pdf(pdf, work),
            }
    sample = (fixtures / "acceptance.docx").read_bytes()
    barrier = Barrier(8)

    def convert(_):
        barrier.wait(timeout=10)
        start = perf_counter()
        try:
            body = render_pdf(sample)
            result = "ok" if body.startswith(b"%PDF-") else "invalid_file"
        except PreviewUnavailable as exc:
            result = str(exc)
        return {"outcome": result, "ms": round((perf_counter() - start) * 1000, 1)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(convert, range(8)))
    assert sorted(x["outcome"] for x in results) == sorted(
        ["ok"] * 2 + ["preview_busy"] * 6
    ), results
    assert render_pdf(sample).startswith(b"%PDF-")
    report["conversion_burst"] = {
        "workers": 8,
        "results": results,
        "single_retry_after_burst": "ok",
    }
    (out / "checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    run()
