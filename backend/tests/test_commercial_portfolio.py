"""Two contracts with separate ledger balances and a genuine project proposal."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.services import commercial_portfolio_site as site
from test_commercial_v5_org import lab  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


def when(h):
    return (datetime.now(UTC) + timedelta(hours=h)).isoformat()


class Portfolio:
    def __init__(self, l):
        self.l = l
        self.url = "/api/commercial/opportunities/" + l.oid + "/fulfilment/portfolio"
        l.w["issued"]()
        self.ids = l.setup()
        self.latest = self.read()

    def read(self, person="admin", status=200):
        r = self.l.request(person, "GET", self.url)
        assert r.status_code == status, r.text[:300]
        if status == 200:
            assert "no-store" in r.headers["Cache-Control"]
        return r.json()

    def send(self, action, person="admin", status=200, contract="A", **fields):
        p = self.read(person) if person != "admin" else self.latest
        body = {
            "expected_revision": p["revision"],
            "organization": p["organization"],
            "contract": contract,
            "action": action,
            "idempotency_key": uuid4().hex,
            "basis": p["basis"],
            "fields": fields,
        }
        r = self.l.request(person, "POST", self.url, body)
        assert r.status_code == status, (action, r.text[:300])
        if status == 200:
            self.latest = self.read() if person != "admin" else r.json()
        return self.latest

    def open(self, key="A", amount=1000000, status=200):
        self.send(
            "open",
            contract=key,
            lot=key,
            line="System",
            currency="SGD",
            amount=amount,
            signers=["customer", "vendor"],
            end=when(2000),
            notice_days=30,
            original="a" * 64,
            status=status,
        )

    def verify(self):
        self.open()
        self.send(
            "schedule",
            amounts=[300000, 200000, 500001],
            tax=5000,
            retained=20000,
            trigger="Acceptance",
            status=409,
        )
        self.send(
            "schedule",
            amounts=[300000, 200000, 500000],
            tax=5000,
            retained=20000,
            trigger="Acceptance",
        )
        for key, value in {
            "amount": "1000000",
            "schedule": "14 days",
            "clause": "Liability cap",
            "scope": "Two test sites",
        }.items():
            self.send(
                "compare",
                field=key,
                page=1,
                document="a" * 64,
                clause="1.1",
                observed=value,
            )
        self.send(
            "signer", document="a" * 64, signer="vendor", evidence="EV-1", status=409
        )
        for s in ["customer", "vendor"]:
            self.send("signer", document="a" * 64, signer=s, evidence=s)
        self.send("verify", evidence="Doc-44", status=403)
        # A presales identity alone is not authorised to verify contract evidence.
        self.send("verify", "editor", evidence="Doc-44", status=403)
        limited = self.read("editor")
        assert (
            "receipt" not in limited["actions"]
            and not limited["contracts"]["A"]["comparisons"]
        )
        self.l.w["grant"]("editor", "legal")
        self.send("verify", "editor", evidence="Doc-44")

    def partner(self):
        l = self.l
        v = l.send(
            "agreement",
            partner="support",
            name="Support",
            region="GB",
            product="AI",
            until=when(120),
        )
        aid = next(iter(v["agreements"]))
        v = l.send(
            "invite",
            agreement=aid,
            member=self.ids["legal"],
            project=l.oid,
            lot="A",
            process="P",
            region="GB",
            product="AI",
            actions=["read", "claim", "report"],
            until=when(100),
        )
        iid = next(iter(v["invitations"]))
        l.send("claim", "legal", invite=iid)
        l.send("award", invite=iid, explanation="Primary vendor")
        parties = [
            {"agreement": aid, "duty": d, "certificate_until": when(100)}
            for d in ["lead", "sign", "implement", "service"]
        ]
        l.send("consortium", invite=iid, through=when(99), parties=parties)
        v = l.send("dispatch", invite=iid, batch="server", recipient=self.ids["editor"])
        self.latest = self.read()
        return next(iter(v["deliveries"]))


def test_portfolio_contracts_money_and_delays(lab):  # noqa: F811
    h = Portfolio(lab)
    h.read("legal", 403)
    h.verify()
    h.open("B", 500001, 409)
    h.open("B", 500000)
    h.send(
        "receipt",
        "editor",
        currency="SGD",
        phase=1,
        amount=300000,
        receipt="R1",
        status=403,
    )
    h.send("receipt", currency="SGD", phase=1, amount=300000, receipt="R1")
    h.send(
        "receipt",
        currency="SGD",
        phase=1,
        amount=300001,
        receipt="R2",
        reverse="R1",
        status=409,
    )
    h.send("receipt", currency="SGD", phase=1, amount=50000, receipt="R2", reverse="R1")
    h.send("receipt", currency="USD", phase=1, amount=10, receipt="R3", status=409)
    h.send(
        "receipt",
        contract="B",
        currency="SGD",
        phase=1,
        amount=1,
        receipt="R3",
        status=409,
    )
    assert h.latest["contracts"]["A"]["balances"] == [50000, 200000, 500000]
    assert h.latest["contracts"]["B"]["balances"] == []
    for name, depends in [("start", []), ("end", ["start"])]:
        h.send(
            "batch",
            batch=name,
            phase=1,
            owner=h.ids["editor"],
            requires=depends,
            customer="samples",
            requirement="tests",
            due=when(30),
        )
    slot = {
        "batch": "start",
        "member": h.ids["editor"],
        "skill": "sa",
        "start": when(2),
        "end": when(3),
        "share": 60,
    }
    h.send("hold", booking="first", **slot)
    h.send("hold", booking="second", status=409, **slot)
    h.send("booking", booking="first", decision="release")
    h.send("hold", booking="second", **slot)
    h.send("booking", booking="second", decision="confirm")
    h.send("accept", "editor", batch="end", evidence="trial", status=409)
    h.send("accept", "editor", batch="start", evidence="initial trial")
    h.send(
        "dispute",
        batch="end",
        reason="client delay",
        reference="delay",
        responsibility="customer",
        due=when(48),
    )
    h.send(
        "decide", reference="delay", decision="accept", evidence="external", status=403
    )
    h.send(
        "decide", "editor", reference="delay", decision="accept", evidence="external"
    )
    h.send("accept", "editor", batch="end", evidence="trial")
    h.send("close", evidence="incomplete", status=409)
    for phase, amount in enumerate([50000, 200000, 500000], 1):
        h.send(
            "receipt",
            currency="SGD",
            phase=phase,
            amount=amount,
            receipt="Phase" + str(phase),
        )
    h.send("close", evidence="booking in use", status=409)
    h.send("booking", booking="second", decision="release")
    h.send("close", evidence="complete")
    h.send("revoke", evidence="withdrawn")
    assert (
        h.latest["contracts"]["A"]["stale"] and not h.latest["contracts"]["B"]["stale"]
    )


def test_service_handoff_and_retest(lab):  # noqa: F811
    h = Portfolio(lab)
    h.verify()
    for key in ("north", "south"):
        h.send(
            "site",
            site=key,
            start=when(-10),
            end=when(100),
            minutes=60,
            calendar="24x7",
            clause="4.2",
        )
    for index in range(3):
        h.send(
            "ticket",
            site="north" if index < 2 else "south",
            ticket=str(index),
            component="server",
            reason="restart",
            requirements=["power", "network"],
        )
    h.send(
        "handoff",
        tickets=["0", "1", "2"],
        member=h.ids["editor"],
        due=when(2),
        note="check",
    )
    for index in range(3):
        h.send(
            "receive",
            "editor",
            ticket=str(index),
            decision="accept" if index != 2 else "return",
            note="yes",
        )
    h.send("incident", reference="I-1", tickets=["0", "2"], cause="shared reason")
    rows = h.latest["contracts"]["A"]["tickets"]
    assert (
        rows["0"]["owner"] == h.ids["editor"] and rows["2"]["owner"] == h.ids["admin"]
    )
    h.send(
        "partner",
        "editor",
        ticket="1",
        party="external",
        scope="component only",
        due=when(4),
        status=409,
    )
    assignment = h.partner()
    h.send(
        "partner",
        "editor",
        ticket="1",
        party=assignment,
        scope="component only",
        due=when(4),
    )
    h.send("feedback", ticket="1", evidence="response", status=409)
    lab.send("report", "legal", batch=assignment)
    h.send("feedback", ticket="1", evidence="response")
    h.send(
        "wait",
        "editor",
        ticket="0",
        party="internal",
        start=when(1),
        end=when(2),
        follow_up=when(3),
        evidence="ticket",
    )
    h.send("pause", ticket="0", evidence="basis", status=409)
    h.send(
        "wait",
        "editor",
        ticket="0",
        party="customer",
        start=when(1),
        end=when(2),
        follow_up=when(3),
        evidence="ticket",
    )
    h.send("pause", ticket="0", evidence="basis")
    for idx in (1, 2):
        h.send(
            "window",
            site="north",
            component="server",
            member=h.ids["editor"],
            reference="W" + str(idx),
            mode="maintenance",
            start=when(2),
            end=when(5),
            status=200 if idx == 1 else 409,
        )
    test = {
        "ticket": "2",
        "requirement": "power",
        "version": "a" * 64,
        "environment": "lab",
        "evidence": "page 1",
        "observed": "test",
    }
    h.send("trial", result="fail", **test)
    h.send("resolve", ticket="2", evidence="missing coverage", status=409)
    h.send(
        "trial",
        "editor",
        result="pass",
        **{**test, "requirement": "network", "environment": "staging"},
    )
    h.send("trial", result="pass", status=403, **test)
    h.send("trial", "editor", result="pass", **test)
    h.send("resolve", ticket="2", evidence="environment mismatch", status=409)
    h.send("trial", "editor", result="pass", **{**test, "requirement": "network"})
    h.send("resolve", ticket="2", evidence="checked")
    h.send("impact", "editor", ticket="2", evidence="impact")
    assert "north" in h.latest["contracts"]["A"]["service"]["risks"]


def test_metrics_do_not_drop_failures_or_count_idle(lab):  # noqa: F811
    h = Portfolio(lab)
    ref = "Q2"
    h.send(
        "protocol",
        reference=ref,
        period="May",
        metric="time",
        denominator="all",
        exclude="no exclusion",
        direction="lower",
        unit="seconds",
        min_tasks=3,
        population="synthetic",
        target=95,
    )
    h.send("approve_metric", "editor", reference=ref, evidence="manual")
    sample = {
        "reference": ref,
        "task": "a" * 64,
        "role": "sa",
        "difficulty": "basic",
        "configuration": "trial",
        "entry": "new",
        "population": "synthetic",
        "origin": "manual",
        "evidence": "lab",
        "rating": 4,
    }
    for method, outcome in [("native", "independent"), ("local", "timeout")]:
        for start, end, stage in [
            (-4, -2, "active"),
            (-3, -1, "review"),
            (-1, -0.5, "background"),
        ]:
            h.send(
                "measure",
                method=method,
                outcome=outcome,
                start=when(start),
                end=when(end),
                stage=stage,
                **sample,
            )
    h.send(
        "cost",
        reference=ref,
        equipment="laptop",
        amount=101,
        currency="SGD",
        category="hardware",
        native=50,
        local=50,
    )
    h.send("publish", "editor", reference=ref, evidence="review")
    result = h.latest["metrics"]["protocols"][ref]["result"]
    assert result["groups"][0]["seconds"] in (10800, 10801)
    assert (
        result["pairs"]["local"]["failures"] == 1
        and not result["pairs"]["local"]["usable"]
    )
    assert (
        sum(result["costs"].values()) == 101
        and result["roi"] is None
        and result["decision"] == "insufficient"
    )
    h.send(
        "cost",
        reference=ref,
        equipment="late",
        amount=1,
        currency="SGD",
        category="hardware",
        native=50,
        local=50,
        status=409,
    )
    h.send(
        "lesson",
        reference=ref,
        task=sample["task"],
        method="local",
        practice="practice",
        applicability="test",
        until=when(1),
    )
    h.send(
        "review_lesson",
        "editor",
        reference=ref,
        task=sample["task"],
        decision="accept",
        evidence="review",
        status=409,
    )


def test_cross_day_coverage_and_exclusions():
    zero = datetime(2026, 5, 1, 23, 0, tzinfo=UTC)

    def time(v):
        return zero + timedelta(hours=v)

    windows = [(zero, time(6))]
    assert site.subtract(windows, [(time(1), time(3)), (time(2), time(4))]) == [
        (zero, time(1)),
        (time(4), time(6)),
    ]


def test_renewal_uses_eligible_net_collections_only():
    from copy import deepcopy

    import pytest
    from app.services.commercial_portfolio import contract
    from fastapi import HTTPException

    ctx = {
        "who": "reviewer",
        "now": datetime.now(UTC),
        "award": {"amount": "100.00"},
        "award_key": "verified",
    }
    original = {
        "award": "verified",
        "amount": 100,
        "line": "system",
        "currency": "SGD",
        "receipts": {},
        "closed": {"at": when(-2)},
        "verified": {"at": when(-3)},
        "end": when(1),
    }
    successor = {
        **original,
        "end": when(120),
        "schedule": {"amounts": [100]},
        "receipts": {"R1": {"phase": 1, "amount": 80, "reverse": None}},
    }
    successor.pop("closed")
    data = {
        "contracts": {"old1": dict(original), "old2": dict(original), "new": successor}
    }
    claim = {"successor": "new", "currency": "SGD", "amount": 60, "evidence": "deposit"}

    def rejects(modify):
        clone = deepcopy(data)
        modify(clone["contracts"])
        with pytest.raises(HTTPException):
            contract(ctx, clone, "old1", "renew", claim)

    rejects(lambda c: c["old1"].pop("closed"))
    rejects(lambda c: c["new"].update(award="obsolete"))
    rejects(lambda c: c["new"].update(end=when(-1)))
    rejects(lambda c: c["new"].update(renewal={"successor": "old1"}))
    contract(ctx, data, "old1", "renew", claim)
    assert data["contracts"]["old1"]["renewal"]["retained"] == 60
    with pytest.raises(HTTPException):
        contract(ctx, data, "old2", "renew", claim)
    with pytest.raises(HTTPException):
        contract(
            ctx,
            deepcopy(data),
            "new",
            "receipt",
            {
                "phase": 1,
                "currency": "SGD",
                "amount": 21,
                "receipt": "R2",
                "reverse": "R1",
            },
        )
    data["contracts"]["old2"]["line"] = "different"
    contract(ctx, data, "old2", "renew", {**claim, "amount": 20})
    assert data["contracts"]["old2"]["renewal"]["retained"] == 0
    assert data["contracts"]["old2"]["renewal"]["new_product"] == 20


def test_close_and_schedule_rechecks():
    import pytest
    from app.services.commercial_portfolio import contract
    from fastapi import HTTPException

    ctx = {
        "who": "reviewer",
        "now": datetime.now(UTC),
        "award": {"amount": "1.00", "schedule": "14 days"},
        "award_key": "verified",
    }
    c = {
        "award": "verified",
        "amount": 100,
        "line": "system",
        "currency": "SGD",
        "comparisons": {"schedule": {"matches": True}},
        "receipts": {"R1": {"phase": 1, "amount": 100, "reverse": None}},
        "batches": {"1": {"accepted": True}},
        "changes": {},
        "bookings": {},
        "tickets": {"T": {"closed": {"at": when(-1)}}},
    }
    data = {"contracts": {"a": c}}
    contract(
        ctx,
        data,
        "a",
        "schedule",
        {"amounts": [100], "tax": 0, "retained": 0, "trigger": "test"},
    )
    assert "schedule" not in c["comparisons"]
    c["verified"] = {"at": when(-2)}
    with pytest.raises(HTTPException):
        contract(ctx, data, "a", "close", {"evidence": "unreviewed"})
    c["tickets"]["T"]["impact"] = {"by": "other"}
    contract(ctx, data, "a", "close", {"evidence": "reviewed"})
    assert c.get("closed")


def test_segment_totals_keep_waiting_outside_work():
    from app.services.commercial_portfolio_metrics import time_ledger

    def part(start, end, kind):
        return {
            "start": f"2026-01-01T00:00:{start:02d}+00:00",
            "end": f"2026-01-01T00:00:{end:02d}+00:00",
            "stage": kind,
        }

    spans = [
        part(0, 50, "background"),
        part(5, 45, "wait"),
        part(10, 40, "active"),
        part(20, 30, "review"),
        part(25, 35, "rework"),
    ]
    assert time_ledger(spans * 2) == {
        "active": 15,
        "review": 5,
        "rework": 10,
        "wait": 10,
        "background": 10,
    }


def test_partial_cost_or_unbalanced_cases_cannot_authorize_a_decision():
    from app.services.commercial_portfolio_metrics import CATEGORIES, paired

    def run(sec, origin="manual"):
        return {
            "configuration": "test",
            "rating": 4,
            "outcome": "independent",
            "origin": origin,
            "segments": [
                {
                    "stage": "active",
                    "start": "2026-01-01T00:00:00+00:00",
                    "end": f"2026-01-01T00:00:{sec:02d}+00:00",
                }
            ],
        }

    p = {
        "reference": "lab",
        "metric": "time",
        "period": "May",
        "direction": "lower",
        "unit": "seconds",
        "population": "employee",
        "denominator": "all",
        "exclude": "none",
        "target": 90,
        "min_tasks": 3,
        "tasks": {
            str(i): {
                "role": "sales",
                "difficulty": "basic",
                "entry": "new",
                "runs": {"native": run(20), "local": run(15)},
            }
            for i in range(3)
        },
        "costs": {
            k: {
                "category": k,
                "amount": 10,
                "currency": "CNY",
                "split": {"native": 5, "local": 5, "memory": 0},
            }
            for k in CATEGORIES
        },
    }
    result = paired(p)
    assert (
        result["eligible_for_decision"]
        and result["decision"] == "manual_review"
        and not result["automatic_rollout"]
    )
    assert result["pairs"]["local"]["stage_delta_seconds"]["active"] == 15
    assert result["pairs"]["memory"]["exclusion_reasons"] == {"missing_run": 3}
    assert sum(result["cost_by_category"].values()) == sum(result["costs"].values())
    assert not paired(dict(p, population="synthetic"))["eligible_for_decision"]
    assert not paired(dict(p, costs={"hardware": p["costs"]["hardware"]}))[
        "cost_complete"
    ]
    p["tasks"]["1"]["runs"]["local"]["origin"] = "instrumented"
    assert not paired(p)["eligible_for_decision"]
    assert paired(p)["pairs"]["local"]["exclusion_reasons"] == {"origin_mismatch": 1}
