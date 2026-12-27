"""Explicit one-shot, bounded public TED research. Local JSON checkpoints."""

import argparse
import fcntl
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import sleep
from uuid import uuid4

import httpx

if __package__:
    from .regions_report import MAX_REQUESTS, Plan, report
else:
    from regions_report import MAX_REQUESTS, Plan, report

if __name__ == "__main__":
    # No workspace, identity, model, worker or production DB needed.
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services import commercial_ted_search as ted

VERSION = "ted-region-research-1"
MAX_BYTES = 16_000_000


def now():
    return datetime.now(UTC)


def cell(state="pending"):
    return {"state": state, "pages": [], "items": [], "total": None}


def new(plan):
    return {
        "version": VERSION,
        "id": str(uuid4()),
        "paused": False,
        "plan": plan.model_dump(mode="json"),
        "cells": {
            k: cell("skipped" if plan.skipped(k) else "pending")
            for k in plan.cell_keys()
        },
        "attempts": [],
        "next_allowed": None,
    }


def fingerprint(data):
    return sha256(
        json.dumps(
            data, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def save(path, data, create=False):
    raw = json.dumps(
        {"snapshot": data, "checksum": fingerprint(data)}, allow_nan=False
    ).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("checkpoint limit")
    # Same-directory atomic publication. Never replace a user file on creation.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
            if create:
                os.link(tmp, path)
            else:
                os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def load(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("invalid snapshot path")
    doc = json.loads(path.read_bytes())
    data = doc["snapshot"]
    plan = Plan.model_validate(data["plan"])
    if (
        doc["checksum"] != fingerprint(data)
        or data["version"] != VERSION
        or set(data["cells"]) != set(plan.cell_keys())
        or any(
            plan.skipped(k) != (data["cells"][k]["state"] == "skipped")
            for k in plan.cell_keys()
        )
        or len(data["attempts"]) > MAX_REQUESTS
    ):
        raise ValueError("invalid snapshot")
    return plan, data


@contextmanager
def locked(path):
    # Lock the sidecar inode, not the atomically replaced JSON file.
    fd = os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def queued(plan, data):
    cells = data["cells"]
    return sorted(
        (k for k in plan.cell_keys() if cells[k]["state"] in {"pending", "partial"}),
        key=lambda k: len(cells[k]["pages"]),
    )


def command(plan, key, page):
    country, day = key.split("/")
    return ted.Search(
        action="ted_search",
        country=country,
        cpv=plan.cpv,
        since=day,
        until=day,
        limit=plan.limit,
        page=page,
        confirmed=True,
    )


def ingest(target, result, plan):
    if target["total"] is not None and target["total"] != result["total"]:
        raise ted.PageChanged()
    seen = {r["number"] for r in target["items"]}
    fresh = [r for r in result["items"] if r["number"] not in seen]
    duplicates = result["duplicates"] + len(result["items"]) - len(fresh)
    target["items"].extend(fresh)
    target["total"] = result["total"]
    target["pages"].append(
        {
            "page": result["page"],
            "sha256": result["response_sha256"],
            "retrieved": result["retrieved"],
            "duplicates": duplicates,
            "invalid": result["invalid"],
        }
    )
    target.pop("error", None)
    if not result["total"]:
        target["state"] = "empty"
    elif result["short_page"]:
        target["state"] = "short"
    elif result["truncated"]:
        target["state"] = "partial" if result["page"] < plan.pages else "capped"
    elif any(p["invalid"] or p["duplicates"] for p in target["pages"]):
        target["state"] = "check"
    else:
        target["state"] = "complete"


def perform(path, plan, data, key, fetch, clock):
    target = data["cells"][key]
    page = len(target["pages"]) + 1
    if page > plan.pages or len(data["attempts"]) >= MAX_REQUESTS:
        raise ValueError("cap reached")
    request = ted.payload(command(plan, key, page))
    start = clock()
    attempt = {
        "key": key,
        "page": page,
        "at": start.isoformat(),
        "status": "interrupted",
    }
    data["attempts"].append(attempt)
    # Reserve before sending. An interrupt cannot consume the next confirmation
    # or restart an uncertain request in the next ordinary resume.
    target.update(state="failed", error="interrupted")
    data["next_allowed"] = (start + timedelta(seconds=30)).isoformat()
    save(path, data)
    until = None
    try:
        raw = fetch(request)
        ingest(target, ted.replay(command(plan, key, page), raw), plan)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (429, 503):
            until = ted.fts.wait_until(exc.response.headers.get("Retry-After"), clock())
            target.update(state="limited", error="rate_limited")
        else:
            target["error"] = "http"
    except ted.PageChanged:
        target["error"] = "changed"
    except httpx.HTTPError:
        target["error"] = "network"
    except (ValueError, RecursionError):
        target["error"] = "invalid_or_incomplete"
    attempt["status"] = target.get("error", target["state"])
    if "error" not in target:
        attempt["response_sha256"] = target["pages"][-1]["sha256"]
    data["next_allowed"] = (
        until or clock() + timedelta(seconds=ted.COOLDOWN_SECONDS)
    ).isoformat()
    save(path, data)


def run(
    path,
    confirmation,
    requests=1,
    retry=None,
    *,
    resume=False,
    fetch=ted.fetch,
    clock=now,
    pause=sleep,
):
    if type(requests) is not int or not 1 <= requests <= 4:
        raise ValueError("confirm one to four requests")
    with locked(path):
        plan, data = load(path)
        if (
            confirmation != fingerprint(data)
            or len(data["attempts"]) + requests > MAX_REQUESTS
        ):
            raise ValueError("stale confirmation or over budget")
        if retry is not None and (
            not retry
            or requests != 1
            or data["cells"][retry]["state"]
            not in {
                "failed",
                "limited",
                "short",
                "check",
            }
        ):
            raise ValueError("only failed or incomplete day cells can be restarted")
        if data.get("paused"):
            if not resume:
                raise ValueError("batch paused: use resume first")
            data["paused"] = False
            if not queued(plan, data):
                save(path, data)
        for _ in range(requests):
            keys = queued(plan, data)
            if not retry and not keys:
                break
            if data["next_allowed"]:
                wait = (
                    datetime.fromisoformat(data["next_allowed"]) - clock()
                ).total_seconds()
                if wait > ted.COOLDOWN_SECONDS:
                    raise ValueError("inspect next_allowed before retrying")
                if wait > 0:
                    pause(wait)
            if retry:
                data["cells"][retry] = cell()
            key = retry or keys[0]
            perform(path, plan, data, key, fetch, clock)
            if data["cells"][key]["state"] in {"failed", "limited"}:
                break
        return plan, data


def suspend(path):
    with locked(path):
        plan, data = load(path)
        data["paused"] = True
        # Old confirmations stay invalid even if the queue does not change.
        data["pause_id"] = str(uuid4())
        save(path, data)
        return plan, data


def summary(plan, data, include=(), exclude=()):
    queue = queued(plan, data)
    return {
        "plan": data["plan"],
        "paused": data.get("paused", False),
        "endpoint": ted.API,
        "fields": ted.FIELDS,
        "form": "competition",
        "requests_used": len(data["attempts"]),
        "requests_remaining": MAX_REQUESTS - len(data["attempts"]),
        "confirmation": fingerprint(data),
        "next_allowed": data["next_allowed"],
        "queue": [
            {"key": key, "page": len(data["cells"][key]["pages"]) + 1} for key in queue
        ],
        "attempts": data["attempts"],
        **report(plan, data["cells"], include, exclude),
    }


def main(args=None):
    ap = argparse.ArgumentParser(description=__doc__)
    modes = ap.add_subparsers(dest="action", required=True)
    for action in ("plan", "status", "run", "pause", "resume", "retry", "review"):
        mode = modes.add_parser(action)
        mode.add_argument("file", type=Path)
        if action == "plan":
            mode.add_argument("--country", action="append", required=True)
            mode.add_argument("--cpv", required=True)
            mode.add_argument("--start", type=date.fromisoformat, required=True)
            mode.add_argument("--end", type=date.fromisoformat, required=True)
            mode.add_argument(
                "--skip-date", type=date.fromisoformat, action="append", default=[]
            )
            mode.add_argument("--pages", type=int, default=1)
            mode.add_argument("--limit", type=int, default=5)
        if action == "review":
            mode.add_argument("--include", action="append", default=[])
            mode.add_argument("--exclude", action="append", default=[])
        if action in {"run", "resume", "retry"}:
            mode.add_argument(
                "--confirm", required=True, help="full current confirmation from status"
            )
            if action == "retry":
                mode.add_argument("--cell", required=True, help="e.g. FRA/2026-12-21")
            else:
                mode.add_argument(
                    "--requests", type=int, choices=range(1, 5), default=1
                )
    a = ap.parse_args(args)
    try:
        if a.action == "plan":
            plan = Plan(
                countries=a.country,
                skip_dates=a.skip_date,
                cpv=a.cpv,
                start=a.start,
                end=a.end,
                pages=a.pages,
                limit=a.limit,
            )
            data = new(plan)
            save(a.file, data, create=True)
        elif a.action == "pause":
            plan, data = suspend(a.file)
        elif a.action in {"run", "resume", "retry"}:
            plan, data = run(
                a.file,
                a.confirm,
                getattr(a, "requests", 1),
                getattr(a, "cell", None),
                resume=a.action == "resume",
            )
        else:
            plan, data = load(a.file)
        result = summary(
            plan, data, getattr(a, "include", ()), getattr(a, "exclude", ())
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if a.action in {"run", "resume", "retry"} and (
            {"failed", "limited"} & result["cells"].keys()
        ):
            return 2
        return 0
    except KeyboardInterrupt:
        print("Paused. Inspect status before resuming.", file=sys.stderr)
        return 130
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError):
        print(
            "Stopped. Check arguments, checkpoint, request budget, confirmation and next_allowed.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
