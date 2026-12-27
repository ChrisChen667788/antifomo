"""Prepare a read-only kickoff and retest checklist. Nothing is accepted or signed."""

from forecast_io import Parser, load, run
from kickoff_cards import acceptance
from kickoff_network import schedule
from kickoff_plan import Plan, bind, exceptions, readiness
from release_archive import seal


def review(release, raw, *, space, project, lot, expected, previous=None):
    plan = Plan.model_validate(raw)
    terms, anchor = bind(
        release, plan, space=space, project=project, lot=lot, expected=expected
    )
    conditions = readiness(plan, terms)
    extras = exceptions(plan, terms, anchor)
    calendar = schedule(plan, terms)
    handoff, verification = acceptance(plan, terms, anchor, previous)
    blockers = conditions["blockers"].copy()
    if extras["blocked"]:
        blockers.append("resolve_exceptions")
    if calendar["blocked"]:
        blockers.append("repair_schedule")
    if verification["unmapped_acceptance_rows"]:
        blockers.append("design_acceptance")
    return {
        "schema": "af.kickoff.review.1",
        "captured_at": plan.captured_at,
        "kickoff_reviewable": not blockers,
        "blockers": blockers,
        "prerequisites": conditions,
        "exceptions": extras,
        "schedule": calendar,
        "acceptance": verification,
        "handoff": handoff,
        "handoff_digest": seal(handoff),
        "retest_handoff_reviewable": not blockers and not verification["blocked"],
        "automatic_acceptance": False,
        "delivery_allowed": False,
    }


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    commands = p.add_subparsers(dest="mode", required=True)
    real = commands.add_parser("review", allow_abbrev=False)
    for key in ("release", "plan", "space", "project", "lot", "expected"):
        real.add_argument("--" + key, required=True)
    real.add_argument("--previous")
    sample = commands.add_parser("example", allow_abbrev=False)
    sample.add_argument(
        "case",
        choices=(
            "blocked",
            "exception",
            "cycle",
            "failed",
            "corrected",
            "changed",
            "rechecked",
        ),
    )
    sample.add_argument(
        "--part", choices=("release", "plan", "scope", "report"), default="report"
    )
    args = p.parse_args()
    if args.mode == "example":
        from kickoff_demo import example

        release, plan, scope = example(args.case)
        if args.part != "report":
            return {"release": release, "plan": plan, "scope": scope}[args.part]
        return {"synthetic": True, **review(release, plan, **scope)}
    return review(
        load(args.release),
        load(args.plan),
        space=args.space,
        project=args.project,
        lot=args.lot,
        expected=args.expected,
        previous=load(args.previous) if args.previous else None,
    )


if __name__ == "__main__":
    run(main)
