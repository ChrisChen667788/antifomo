"""Create an empty sales team only in the disposable browser database."""

import json
from pathlib import Path

from app.services.commercial_identity import bootstrap_identity
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def create_team(directory: Path) -> None:
    fixture_file = directory / "access.json"
    fixture = json.loads(fixture_file.read_text())
    if not fixture.get("synthetic") or not (directory / "delivery.sqlite").is_file():
        raise ValueError("A synthetic browser fixture is required")
    engine = create_engine(f"sqlite:///{directory / 'delivery.sqlite'}")
    try:
        with Session(engine) as session:
            seller, space = bootstrap_identity(
                session,
                username="workspace-sales",
                password=fixture["password"],
                name="陈宁 · 销售",
                persona="sales",
                space_name="华东商业团队",
            )
            presales, _ = bootstrap_identity(
                session,
                username="workspace-sa",
                password=fixture["password"],
                name="林遥 · 售前",
                persona="sa",
                space_id=space.id,
                role="editor",
            )
            fixture["demo_sales_space"] = str(space.id)
            fixture["demo_members"] = [str(seller.id), str(presales.id)]
            fixture_file.write_text(json.dumps(fixture, ensure_ascii=False))
    finally:
        engine.dispose()
