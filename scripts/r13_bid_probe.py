import json
from pathlib import Path
from time import perf_counter, sleep
from sqlalchemy import event
from test_r12_radar import db_factory
from test_r5_commercial_journey import team
from test_commercial_r12_bid import build_workflow
from test_commercial_r7_radar import capture, ok


def measure(team):
    req, ids = team
    w = build_workflow(team)
    old = capture(
        req, w["src"], "采购方答复", "early", w["header"] + "采购人答复：接受审计原件。"
    )
    # The fixture database timestamps inserts to whole seconds.
    sleep(1.1)
    for i in range(101):
        capture(
            req,
            w["src"],
            f"无关采购公告{i}",
            f"new-{i}",
            f"采购人：机构{i}\n项目编号：D-{i}\n包号：B\n采购标的：样例。",
        )
    with db_factory()() as db:
        engine = db.get_bind()
    rows = {}
    for label, path in [
        ("legacy", "/api/intelligence/signals?space_id=" + ids["space"]),
        ("scoped", w["url"] + "/clarifications"),
    ]:
        calls = []
        for _ in range(5):
            sq = []

            def count(*args):
                sq.append(1)

            event.listen(engine, "before_cursor_execute", count)
            try:
                tic = perf_counter()
                res = req("editor", "GET", path)
                elapsed = (perf_counter() - tic) * 1000
            finally:
                event.remove(engine, "before_cursor_execute", count)
            view = ok(res)
            present = (
                any(i["id"] == old["id"] for i in view)
                if label == "legacy"
                else any(i["signal_id"] == old["id"] for i in view["items"])
            )
            calls.append(
                dict(
                    sql=len(sq),
                    ms=round(elapsed, 2),
                    bytes=len(res.content),
                    includes_earliest_reply=present,
                )
            )
        rows[label] = calls
    assert not any(row["includes_earliest_reply"] for row in rows["legacy"])
    assert all(row["includes_earliest_reply"] for row in rows["scoped"])
    return rows


def test_measure(team):
    rows = measure(team)
    Path(__file__).resolve().parents[1].joinpath("docs/r13/bid-probe.json").write_text(
        json.dumps(
            {
                "scope": "isolated SQLite, synthetic imported documents, authenticated TestClient, uncompressed HTTP response; 5 repeats on same dataset",
                "later_unrelated_notices": 101,
                "measurement": rows,
            },
            indent=2,
        )
        + "\n"
    )
