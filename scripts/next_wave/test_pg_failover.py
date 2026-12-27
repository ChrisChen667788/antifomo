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


def test_fenced_primary_alone_cannot_promote_lagging_standby():
    from types import SimpleNamespace

    from pg_failover import Node, expect_refusal

    class Replica(Node):
        def __init__(self):
            self.log = []

        def reached(self, target):
            self.log.append(target)
            return False

        def scalar(self, statement):
            assert statement == "SELECT pg_is_in_recovery()"
            return True

        def ctl(self, *args):
            pytest.fail("must not call pg_ctl while behind")

    standby = Replica()
    expect_refusal(standby, SimpleNamespace(stopped=True), "0/ABC")
    assert standby.log == ["0/ABC"]


@pytest.mark.parametrize(
    ("status", "body"), [(200, b'{"revision":2,"extra":1}'), (409, b'{"revision":2}')]
)
def test_matching_revision_is_not_enough(status, body):
    from types import SimpleNamespace

    from pg_failover import verify_response

    first = b'{"revision":2}'
    replay = SimpleNamespace(
        content=body, status_code=status, json=lambda: {"revision": 2}
    )
    with pytest.raises(ValueError, match="replay_response_changed"):
        verify_response(first, replay, 2)
