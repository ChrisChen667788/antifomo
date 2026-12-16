"""Evidence-bound comparison for customer trials. No authority to publish."""

from typing import Annotated, Literal
from fastapi import HTTPException
from pydantic import Field
from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_verification import COMPARE, conditions

ROLES = ("sales", "sa", "product", "delivery")
Route = Literal["process", "data", "ai"]
Text = Annotated[str, Field(min_length=1, max_length=400, pattern=r"\S")]


class Options(StrictModel):
    preferred: Route
    fallback: Route
    cost_basis: Text
    primary_fen: int = Field(strict=True, ge=0, le=10**13)
    alternative_fen: int = Field(strict=True, ge=0, le=10**13)


def compare(options, data, proposal):
    by_route = {r["route"]: r for r in proposal["routes"]}
    if (
        options.preferred == options.fallback
        or by_route[options.preferred]["decision"] != "selected"
        or by_route[options.fallback]["decision"] == "excluded"
    ):
        raise HTTPException(422, "首选须为提案已采用路线，备选须为另一条未排除的路线")
    rows = data["rows"]
    if not rows or conditions(data)[0]:
        raise HTTPException(409, "先补齐双方同口径实测，均值不能替代峰值")
    facts = {key: rows[0][key].strip() for key in COMPARE}
    matching = [
        m
        for m in proposal["measurements"]
        if (m["metric"].strip(), m["unit"].strip()) == (facts["metric"], facts["unit"])
    ]
    if len(matching) != 1:
        raise HTTPException(409, "验证提案需要唯一的同名同单位指标")
    m = matching[0]
    return dict(
        comparison=facts,
        scope=proposal["data_scale"],
        boundary=proposal["interfaces"],
        methods=[
            dict(route=key, reason=by_route[key]["reason"], cost_fen=amount)
            for key, amount in [
                (options.preferred, options.primary_fen),
                (options.fallback, options.alternative_fen),
            ]
        ],
        cost_basis=options.cost_basis,
        criterion=proposal["acceptance"],
        threshold=m["threshold"],
        direction=m.get("comparison"),
        stop=proposal["rollback"],
        counterexample=data["counterexample"],
        owner_id=proposal["owner_id"],
    )


def project(view):
    """Project only the opinions that survived the reader's ACL and blind round."""
    seen = {op["role"]: op for op in view["opinions"]}
    columns = []
    for role in ROLES:
        op = seen.get(role, {})
        columns.append(
            dict(
                role=role,
                position=op.get("position"),
                judgment=op.get("reason"),
                facts=[
                    e["quote"]
                    for e in op.get("evidence_excerpts", [])
                    if e.get("usable", True) and e.get("quote")
                ],
                counter=op.get("counter_evidence"),
                gap=op.get("gap"),
                action=op.get("next_action"),
            )
        )
    decision = view.get("decision") or {}
    if len(seen) != len(ROLES):
        state = "collect"
    elif decision.get("choice") == "decline":
        state = "stop"
    elif decision.get("choice") != "adopt":
        state = "discuss"
    else:
        state = "check_permissions"
    return dict(
        **view["comparison_plan"],
        roles=columns,
        stage=state,
        launch_authorized=False,
        requires=["sample_authorization", "environment", "acceptor", "budget", "exit"],
    )
