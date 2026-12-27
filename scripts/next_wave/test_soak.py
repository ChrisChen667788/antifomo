import microbatch
import pytest
import soak


def test_short_and_long_samples_fit_native_budget():
    assert len(soak.sample(0)) == 1
    assert len(soak.sample(1)) > 1
    assert soak.rt.budget(soak.sample(1))["fits"]


@pytest.mark.parametrize("n", [True, 0, -1, 101, 2.0])
def test_no_unbounded_run(n):
    with pytest.raises(ValueError):
        soak.measure(n)


def test_noncompliant_result_kept_separate_from_fallback():
    def invalid(_):
        raise soak.rt.adapter.Unavailable("invalid")

    report = microbatch.evaluate(2, invalid)
    assert report["fallback_lines"] == 8 and not report["model_exact"]
    assert report["with_rules_exact"] > 0 and "Payment" not in str(report)
    assert report["with_rules_exact"] == sum(row["exact"] for row in report["cases"])


def test_timeout_stops_chain():
    def timeout(_):
        raise soak.rt.adapter.Unavailable("timeout")

    with pytest.raises(soak.rt.adapter.Unavailable):
        microbatch.evaluate(4, timeout)


def test_incomplete_response_rejected_before_metrics():
    adapter = soak.rt.adapter
    response = {
        "done": True,
        "done_reason": "stop",
        "model": "local",
        "message": {"content": '{"1":["payment"],"2":[]}'},
    }
    with pytest.raises(adapter.Unavailable):
        adapter._decode(response, "local", soak.rt.clauses.TOPICS, 8)
