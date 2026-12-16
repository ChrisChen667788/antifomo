"""Reuse the approved trial sequence at the exact point between start and withdrawal."""

from uuid import UUID

import pytest
from fastapi import HTTPException
from test_commercial_pilot import trial  # noqa: F401
from test_commercial_r15_poc_start import (
    test_four_signatures_do_not_grant_sample_use as approved_journey,
)

from app.services import commercial_acceptance_runs as runs
from app.services import commercial_business as business
from app.services.commercial_identity import Principal


def test_acceptance_compares_three_routes_to_customer_permission(trial):  # noqa: F811
    req, ids, sid, second, factory = trial
    checked = []
    actor = Principal(UUID(ids["sa"]), persona="sa")

    def intercept(user, method, url, data=None):
        result = req(user, method, url, data)
        if (
            method == "POST"
            and url.endswith("/measurements")
            and result.status_code == 200
        ):
            with factory() as db:
                oid = UUID(url.split("/opportunities/")[1].split("/")[0])
                opp = business._opportunity(db, actor, oid)
                (proposal,) = runs.options(db, actor, opp)
                assert proposal["sample"] == "样本甲"
                plan = {
                    "poc_id": proposal["id"],
                    "poc_revision": proposal["revision"],
                    "sample_name": "样本甲",
                    "environment": "环境甲",
                    "route": "ai",
                }
                for route in ("process", "data", "ai"):
                    approved = runs.poc_basis(db, actor, opp, {**plan, "route": route})
                    assert (
                        approved["success"] == "响应达标"
                        and approved["start_revision"] == 2
                    )
                for patch in (
                    {"sample_name": "新样本"},
                    {"environment": "新设备"},
                    {"poc_id": None, "poc_revision": None},
                ):
                    with pytest.raises(HTTPException) as error:
                        runs.poc_basis(db, actor, opp, {**plan, **patch})
                    assert error.value.status_code == 409
                checked.append((oid, plan))
        return result

    approved_journey((intercept, ids, sid, second, factory))
    ((oid, plan),) = checked
    with factory() as db:
        opp = business._opportunity(db, actor, oid)
        assert runs.options(db, actor, opp) == []
        with pytest.raises(HTTPException) as error:
            runs.poc_basis(db, actor, opp, plan)
        assert error.value.status_code == 409
