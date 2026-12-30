"""V9 intake tests use local records. No production tenant or actual procurement submissions."""

import json
from copy import deepcopy
from datetime import timedelta
from urllib.parse import urlencode

import enterprise_sourcing as module
import enterprise_sourcing_fetch as feed
import pytest
from forecast_io import instant, load
from test_enterprise_pursuit import Lab as Base


def approve(send, get):
    """Accept an injected GET/POST transport. Start from an empty project or seeded demo."""
    if not get("admin")["state"]["entries"]:
        send("admin", {"action": "demo"})
    for actor, action in (
        ("editor", "label"),
        ("admin", "approve"),
        ("editor", "replay"),
    ):
        proposal = deepcopy(
            next(
                e["cmd"] for e in get(actor)["examples"] if e["cmd"]["action"] == action
            )
        )
        if "note" in proposal:
            proposal["note"] = "核对原文、采购人及截止时间"
        result = send(actor, proposal)
    return result["result"]["handoff"]


class Lab(Base):
    def get(self, role="admin"):
        c = self.ctx(role)
        s = module.visible(c, self.record)
        return {"state": s, "examples": module.examples(c, s)}

    def send(self, role, cmd):
        result = module.run(self.ctx(role), self.record, cmd)
        return {**self.get(role), "result": result}


def event(n=1, **tender):
    return {
        "id": f"{n:06d}-2030",
        "ocid": "ocds-h6vhtk-123",
        "date": f"2030-05-0{n}T10:00:00+00:00",
        "tag": ["tender"],
        "buyer": {"name": "示范采购机构"},
        "tender": {
            "status": "active",
            "title": "人工智能知识库",
            "description": "提供软件和开发服务",
            "classification": {"scheme": "CPV", "id": "72000000"},
            "tenderPeriod": {"endDate": "2030-06-10T16:00:00+01:00"},
            **tender,
        },
    }


def config(source="UK"):
    return feed.filters(source, "2030-05-01", "2030-05-09", 2)


def raw(rows, more=None):
    p = config()
    url = feed.fts.ENDPOINT + "?" + urlencode(feed.period(p))
    d = {"uri": url, "version": "1.1", "releases": rows}
    if more:
        d["links"] = {"next": url + "&" + urlencode({"cursor": more})}
    return json.dumps(d).encode()


def page(*records):
    return feed.project(config(), 1, raw(records))[0]


def submit(lab, data):
    return lab.send(
        "admin", {"action": "intake", "package": data, "pin": data["seal"]}
    )["result"]


def base():
    l = Lab()
    submit(l, page(event()))
    return l


def first(lab):
    return lab.get()["state"]["entries"][0]


def proposal(lab, action, role="admin"):
    return deepcopy(
        next(
            row["cmd"]
            for row in lab.get(role)["examples"]
            if row["cmd"]["action"] == action
        )
    )


def test_900_topics_and_minimum():
    p = module.policy(
        {**module.DEFAULT, "topics": {"AI": 30, "软件": 5}, "minimum": 35, "cpv": []}
    )
    r = first(base())["row"]
    assert module.rank(p, {**r, "title": "AI support"})["picked"]
    assert module.rank(p, {**r, "title": "Retail support"})["score"] == 5
    with pytest.raises(ValueError):
        module.policy({**p, "topics": {"ＡＩ": 55, "ai": 70}})


def test_901_cpv_prefix_not_double_counted():
    r = first(base())["row"]
    p = module.policy({**module.DEFAULT, "topics": {}, "cpv": ["72", "7200"]})
    assert module.rank(p, r)["score"] == 25
    assert not module.rank(p, {**r, "codes": ["71300000"]})["picked"]


def test_902_territories_and_channels_must_both_match():
    r = first(base())["row"]
    for delta in [{"areas": ["FRA"]}, {"sources": ["TED"]}]:
        assert not module.rank(module.policy({**module.DEFAULT, **delta}), r)["picked"]


def test_903_exclusion_wins():
    p = module.policy({**module.DEFAULT, "exclude": ["软件"]})
    result = module.rank(p, first(base())["row"])
    assert result["blocked"] == ["软件"] and not result["picked"]


