"""Replay one verified detail into a disposable team space using existing commercial HTTP routes."""

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def import_payload(hit, source):
    body = hit.get("source_text")
    title = hit.get("title")
    if (
        hit.get("verified_detail") is not True
        or not isinstance(body, str)
        or not body.strip()
    ):
        raise ValueError("Import requires verified detail with source text")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("An original title is required")
    config = source["config"]
    url = hit["url"]
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.hostname not in config["approved_domains"]
        or source["status"] != "active"
        or config["collection_method"] not in {"authorized_import", "both"}
    ):
        raise ValueError("The registered source does not authorize this detail")
    payload = {
        "title": title,
        "url": url,
        "body": body,
        "authorization_ref": config["authorization_ref"],
    }
    version = sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return {**payload, "idempotency_key": "r10-verified-" + version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample", type=Path, help="Recorded source sampler JSON containing hits"
    )
    parser.add_argument(
        "--receipt", type=Path, help="Save an HTTP readback receipt to this path"
    )
    parser.add_argument(
        "--url", help="Choose an already captured, verified notice from --sample"
    )
    args = parser.parse_args()
    if args.url and not (args.sample or os.getenv("R10_REPLAY_SAMPLE")):
        parser.error("--url requires a real sample receipt")
    env = dict(os.environ)
    for opt, var in (
        (args.sample, "R10_REPLAY_SAMPLE"),
        (args.receipt, "R10_REPLAY_RECEIPT"),
    ):
        if opt or env.get(var):
            env[var] = str(Path(opt or env[var]).resolve())
    if args.url:
        env["R10_REPLAY_URL"] = args.url
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "tests/test_commercial_track_handoff.py::test_verified_team_handoff",
    ]
    return subprocess.call(command, env=env, cwd=ROOT / "backend")


if __name__ == "__main__":
    sys.exit(main())
