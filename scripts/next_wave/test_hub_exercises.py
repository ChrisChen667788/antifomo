"""Both sides of every guided change must be computable and different."""

from copy import deepcopy

import hub_exercises
import pytest
import review_hub


@pytest.fixture(scope="module")
def tasks():
    return review_hub.catalogue()


def test_full_coverage(tasks):
    assert set(tasks) == set(hub_exercises.EXAMPLES)
    assert hub_exercises.exercise("unknown") is None


@pytest.mark.parametrize("key", sorted(hub_exercises.EXAMPLES))
def test_real_difference(tasks, key):
    sample = tasks[key]["sample"]
    trial = deepcopy(sample)
    guide = hub_exercises.exercise(key)
    path = guide["path"]
    target = trial
    for piece in path[:-1]:
        target = target[piece]
    previous = target[path[-1]]
    value = guide["target"]
    assert previous is None or type(previous) is type(value)
    assert previous != value
    target[path[-1]] = value

    def calc(data):
        return review_hub.execute(tasks, review_hub.encode({"key": key, "data": data}))

    before = calc(sample)
    after = calc(trial)
    assert before != after
    assert before == calc(sample)