def test_904_pause_no_mutation_on_stale_edit():
    l = base()
    cfg = proposal(l, "policy")
    pause = {**cfg, "active": False}
    with pytest.raises(ValueError):
        l.send("editor", pause)
    l.send("admin", pause)
    old = deepcopy(l.record)
    with pytest.raises(ValueError):
        submit(l, page(event(2)))
    with pytest.raises(ValueError):
        l.send("admin", cfg)
    assert l.record == old
    l.send("admin", {**cfg, "version": 2})
    snapshots = l.get()["state"]["policy_history"]
    assert [s["active"] for s in snapshots] == [True, False]
    assert snapshots[0]["profile"] == cfg["profile"]
    assert submit(l, page(event(2)))["revised"] == 1


def test_905_uk_lots_do_not_mix_codes():
    info = event(
        lots=[{"id": "1", "title": "办公"}, {"id": "2", "title": "开发"}],
        items=[
            {"relatedLot": "2", "classification": {"id": "48000000", "scheme": "CPV"}}
        ],
    )
    a, b = page(info)["rows"]
    assert a["codes"] == ["72000000"] and b["codes"] == ["48000000", "72000000"]
    assert a["due"] == "2030-06-10T15:00:00+00:00"
    assert (
        feed.address(a) == "https://www.find-tender.service.gov.uk/Notice/000001-2030"
    )


def test_906_ted_notice_level_deadline_and_total():
    p = config("TED")
    n = {
        "form-type": "competition",
        "publication-number": "31-2030",
        "publication-date": "2030-05-01+01:00",
        "buyer-country": ["FRA"],
        "classification-cpv": ["72222222"],
        "buyer-name": {"fra": ["Acheteur"]},
        "notice-title": {"fra": "Logiciel"},
        "deadline-receipt-tender-date-lot": ["2030-05-21Z"],
        "deadline-receipt-tender-time-lot": ["14:00:00Z"],
    }
    source = {
        "totalNoticeCount": 4,
        "timedOut": False,
        "notices": [
            n,
            {
                **n,
                "publication-number": "32-2030",
                "deadline-receipt-tender-date-lot": ["2030-05-21Z", "2030-05-22Z"],
            },
        ],
    }
    b, next_page, total = feed.project(p, 1, json.dumps(source).encode())
    a, c = b["rows"]
    assert next_page == 2 and total == 4 and a["due"] == "2030-05-21T14:00:00+00:00"
    assert a["whole"] and c["stage"] == "verify"
    with pytest.raises(ValueError):
        feed.project(p, 2, json.dumps(source).encode(), 2, 3)


def test_907_safe_request_target(monkeypatch):
    calls = []
    monkeypatch.setattr(feed.uk, "_fetch", lambda url: calls.append(url))
    feed.acquire(config(), 2, "AB==")
    assert len(calls) == 1 and calls[0].startswith(feed.fts.ENDPOINT + "?")
    with pytest.raises(ValueError):
        feed.acquire(config(), 2, "https://example.org/")
    other = json.loads(raw([event()]))
    other["links"] = {"next": "https://example.org/?cursor=a"}
    with pytest.raises(ValueError):
        feed.project(config(), 1, json.dumps(other).encode())


def test_908_day_window_edges():
    p = feed.filters("UK", "2030-01-31", "2030-03-02", 1)
    assert feed.period(p)["updatedTo"] == "2030-03-02T23:59:59"
    for end in ("2030-03-03", "2030-01-30"):
        with pytest.raises(ValueError):
            feed.filters("UK", "2030-01-31", end, 1)
    assert page({**event(), "date": "2030-05-01T00:05:00+01:00"})["quarantined"] == [1]


def test_909_cursor_not_echoed_by_provider(tmp_path):
    calls = []

    def read(p, i, cursor):
        calls.append((i, cursor))
        return raw([event(i)], "AB==" if i == 1 else None)

    r = feed.pull(config(), tmp_path / "a", 2, reader=read, wait=lambda _: None)
    assert not r["more"] and calls == [(1, None), (2, "AB==")]


