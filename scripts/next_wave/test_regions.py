"""Requests are synthetic. No live provider or app DB required."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from regions import Plan, fingerprint, load, locked, main, new, run, save, summary

DAY = "2026-12-22"
KEY = "FRA/" + DAY


def plan(**params):
    return Plan.model_validate(
        {
            "cpv": "72000000",
            "start": DAY,
            "end": DAY,
            "countries": ["FRA"],
            "pages": 2,
            "limit": 2,
            **params,
        }
    )


def notice(n=1, codes=("72246000",)):
    return {
        "form-type": "competition",
        "publication-number": f"{n}-2026",
        "buyer-country": ["FRA", "DEU"],
        "publication-date": DAY,
        "classification-cpv": list(codes),
        "notice-title": {"eng": "Sample " + str(n)},
    }


def page(*items, total=None):
    return json.dumps(
        {
            "timedOut": False,
            "totalNoticeCount": len(items) if total is None else total,
            "notices": items,
        }
    ).encode()


class Batch:
    def __init__(self, path, **kwargs):
        self.path = path / "test.json"
        self.time = datetime(2027, 1, 1, tzinfo=UTC)
        self.calls = []
        self.pauses = []
        self.initial = new(plan(**kwargs))
        save(self.path, self.initial, create=True)

    def pause(self, s):
        self.pauses.append(s)
        self.time += timedelta(seconds=s)

    def read(self):
        return summary(*load(self.path))

    def execute(self, *responses, retry=None, confirmation=None):
        pending = iter(responses)

        def fake(req):
            self.calls.append(req)
            item = next(pending)
            if isinstance(item, BaseException):
                raise item
            return item

        return summary(
            *run(
                self.path,
                confirmation or self.read()["confirmation"],
                requests=len(responses),
                fetch=fake,
                clock=lambda: self.time,
                pause=self.pause,
                retry=retry,
            )
        )


@pytest.mark.parametrize(
    "params",
    [
        {"countries": []},
        {"countries": ["FRA", "FRA"]},
        {"countries": ["FR"]},
        {"countries": ["FRA", "DEU", "GBR", "ITA", "IRL"]},
        {"cpv": "00000000"},
        {"cpv": "723*"},
        {"cpv": "1234567a"},
        {"start": "2026-12-14"},
        {"end": "2026-12-21"},
        {"countries": ["FRA", "DEU"], "pages": 3, "end": "2026-12-26"},
        {"pages": 0},
        {"pages": 4},
        {"limit": 21},
        {"limit": True},
    ],
)
def test_bad_public_filters_and_limits(params):
    with pytest.raises(ValueError):
        plan(**params)


def test_confirmation_cannot_be_reused_or_extend_batch(tmp_path):
    b = Batch(tmp_path)
    initial = b.read()["confirmation"]
    with pytest.raises(ValueError):
        b.execute(page(), confirmation="wrong")
    with pytest.raises(ValueError):
        b.execute(*([page()] * 5))
    assert not b.calls
    b.execute(page(notice(), notice(2), total=3))
    with pytest.raises(ValueError):
        b.execute(page(), confirmation=initial)
    assert len(b.calls) == 1


def test_pause_resume_breadth_first_with_offline_cross_border_review(tmp_path):
    b = Batch(tmp_path, countries=["FRA", "DEU"])
    first = b.execute(
        page(notice(), notice(2), total=3), page(notice(), notice(3), total=4)
    )
    assert first["cells"] == {"partial": 2}
    assert first["repeated_numbers"] == {"1-2026": [KEY, "DEU/" + DAY]}
    second = b.execute(page(notice(4), total=3), page(notice(5), notice(6), total=4))
    assert second["cells"] == {"complete": 2} and second["distinct_notice_numbers"] == 6
    assert [q["page"] for q in b.calls] == [1, 1, 2, 2]
    assert all("publication-date >= 20261222" in q["query"] for q in b.calls)
    assert b.pauses == [3, 3, 3]
    assert all(
        set(q) == {"fields", "query", "limit", "page", "paginationMode", "scope"}
        for q in b.calls
    )
    assert not b.execute(page())["queue"] and len(b.calls) == 4


def test_failed_day_and_empty_day_are_never_equivalent(tmp_path):
    b = Batch(tmp_path, end="2026-12-24")
    out = b.execute(page(), httpx.ConnectError("secret upstream URL"), page())
    assert out["cells"] == {"empty": 1, "failed": 1, "pending": 1}
    assert "secret" not in b.path.read_text()
    assert len(b.calls) == 2
    assert out["calendar"]["2026-12-23"]["FRA"]["provider_total"] is None
    assert out["calendar"][DAY]["FRA"]["provider_total"] == 0
    assert b.execute(page())["cells"] == {"empty": 2, "failed": 1}
    assert b.execute(page(notice()), retry="FRA/2026-12-23")["cells"] == {
        "empty": 2,
        "check": 1,
    }


@pytest.mark.parametrize(
    "response,state",
    [
        (b"broken", "failed"),
        (b'{"timedOut":true}', "failed"),
        (page(total=4), "failed"),
        (page(notice(), total=3), "short"),
        (page({"bad": True}), "check"),
        (page(notice(), notice()), "check"),
    ],
)
def test_partial_rows_are_not_full_coverage(tmp_path, response, state):
    b = Batch(tmp_path)
    assert b.execute(response)["cells"] == {state: 1}


def test_reordering_drift_and_restarting_day_from_first_page(tmp_path):
    b = Batch(tmp_path)
    out = b.execute(page(notice(), notice(2), total=4), page(notice(3), total=3))
    assert out["cells"] == {"failed": 1} and out["attempts"][-1]["status"] == "changed"
    assert out["distinct_notice_numbers"] == 2
    restarted = b.execute(page(notice(9)), retry=KEY)
    assert b.calls[-1]["page"] == 1 and restarted["distinct_notice_numbers"] == 1
    assert restarted["notices"][0]["number"] == "9-2026"


def test_overlapping_pages_do_not_resolve_as_complete(tmp_path):
    b = Batch(tmp_path)
    out = b.execute(page(notice(), notice(2), total=3), page(notice(2), total=3))
    assert (
        out["cells"] == {"check": 1}
        and out["calendar"][DAY]["FRA"]["duplicate_rows"] == 1
    )


def test_manual_exclusion_wins_with_mixed_lots(tmp_path):
    b = Batch(tmp_path, limit=4)
    b.execute(
        page(
            notice(),
            notice(2, ("72246000", "48180000")),
            notice(3, ("72246000", "72200000")),
            notice(4, ("72246001",)),
        )
    )
    out = summary(*load(b.path), ["72246000"], ["48180000"])
    assert [r["decision"] for r in out["notices"]] == [
        "candidate",
        "excluded",
        "verify_lots",
        "outside_selection",
    ]
    assert out["observed_codes"]["72246000"]["notices"] == 3
    assert len(b.calls) == 1


@pytest.mark.parametrize(
    ("include", "exclude"),
    [(["72246000"], ["72246000"]), (["72009999"], []), ([], ["*"]), (["48180000"], [])],
)
def test_no_fabricated_or_conflicting_codes(tmp_path, include, exclude):
    b = Batch(tmp_path)
    b.execute(page(notice(), notice(2, ("48180000",))))
    with pytest.raises(ValueError):
        summary(*load(b.path), include, exclude)


def test_limits_require_explicit_retry_after_cooldown(tmp_path):
    b = Batch(tmp_path)
    error = httpx.HTTPStatusError(
        "limited",
        request=httpx.Request("POST", "https://example.org"),
        response=httpx.Response(429, headers={"Retry-After": "90"}),
    )
    assert b.execute(error)["cells"] == {"limited": 1}
    with pytest.raises(ValueError):
        b.execute(page(), retry=KEY)
    b.time += timedelta(seconds=91)
    assert b.execute(page(), retry=KEY)["cells"] == {"empty": 1}
    assert len(b.calls) == 2


def test_interrupt_preserves_uncertain_request_and_requires_manual_retry(tmp_path):
    b = Batch(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        b.execute(KeyboardInterrupt())
    assert b.read()["attempts"][0]["status"] == "interrupted"
    b.time += timedelta(seconds=40)
    assert b.execute(page())["cells"] == {"failed": 1}
    assert len(b.calls) == 1
    assert b.execute(page(), retry=KEY)["cells"] == {"empty": 1}


def test_checkpoint_tamper_concurrency_and_no_overwrite(tmp_path):
    b = Batch(tmp_path)
    with pytest.raises(FileExistsError):
        save(b.path, b.initial, create=True)
    with locked(b.path), pytest.raises(BlockingIOError):
        b.execute(page())
    b.path.write_text(b.path.read_text().replace("FRA", "DEU"))
    with pytest.raises(ValueError):
        b.read()
    assert not b.calls


def test_offline_cli_and_total_budget(tmp_path, capsys):
    path = tmp_path / "read.json"
    assert (
        main(
            [
                "plan",
                str(path),
                "--country",
                "FRA",
                "--start",
                DAY,
                "--end",
                DAY,
                "--cpv",
                "72000000",
            ]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["requests_used"] == 0
    assert main(["status", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == first
    _, state = load(path)
    state["attempts"] = [{}] * 32
    save(path, state)
    with pytest.raises(ValueError):
        run(path, fingerprint(state), fetch=lambda q: pytest.fail("over cap"))


def test_explicit_pause_revokes_old_confirmations_and_never_runs_on_its_own(
    tmp_path, capsys
):
    b = Batch(tmp_path)
    old = b.read()["confirmation"]
    assert main(["pause", str(b.path)]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["paused"] and info["confirmation"] != old
    assert info["requests_used"] == 0
    with pytest.raises(ValueError):
        b.execute(page())
    with pytest.raises(ValueError):
        run(b.path, old, resume=True, fetch=lambda req: pytest.fail("stale approval"))
    result = summary(
        *run(b.path, info["confirmation"], resume=True, fetch=lambda req: page())
    )
    assert not result["paused"] and result["cells"] == {"empty": 1}


def test_confirmation_is_specific_to_one_snapshot(tmp_path):
    b = Batch(tmp_path)
    other = new(plan())
    with pytest.raises(ValueError):
        b.execute(page(), confirmation=fingerprint(other))
    assert not b.calls


def test_cap_never_implies_an_empty_or_complete_result(tmp_path):
    b = Batch(tmp_path, pages=1)
    out = b.execute(page(notice(), notice(2), total=15))
    assert out["cells"] == {"capped": 1}
    assert (
        out["attempts"][0]["response_sha256"]
        == out["calendar"][DAY]["FRA"]["pages"][0]["sha256"]
    )
    assert not out["queue"]
    with pytest.raises(ValueError):
        b.execute(page(), retry=KEY)


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        (page(), "empty"),
        (page(notice()), "complete"),
        (page(notice(), notice(2), total=6), "incomplete"),
        (b"not a page", "failed"),
    ],
)
def test_all_countries_must_have_credible_zero_results_to_report_empty_day(
    tmp_path, second, expected
):
    b = Batch(tmp_path, countries=["FRA", "DEU"])
    result = b.execute(page(), second)
    assert result["days"][DAY] == {
        "status": expected,
        "unresolved": ["DEU"] if expected in {"failed", "incomplete"} else [],
    }


def test_days_off_are_not_queried_and_cannot_be_retried(tmp_path):
    b = Batch(tmp_path, skip_dates=[DAY], countries=["FRA", "DEU"], end="2026-12-23")
    status = b.read()
    assert status["days"][DAY] == {"status": "skipped", "unresolved": ["FRA", "DEU"]}
    assert len(status["queue"]) == 2
    out = b.execute(page(), page())
    assert out["days"]["2026-12-23"]["status"] == "empty"
    assert out["days"][DAY]["status"] == "skipped"
    assert all("20261223" in call["query"] for call in b.calls)
    with pytest.raises(ValueError):
        b.execute(page(), retry=KEY)


@pytest.mark.parametrize("skip", [[DAY, DAY], ["2026-11-01"]])
def test_no_unplanned_days_off(skip):
    with pytest.raises(ValueError):
        plan(skip_dates=skip)


def test_expansion_preview_never_invents_taxonomy(tmp_path):
    b = Batch(tmp_path)
    b.execute(page(notice(codes=("72000000", "72246000", "72260000", "48180000"))))
    out = summary(*load(b.path), ["72246000"], ["72260000"])
    assert out["observed_subcode_preview"] == [
        {"code": "72246000", "notices": 1, "selected": True, "excluded": False},
        {"code": "72260000", "notices": 1, "selected": False, "excluded": True},
    ]


def test_cli_skip_days_is_offline(tmp_path, capsys):
    path = tmp_path / "plan.json"
    assert (
        main(
            [
                "plan",
                str(path),
                "--country",
                "FRA",
                "--cpv",
                "72000000",
                "--start",
                DAY,
                "--end",
                DAY,
                "--skip-date",
                DAY,
            ]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["cells"] == {"skipped": 1} and out["queue"] == []
