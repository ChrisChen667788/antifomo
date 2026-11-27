"""Measure the team's attachment reader on the operator-selected R5 manifest, without emitting file names or excerpts."""

from concurrent.futures import ThreadPoolExecutor
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    DATABASE_URL="sqlite://",
    WECHAT_AGENT_AUTO_START="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
)
from app.services.commercial_quality import percentile
from app.services.commercial_signal_evidence import extract_page


def measure(manifest):
    inputs = []
    for item in json.loads(manifest.read_text()):
        for ref in item.get("files", []):
            path = Path(ref["path"])
            inputs.append((path.read_bytes(), path.suffix, ref.get("page")))
    if not inputs:
        raise ValueError("The selected manifest contains no files")

    def parse(spec):
        raw, suffix, page = spec
        before = perf_counter()
        body, _ = extract_page(raw, "attachment" + suffix, page)
        return (perf_counter() - before) * 1000, bool(body.strip())

    measurements = []
    for workers in (1, 4):
        started = perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            parsed = list(pool.map(parse, inputs * 3))
        elapsed = perf_counter() - started
        durations = [p[0] for p in parsed]
        measurements.append(
            {
                "workers": workers,
                "reads": len(parsed),
                "readable": sum(p[1] for p in parsed),
                "p50_ms": percentile(durations, 0.5),
                "p95_ms": percentile(durations, 0.95),
                "wall_seconds": round(elapsed, 4),
                "reads_per_second": round(len(parsed) / elapsed, 2),
            }
        )
    sizes = [len(raw) for raw, _, _ in inputs]
    return {
        "scope": "authorized materials; local parse only; no upload, OCR, or inference",
        "files": len(sizes),
        "formats": dict(Counter(f[1] for f in inputs)),
        "size_bytes": {"min": min(sizes), "p50": percentile(sizes, 0.5), "max": max(sizes)},
        "measurements": measurements,
    }


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--receipt", type=Path, required=True)
    a = p.parse_args()
    a.receipt.write_text(json.dumps(measure(a.manifest), ensure_ascii=False, indent=2) + "\n")
