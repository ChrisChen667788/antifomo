"""A result chain binds step identity, procedure, expectation, environment and scope."""

from collections import defaultdict

from forecast_io import ensure, instant
from kickoff_plan import unique
from release_archive import seal


def version(anchor, card):
    return seal([anchor, card.model_dump(exclude={"current_proofs"})])


def acceptance(plan, terms, anchor, previous=None):
    captured = instant(plan.captured_at)
    required = {s.section for s in terms.acceptance}
    known = {c.id for c in plan.cards}
    pinned = {}
    if previous is not None:
        receipt = previous["handoff"]
        ensure(
            previous["handoff_digest"] == seal(receipt)
            and receipt["schema"] == "af.retest.1"
        )
        ensure(
            receipt["anchor"] == anchor and instant(receipt["captured_at"]) <= captured
        )
        ensure(type(receipt["cards"]) is list and len(receipt["cards"]) <= 100)
        for item in receipt["cards"]:
            ensure(
                item["key"] not in pinned
                and type(item["attempts"]) is int
                and 0 <= item["attempts"] <= 1000
            )
            pinned[item["key"]] = item
    receipt_rows = []
    missing = required - {c.section for c in plan.cards}
    histories = defaultdict(list)
    proofs = set()
    for record in plan.attempts:
        ensure(record.card in known)
        histories[record.card].append(record)
    cards = []
    for n, card in enumerate(plan.cards, 1):
        ensure(card.section in required)
        target = version(anchor, card)
        ids = [s.id for s in card.steps]
        unique(ids)
        ensure(set(card.current_proofs) <= set(ids))
        unique(list(card.current_proofs.values()))
        latest = {}
        chain = None
        prior_at = None
        changed = False
        history = histories[card.id]
        key = seal([anchor, card.id])
        prior = pinned.pop(key, None)
        again = set()
        if prior:
            length = prior["attempts"]
            ensure(len(history) >= length)
            head = seal(history[length - 1].model_dump()) if length else None
            ensure(head == prior["head"])
            again = set(prior["retest"])

        for seq, attempt in enumerate(history, 1):
            at = instant(attempt.at)
            ensure(at <= captured and (prior_at is None or prior_at < at))
            ensure(attempt.tested_by != attempt.checked_by)
            ensure(attempt.number == seq and attempt.previous == chain)
            unique([result.step for result in attempt.results])
            for r in attempt.results:
                ensure(r.proof not in proofs)
                proofs.add(r.proof)
            chain = seal(attempt.model_dump())
            prior_at = at
            if attempt.version != target:
                latest.clear()
                changed = True
                continue
            ensure(attempt.checked_by == plan.acceptor_id)
            for r in attempt.results:
                ensure(r.step in ids)
                latest[r.step] = (r, seq)
        states = []
        for pos, step in enumerate(ids, 1):
            if step not in latest:
                reason = "version_changed" if changed else "untested"
                source = None
            else:
                result, source = latest[step]
                if result.result == "fail":
                    reason = "failed"
                elif not card.current_proofs.get(step):
                    reason = "proof_missing"
                elif result.proof != card.current_proofs[step]:
                    reason = "proof_changed"
                elif (
                    prior and source <= prior["attempts"] and seal([key, step]) in again
                ):
                    reason = "fresh_run_required"
                elif source < len(history):
                    reason = "carried"
                else:
                    reason = "verified"
            states.append({"step_row": pos, "source_attempt": source, "state": reason})
        pending = [
            r["step_row"] for r in states if r["state"] not in ("verified", "carried")
        ]
        receipt_rows.append(
            {
                "key": key,
                "head": chain,
                "attempts": len(history),
                "retest": [seal([key, ids[i - 1]]) for i in pending],
            }
        )
        cards.append(
            {
                "card_row": n,
                "version": target,
                "steps": states,
                "retest_rows": pending,
                "next_number": len(history) + 1,
                "previous": chain,
                "ready": not pending,
            }
        )
    ensure(not pinned)
    receipt = {
        "schema": "af.retest.1",
        "anchor": anchor,
        "captured_at": plan.captured_at,
        "cards": receipt_rows,
    }
    return receipt, {
        "cards": cards,
        "unmapped_acceptance_rows": [
            i for i, s in enumerate(terms.acceptance, 1) if s.section in missing
        ],
        "blocked": bool(missing or any(not card["ready"] for card in cards)),
    }
