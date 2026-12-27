import itertools

import pytest
from pg_failover import may_promote


@pytest.mark.parametrize("states", itertools.product([True, False, None], repeat=3))
def test_transition_requires_all_fences(states):
    params = dict(zip(("fenced", "caught_up", "in_recovery"), states, strict=True))
    if states == (True, True, True):
        may_promote(**params)
    else:
        with pytest.raises(ValueError, match="unsafe_handoff"):
            may_promote(**params)


@pytest.mark.parametrize("false_positive", [1, "true", "yes", [], object()])
def test_unknown_primary_state_never_counted_as_fenced(false_positive):
    with pytest.raises(ValueError, match="unsafe_handoff"):
        may_promote(fenced=false_positive, caught_up=True, in_recovery=True)