def test_910_page_and_bytes_caps(tmp_path):
    with pytest.raises(ValueError):
        feed.pull(config(), tmp_path / "none", 6)
    with pytest.raises(ValueError):
        feed.project(config(), 1, b" " * (feed.fts.PAGE_MAX + 1))
    with pytest.raises(ValueError):
        page(event(), event(), event())
    with pytest.raises(ValueError):
        feed.filters("UK", "2030-05-01", "2030-05-01", 21)


def test_911_interrupted_page_resume(tmp_path):
    path = tmp_path / "grab"
    attempts = []

    def read(p, i, cursor):
        attempts.append(i)
        if attempts == [1, 2]:
            raise TimeoutError()
        return raw([event(i)], "abcd" if i == 1 else None)

    with pytest.raises(TimeoutError):
        feed.pull(config(), path, 2, reader=read, wait=lambda _: None)
    assert not (path / "cursor-02.json").exists()
    feed.pull(config(), path, 2, resume=True, reader=read, wait=lambda _: None)
    assert attempts == [1, 2, 2] and load(path / "page-02.json")["page"] == 2
    (path / "page-01.json").write_text("{}")
    with pytest.raises(ValueError):
        feed.pull(config(), path, 2, resume=True, reader=read)


def test_912_repeat_is_not_a_new_revision():
    l = base()
    before = deepcopy(l.record)
    assert submit(l, page(event()))["replayed"]
    assert before == l.record
    data = page(event(2))
    data["rows"][0]["title"] = "changed"
    with pytest.raises(ValueError):
        submit(l, data)
    assert before == l.record


def test_913_row_level_quarantine():
    data = page(event(), {"id": "n/a"})
    assert data["quarantined"] == [2] and len(data["rows"]) == 1
    assert submit(Lab(), data)["bad"] == [2]


def test_914_same_item_multiple_batches():
    l = base()
    x = event()
    y = {**x, "ocid": "ocds-h6vhtk-other"}
    assert submit(l, page(x, y))["duplicate"] == 1
    assert len(l.record["entries"]) == 2


def test_915_latest_wins_and_same_time_conflict_is_held():
    l = base()
    approve(l.send, l.get)
    change = event(3, title="公开更正说明")
    assert submit(l, page(change))["revised"] == 1
    assert not module.bridge(l.ctx("editor"), l.record)
    assert submit(l, page(event(2)))["historical"] == 1
    assert first(l)["row"]["title"] == "公开更正说明"
    assert submit(l, page(event(3, title="同日更正")))["ambiguous"] == 1
    assert first(l)["status"]


def test_916_process_cancellation_covers_all_lots():
    l = Lab()
    submit(l, page(event(lots=[{"id": "1"}, {"id": "2"}])))
    ref = approve(l.send, l.get)
    submit(l, page({**event(2, status="cancelled"), "tag": ["tenderCancellation"]}))
    assert all(x["status"] for x in l.get()["state"]["entries"])
    assert not module.bridge(l.ctx("editor"), l.record, ref["id"])


def test_917_quote_does_not_match_changed_version():
    l = base()
    r = first(l)
    cmd = {
        "action": "trace",
        "quote": "软件",
        "start": 2,
        "id": r["id"],
        "version": r["version"],
    }
    assert l.send("editor", cmd)["result"]["trace"]["end"] == 4
    with pytest.raises(ValueError):
        l.send("editor", {**cmd, "start": 3})
    submit(l, page(event(2)))
    with pytest.raises(ValueError):
        l.send("editor", cmd)


def test_918_sort_urgent_and_hold_expired():
    l = base()
    submit(
        l,
        page(
            {
                **event(2, tenderPeriod={"endDate": "2030-05-11T00:00:00Z"}),
                "ocid": "ocds-h6vhtk-priority",
            }
        ),
    )
    assert first(l)["row"]["process"].endswith("priority")
    l.now += timedelta(days=1)
    assert not first(l)["row"]["process"].endswith("priority")


def mark_pair(l):
    l.send("admin", {"action": "demo"})
    cmds = [
        v["cmd"] for v in l.get("editor")["examples"] if v["cmd"]["action"] == "label"
    ]
    for cmd, accept in zip(cmds, [False, True], strict=True):
        l.send("editor", {**cmd, "accept": accept, "note": "核实原文"})


