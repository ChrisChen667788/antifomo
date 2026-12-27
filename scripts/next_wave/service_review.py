"""Service handoff review and strictly projected local customer export."""

import json
import os
import sys
import tempfile
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
from uuid import UUID

if __package__:
    from .forecast_io import Parser, ensure, instant, load
    from .service_review_clocks import isolated, native
    from .service_review_core import analyse
else:
    from forecast_io import Parser, ensure, instant, load
    from service_review_clocks import isolated, native
    from service_review_core import analyse


def uid(n):
    return str(UUID(int=n))


def demo():
    stamp = "2027-01-11T10:30:00+08:00"

    def event(day, when, action, state, owner, **fields):
        return {
            "at": f"2027-01-{day:02d}T{when}:00+08:00",
            "action": action,
            "state": state,
            "owner_id": uid(owner),
            "actor_id": uid(owner),
            "note": "INTERNAL_ONLY",
            **fields,
        }

    def case(n, events):
        data = {
            "purpose": "service",
            "title": "INTERNAL_ONLY",
            "impact": "Private margin",
            "state": events[-1]["state"],
            "owner_id": events[-1]["owner_id"],
            "calendar": "weekday_9_18",
            "pause_while_waiting": True,
            "sla_minutes": 240,
            "reviews": [],
            "events": events,
            "expansions": [{"value": "CNY 99123.77"}],
            "crm": {"external_id": "PRIVATE-CRM"},
        }
        return {
            "id": uid(n),
            "kind": "service_case",
            "space_id": uid(1),
            "opportunity_id": uid(2),
            "revision": 7,
            "data": data,
            "clocks": native(data, instant(stamp)),
        }

    active = case(
        10,
        [
            event(8, "17:00", "open", "open", 20),
            event(8, "17:30", "wait", "waiting", 20, wait_target="customer"),
            event(11, "09:15", "assign", "waiting", 21, previous_owner_id=uid(20)),
            event(11, "09:30", "resume", "open", 21),
            event(11, "09:30", "wait", "waiting", 21, wait_target="internal"),
            event(11, "10:00", "resume", "open", 21),
        ],
    )
    closed = case(
        11,
        [
            event(11, "09:00", "open", "open", 20),
            event(11, "09:30", "resolve", "verifying", 20),
            event(11, "09:45", "verify", "closed", 20),
        ],
    )
    closed["data"]["reviews"] = [
        {
            "id": uid(80),
            "status": "approved",
            "scope": "team",
            "reviewer_id": uid(45),
            "author_id": uid(20),
            "updated_at": "2027-01-11T10:15:00+08:00",
            "submitted_verification": closed["data"]["events"][-1]["at"],
            "decision": "NEVER EXPORT",
        }
    ]
    roster = [
        {
            "user_id": uid(owner),
            "start": "2027-01-11T09:00:00+08:00",
            "end": "2027-01-11T11:00:00+08:00",
            "online": owner == 23,
        }
        for owner in (21, 22, 23)
    ]
    plan = {
        "schema": "service-review-1",
        "space_id": uid(1),
        "opportunity_id": uid(2),
        "observed_at": stamp,
        "roster": roster,
        "cases": [
            {
                "id": uid(10),
                "revision": 7,
                "complaint": True,
                "backup_id": uid(22),
                "lead_id": uid(23),
            },
            {
                "id": uid(11),
                "revision": 7,
                "complaint": False,
                "release": {"review_id": uid(80), "publish_verified_status": True},
            },
        ],
    }
    return {"items": [active, closed], "next_cursor": None}, plan


def render(dates, kind):
    # No title, note, id, author, free text or unknown fields can enter
    # the artifact, even when an internal note was approved for team reuse.
    ensure(dates and kind in {".html", ".csv"})
    counts = Counter(date.fromisoformat(d).isoformat() for d in dates)
    if kind == ".csv":
        rows = [
            "verified_day_utc,approved_closures",
            *[f"{day},{count}" for day, count in sorted(counts.items())],
        ]
        return ("\r\n".join(rows) + "\r\n").encode()
    rows = "".join(
        f'<tr><th scope="row">{day}</th><td>{n}</td></tr>'
        for day, n in sorted(counts.items())
    )
    return (
        """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>服务回顾 · 已验证关闭</title><style>
body{margin:0 auto;padding:clamp(1rem,6vw,4rem);max-width:50rem;font:1rem/1.65 system-ui;color:#192b41}
h1{font-weight:600;letter-spacing:.01em;font-size:1.75rem}small{color:#315589}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
caption{text-align:left;font-weight:600}td,th{padding:.65rem .3rem;text-align:left;border-bottom:1px solid #dce4ee}
tr>:last-child{text-align:right}tbody th{font-weight:400}tr{break-inside:avoid}
@media print{body{padding:0}thead{display:table-header-group}}
</style></head><body><main><small>Anti-FOMO · SERVICE REVIEW</small>
<h1>服务回顾</h1><p>仅列经复核并获准展示的关闭记录。下表不代表全部服务事件，也不构成验收或续约结论。</p>
<table><caption>已验证关闭</caption><thead><tr><th scope="col">验证日期（UTC）</th><th scope="col">记录数</th></tr></thead>
<tbody>"""
        + rows
        + "</tbody></table></main></body></html>"
    ).encode()


def publish(result, confirmation, path):
    ensure(confirmation and confirmation == result["export_confirmation"])
    payload = render(result["approved_dates_utc"], path.suffix)
    # Exclusive publish: existing reports, symlinks and inputs are never replaced.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
        tmp = Path(target.name)
        try:
            target.write(payload)
            target.flush()
            os.fsync(target.fileno())
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return {
        "sha256": sha256(payload).hexdigest(),
        "bytes": len(payload),
        "format": path.suffix,
    }


def main(args=None):
    ap = Parser(description=__doc__, allow_abbrev=False)
    modes = ap.add_subparsers(dest="action", required=True)
    modes.add_parser("demo")
    modes.add_parser("example").add_argument("part", choices=["queue", "plan"])
    for verb in ("check", "export"):
        cmd = modes.add_parser(verb, allow_abbrev=False)
        cmd.add_argument("--queue", required=True, type=Path)
        cmd.add_argument("--plan", required=True, type=Path)
        if verb == "export":
            cmd.add_argument("--confirm", required=True)
            cmd.add_argument("--output", required=True, type=Path)
    try:
        a = ap.parse_args(args)
        queue, plan = (
            demo() if a.action in {"demo", "example"} else (load(a.queue), load(a.plan))
        )
        if a.action == "example":
            result = queue if a.part == "queue" else plan
        else:
            result = analyse(queue, plan)
            if a.action == "export":
                result = publish(result, a.confirm, a.output)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OSError,
        RecursionError,
        OverflowError,
        RuntimeError,
    ):
        print(
            "Review stopped. Check input scope, events, coverage, approval, confirmation and unused destination.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    isolated()
    sys.exit(main())
