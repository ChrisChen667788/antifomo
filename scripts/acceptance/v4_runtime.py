"""Offline acceptance. Only the eight built-in synthetic cases leave this process."""

from __future__ import annotations

import argparse
import json
import sys
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from app.core.config import get_settings
    from app.services import commercial_v4_comparison as cmp
    from app.services import commercial_v4_runtime as rt

    lines = [c[2] for c in cmp.CASES]
    if not rt.budget(lines)["fits"]:
        raise RuntimeError("budget")
    start = monotonic()
    baseline = cmp.score(
        {
            (i, m["topic"])
            for i, line in enumerate(lines, 1)
            for m in rt.clauses.analyse(line, "rules")["matches"]
        },
        cmp._time(start),
    )
    settings = get_settings()
    settings.commercial_local_model = "qwen3.5:0.8b"
    settings.commercial_local_digest = next(
        t["digest"]
        for t in rt.adapter._request("/api/tags")["models"]
        if t["name"] == settings.commercial_local_model
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--warm",
        action="store_true",
        help="Preload the pinned local model in Ollama before the timed run",
    )
    args = parser.parse_args()
    warm_ms = None
    spec = rt.configuration()
    if args.warm:
        rt.identity(spec)
        rt.guard_memory(rt.estimate(spec))
        info = rt.adapter._request("/api/show", {"model": spec["name"]})
        if info.get("remote_host") or info.get("remote_model"):
            raise RuntimeError("remote_model")
        connection = HTTPConnection("127.0.0.1", 11434, timeout=180)
        try:
            start = monotonic()
            connection.request(
                "POST",
                "/api/chat",
                json.dumps(
                    {
                        "model": spec["name"],
                        "messages": [],
                        "stream": False,
                        "options": {"num_ctx": 4096},
                    }
                ),
                {"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            if response.status != 200 or not json.loads(response.read(65536)).get(
                "done"
            ):
                raise RuntimeError("preload")
            rt.identity(spec)
            warm_ms = cmp._time(start)
        finally:
            connection.close()

    result, verified = cmp._model(spec, lines)
    report = {
        "manifest": cmp.MANIFEST,
        "synthetic": True,
        "warm_ms": warm_ms,
        "configuration": spec,
        "identity": verified,
        "rules": baseline,
        "ollama": result,
    }
    output = (
        ROOT
        / "output/acceptance"
        / ("v4-runtime-warm.json" if args.warm else "v4-runtime.json")
    )
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        result["rows"][0]["error"] or "verified",
        result["missed"],
        result["false_positive"],
    )
    if not verified:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