def test_919_human_override_can_promote_excluded_item():
    l = Lab()
    mark_pair(l)
    prop = proposal(l, "approve")
    approved = l.send("admin", {**prop, "note": "核准补选"})["result"]["handoff"]
    assert approved["notice"]["lot"] == "B" and not first(l)["mark"]["accept"]


def test_920_confusion_and_sampling():
    l = Lab()
    l.send("admin", {"action": "demo"})
    assert (
        len(l.send("editor", {"action": "sample", "size": 10})["result"]["sample"]) == 2
    )
    assert l.send("editor", proposal(l, "quality"))["result"]["recall"] is None
    l = Lab()
    mark_pair(l)
    summary = l.send("editor", proposal(l, "quality"))["result"]
    assert (
        summary["fp"] == summary["fn"] == 1
        and summary["recall"] == summary["precision"] == 0
    )


def test_921_cost_not_live_roi():
    l = Lab()
    mark_pair(l)
    cmd = proposal(l, "quality")
    x = l.send("editor", cmd)["result"]
    assert (
        x["estimated"]
        and x["before_seconds"] == 180
        and x["after_seconds"] == 105
        and x["saving_minor"] == 250
    )
    with pytest.raises(ValueError):
        l.send("editor", {**cmd, "skip_seconds": 120})


def test_922_independent_signoff():
    l = base()
    mark = proposal(l, "label")
    l.send("admin", {**mark, "note": "观察"})
    m = first(l)["mark"]
    with pytest.raises(ValueError):
        l.send(
            "admin",
            {
                "action": "approve",
                "id": mark["id"],
                "version": mark["version"],
                "label": m["label"],
                "note": "自身核准",
            },
        )
    assert not module.bridge(l.ctx("admin"), l.record)
    assert approve(l.send, l.get)["stamp"]


def test_923_revoke_and_regrant_no_automatic_reuse():
    l = base()
    p = approve(l.send, l.get)
    l.send("admin", {**proposal(l, "revoke"), "note": "重新核查时间"})
    assert not module.bridge(l.ctx("admin"), l.record, p["id"])
    q = approve(l.send, l.get)
    assert p["stamp"] != q["stamp"]
    l.tickets["editor"] = "regranted"
    assert not module.bridge(l.ctx("admin"), l.record)


def test_924_pursuit_payload_after_deadline_remains_historical():
    l = Lab()
    p = approve(l.send, l.get)
    assert "private-grant" not in json.dumps(l.get())
    assert module.bridge(l.ctx("admin"), l.record, p["id"]) == p
    assert p["notice"]["body"] == module.pursuit._row(l.ctx("admin"))["body"]
    assert not module.bridge({**l.ctx("admin"), "region": "GB"}, l.record)
    l.now = instant(p["notice"]["due"])
    assert module.bridge(l.ctx("admin"), l.record)["expired"]


def test_renew_import_after_admin_replacement_does_not_restore_approval():
    l = base()
    issued = approve(l.send, l.get)
    l.tickets["admin"] = "replacement"
    assert not module.bridge(l.ctx("admin"), l.record)
    with pytest.raises(ValueError):
        l.do("renew", note="新管理员复核", evidence="0" * 64)
    l.do("renew", note="新管理员复核公开页")
    assert not first(l)["mark"] and not module.bridge(l.ctx("admin"), l.record)
    assert approve(l.send, l.get)["stamp"] != issued["stamp"]


def test_cursor_cycle_does_not_poison_resume(tmp_path):
    path = tmp_path / "cursor"

    def loop(p, i, cursor):
        return raw([event(i)], ["a", "b", "a"][i - 1])

    with pytest.raises(ValueError):
        feed.pull(config(), path, 3, reader=loop, wait=lambda _: None)
    assert (path / "cursor-02.json").exists() and not (path / "page-03.json").exists()
    resumed = feed.pull(
        config(),
        path,
        3,
        resume=True,
        reader=lambda *args: raw([event(3)]),
        wait=lambda _: None,
    )
    assert len(resumed["pages"]) == 3 and not resumed["more"]
