"""Bound both HTTP response bodies and wall time, including DNS and robots lookups."""

import base64
import json
import subprocess
import sys
import time
from pathlib import Path


class ReadLimit(Exception):
    pass


class MeteredOpener:
    def __init__(self, opener, remaining):
        self.opener = opener
        self.remaining = remaining

    def open(self, *args, **kwargs):
        if not self.remaining:
            raise ReadLimit()
        return MeteredResponse(self.opener.open(*args, **kwargs), self)


class MeteredResponse:
    def __init__(self, response, meter):
        self.response = response
        self.meter = meter

    def __enter__(self):
        self.response.__enter__()
        return self

    def __exit__(self, *exc):
        return self.response.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self.response, name)

    def read(self, n):
        available = self.meter.remaining
        declared = self.response.headers.get("Content-Length", "")
        size = int(declared) if declared.isascii() and declared.isdigit() else None
        if not available or (size is not None and size > available):
            raise ReadLimit()
        raw = self.response.read(min(n, available))
        self.meter.remaining -= len(raw)
        # Without a verified end, even a one-byte probe would exceed the budget.
        if len(raw) == available and n > available and size != len(raw):
            raise ReadLimit()
        return raw


def download(url, config, limit):
    from fastapi import HTTPException

    from app.services.commercial_attachment_capture import read_file

    meters = []

    def wrap(opener):
        meter = MeteredOpener(opener, limit)
        meters.append(meter)
        return meter

    try:
        raw = read_file(
            url,
            {**config, "max_bytes": min(config["max_bytes"], limit)},
            wrap_opener=wrap,
        )
        result = {"content": base64.b64encode(raw).decode("ascii")}
    except ReadLimit:
        result = {"error": "attachment_source_byte_limit"}
    except HTTPException as exc:
        result = {"error": exc.detail["code"]}
    except (OSError, ValueError):
        # A transport interruption may already have consumed part of a body.
        return {"error": "attachment_origin_unavailable", "used": limit}
    used = limit - meters[0].remaining if meters else 0
    if result.get("error") == "attachment_origin_unavailable":
        used = limit
    return {**result, "used": used}


def timed_download(url, config, limit, deadline):
    """An interrupted transport is charged its full allowance and cannot outlive this call."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return {"error": "attachment_time_budget", "used": 0}
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.services.commercial_track_attachment_io"],
            input=json.dumps([url, config, limit]).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=Path(__file__).resolve().parents[2],
            timeout=remaining,
            check=True,
        )
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "attachment_time_budget", "used": limit}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"error": "attachment_origin_unavailable", "used": limit}


if __name__ == "__main__":
    json.dump(download(*json.load(sys.stdin)), sys.stdout)
