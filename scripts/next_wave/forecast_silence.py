"""Read a scoped owner pipeline export and a separately verified contact ledger."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from forecast_io import SHANGHAI, Parser, day, ensure, identifier, instant, load, run
from handoff_audit import Contacts, _skip

# Operating assumptions in elapsed hours, not a measured customer SLA.
DEFAULTS = {
    "lead": 48,
    "discovery": 72,
    "qualified": 72,
    "solution": 120,
    "proposal": 48,
}


def silence(
    pipeline,
    contacts,
    *,
    space,
    projects,
    captured_at,
    zone="Asia/Shanghai",
    thresholds=None,
):
    at = instant(captured_at)
    ensure(day(pipeline["business_day"]) == at.astimezone(SHANGHAI).date())
    try:
        tz = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise ValueError("zone") from None
    limits = dict(DEFAULTS)
    if thresholds is not None:
        ensure(type(thresholds) is dict and set(thresholds) <= limits.keys())
        for key, value in thresholds.items():
            ensure(type(value) is int and 1 <= value <= 8760)
            limits[key] = value
    items = pipeline["items"]
    ensure(isinstance(items, list) and len(items) <= 10000)
    scope = {identifier(oid) for oid in projects}
    ensure(scope and len(scope) == len(projects))
    ids = [identifier(row["opportunity_id"]) for row in items]
    ensure(len(set(ids)) == len(ids) and set(ids) == scope)
    audit = Contacts.model_validate(contacts)
    ensure(str(audit.space_id) == identifier(space))
    ensure(all(str(row.opportunity_id) in scope for row in audit.rows + audit.plans))
    skipped = Counter()
    seen = {}
    latest = {}
    revoked = {row.sha256 for row in audit.rows if row.state == "revoked"}
    for row in audit.rows:
        reason = (
            "revoked"
            if row.sha256 in revoked
            else _skip(row, datetime.min.replace(tzinfo=UTC), at)
        )
        if reason:
            skipped[reason] += 1
            continue
        if row.sha256 in seen:
            ensure(seen[row.sha256] == row)
            skipped["duplicate"] += 1
            continue
        seen[row.sha256] = row
        oid = str(row.opportunity_id)
        occurred = row.confirmed_at.astimezone(UTC)
        if oid not in latest or occurred > latest[oid]:
            latest[oid] = occurred
    output = []
    counts = Counter()
    for n, row in enumerate(items, 1):
        stage = row["stage"]
        ensure(stage in (*limits, "won", "lost"))
        last = latest.get(row["opportunity_id"])
        due = elapsed = None
        if stage in ("won", "lost"):
            state = "closed"
        elif last is None:
            state = "no_verified_contact"
        else:
            elapsed = int((at - last).total_seconds())
            due = last + timedelta(hours=limits[stage])
            state = "review_due" if at >= due else "within_window"
        counts[state] += 1
        output.append(
            {
                "source_row": n,
                "stage": stage,
                "status": state,
                "elapsed_seconds": elapsed,
                "threshold_hours": limits.get(stage),
                "review_at": due.astimezone(tz).isoformat() if due else None,
            }
        )
    output.sort(
        key=lambda row: (
            {
                "review_due": 0,
                "no_verified_contact": 1,
                "within_window": 2,
                "closed": 3,
            }[row["status"]],
            -(row["elapsed_seconds"] or 0),
        )
    )
    return {
        "mode": "offline_silence",
        "captured_at": at.isoformat(),
        "zone": tz.key,
        "counts": dict(counts),
        "ignored": dict(skipped),
        "items": output,
    }


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    for name in ["pipeline", "contacts", "space", "captured-at"]:
        p.add_argument("--" + name, required=True)
    p.add_argument("--project", action="append", required=True)
    p.add_argument("--zone", default="Asia/Shanghai")
    p.add_argument("--thresholds")
    args = p.parse_args()
    return silence(
        load(args.pipeline),
        load(args.contacts),
        space=args.space,
        projects=args.project,
        captured_at=args.captured_at,
        zone=args.zone,
        thresholds=load(args.thresholds) if args.thresholds else None,
    )


if __name__ == "__main__":
    run(main)
