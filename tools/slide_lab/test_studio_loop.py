from itertools import permutations

from .studio_loop import rank


def test_sort_order_cannot_shift_preference_baseline():
    for permutation in permutations([(90, 0), (89, 1), (87, -6)]):
        grades = [
            {"quality": q, "preference": p, "rejected": []} for q, p in permutation
        ]
        assert permutation[rank(grades)[0]] == (89, 1)


def test_diversify_only_close_and_safe_contenders():
    from copy import deepcopy

    from .studio_loop import interrupt_repetition

    page = {
        "scene": "focus",
        "selected": 1,
        "protected": False,
        "target": "layers",
        "judge": None,
        "alternatives": [
            {
                "score": 99.3,
                "treatment": "auto",
                "layout": "layers",
                "rejected": [],
                "flags": [],
                "visual": [],
            },
            {"score": 100},
        ],
    }
    trace = [deepcopy(page) for _ in range(3)]
    trace[1]["alternatives"][0]["flags"] = ["weight"]
    assert not list(interrupt_repetition(trace))
    trace[1] = deepcopy(page)
    assert list(interrupt_repetition(trace)) == [1]
    assert trace[1]["selected"] == 0
