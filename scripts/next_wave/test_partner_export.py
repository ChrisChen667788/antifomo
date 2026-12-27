"""Native organization projection against a migrated and isolated team."""

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

if os.getenv("AF_PARTNER_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from partner import audit, binding, invalid
from partner_example import example
from test_commercial_v5_org import lab, later, office, team  # noqa: F401


def test_native_invite_withdrawal_ends_review(lab):  # noqa: F811
    l = lab
    ids = l.setup()
    v = l.send(
        "agreement",
        partner="reseller",
        name="Example",
        region="GB",
        product="AI",
        until=later(3),
    )
    agreement = next(iter(v["agreements"]))
    view = l.send(
        "invite",
        agreement=agreement,
        member=ids["legal"],
        project=l.oid,
        lot="A",
        process="P1",
        region="GB",
        product="AI",
        actions=["read", "claim", "supply"],
        until=later(2),
    )
    invitation = next(iter(view["invitations"]))
    raw = example()
    now = datetime.now(UTC)
    raw.update(
        space_id=l.ids["space"],
        organization=l.a,
        project=l.oid,
        invite=invitation,
        recipient=ids["legal"],
        issued_at=(now - timedelta(seconds=1)).isoformat(),
        subjects={ids["legal"]: "5" * 64},
        as_of=now.isoformat(),
        view=view,
        inventory=[],
        current_sources=[],
        allowed=[],
        acceptance=None,
        extension=None,
        events=[],
    )
    raw["registry"][0].update(code=l.a, name="North")
    check = binding(raw)
    assert check["decision"] == "unconfirmed"
    raw["acceptance"] = {
        "member": ids["legal"],
        "epoch": view["members"][ids["legal"]]["epoch"],
        "registration": raw["registration"],
        "at": now.isoformat(),
        "binding": check["binding"],
    }
    assert audit(raw, "partner")["candidate_actions"] == ["claim", "read"]
    raw["view"] = l.send("withdraw", invite=invitation)
    assert audit(raw, "partner") == invalid()
    assert not l.read("legal")["invitations"]
