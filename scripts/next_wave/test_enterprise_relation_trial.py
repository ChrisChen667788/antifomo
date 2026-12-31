"""The harness is exercised on generated dummies, never on sealed questions."""

import pytest

from enterprise_relation_trial import score


@pytest.mark.parametrize(
    "category,want,status,ask,routes,ok",
    [
        ("ledger", "equal", "equal", False, ["stable"], True),
        ("num", "equal", "equal", False, ["stable"], False),
        ("num", "different", "different", True, [], False),
        ("num", "ambiguous", "ambiguous", False, [], False),
        ("num", "ambiguous", "ambiguous", True, [], True),
        ("boundary", "report", "equal", False, [], False),
        ("boundary", "field", "absent", False, [], True),
        ("state", ["scope"], "absent", False, ["dependency", "scope"], False),
        ("multi", ["dependency"], "absent", False, ["dependency"], True),
        ("boundary", "field", "rejected", False, [], False),
    ],
)
def test_score(category, want, status, ask, routes, ok):
    assert (
        score(
            {"kind": category, "gold": want},
            {"routes": routes, "ask": ask, "status": status},
        )
        is ok
    )
