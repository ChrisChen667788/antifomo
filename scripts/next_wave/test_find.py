import json
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from threading import Event
from uuid import uuid4

import pytest
from find import Engine, execute, main
from find_partitions import Partitions


def corpus(*texts):
    target = {"space_id": str(uuid4()), "project_id": str(uuid4())}
    rows = []
    for i, text in enumerate(texts or ("发票\n交付确认", "验收\n平台服务"), 1):
        rows.append(
            {
                "ref": f"{i:064x}",
                "lot": "标包 A",
                "document": f"{i + 500:064x}",
                "text": text,
                "text_digest": sha256(text.encode()).hexdigest(),
                "event": None,
            }
        )
    current = {
        "snapshot": "d" * 64,
        "index_verified": True,
        "can_rebuild": True,
        "entries": rows,
    }
    return {
        "projects": [{**target, "ledger": current}],
        "scope": {**target, "lot": "标包 A", "revision": current["snapshot"]},
        "role": "delivery",
    }


def entries(c):
    return c["projects"][0]["ledger"]["entries"]


def query(c, tree):
    return execute("query", {"corpus": c, "tree": tree})


def address(c, i):
    r = entries(c)[i]
    return {
        **c["scope"],
        "document": r["document"],
        "expected_text": r["text_digest"],
        "ref": r["ref"],
        "schema_version": "af.ref.2",
    }


def test_real_cli_json(tmp_path, monkeypatch):
    path = tmp_path / "in.json"
    path.write_text(json.dumps({"corpus": corpus(), "tree": "交付"}))
    monkeypatch.setattr(sys, "argv", ["find", "query", str(path)])
    result = main()
    assert not result["access_granted"]
    assert len(result["hits"]) == 1
    assert "发票" not in str(result)


def test_book_preview_retains_prior_version():
    c = corpus()
    current = c["dictionary"] = {
        "role": "delivery",
        "version": 3,
        "aliases": {"检查": ["验收"]},
    }
    candidate = {**current, "version": 4, "aliases": {"检查": ["交付确认"]}}
    data = {"corpus": c, "tree": "检查", "candidate": candidate}
    report = execute("compare", data)
    assert report["added"] == [address(c, 0)["ref"]]
    assert report["removed"] == [address(c, 1)["ref"]]
    assert report["rollback"] == current
    for mutation in [
        {"role": "sales"},
        {"version": 3},
        {"aliases": {"A": ["验收"], "Ｂ": ["ａ"]}},
    ]:
        conflict = execute("compare", {**data, "candidate": {**candidate, **mutation}})
        assert conflict["status"] == "conflict" and conflict["retained"] == current


def test_reversible_query_edit_never_moves_scope():
    c = corpus()
    tree = {"all": [{"any": ["发票", "合同"]}, "验收"]}
    base = query(c, tree)
    assert base["status"] == "filter_conflict"
    change = {"path": [1], "expect": "验收", "replace": "交付", "base": base["base"]}
    updated = execute("edit", {"corpus": c, "tree": tree, "change": change})
    assert len(query(c, updated["tree"])["hits"]) == 1
    original = execute(
        "edit", {"corpus": c, "tree": updated["tree"], "change": updated["undo"]}
    )
    assert original["tree"] == tree
    assert original["scope"] == base["scope"]
    for patch in [
        {"path": [-1]},
        {"expect": "错"},
        {"base": "bad"},
        {"path": [True]},
        {"replace": {"lot": "other"}},
    ]:
        with pytest.raises(ValueError):
            execute("edit", {"corpus": c, "tree": tree, "change": {**change, **patch}})
    c["scope"]["lot"] = "other"
    with pytest.raises(ValueError):
        execute("edit", {"corpus": c, "tree": tree, "change": change})


@pytest.mark.parametrize(
    "tree",
    [
        ["x"],
        " ",
        {"all": []},
        {"all": ["x"]},
        {"any": ["x", "a"], "all": []},
        {"any": ["x", 2]},
        {"any": ["x"] * 17},
    ],
)
def test_invalid_query(tree):
    with pytest.raises(ValueError):
        query(corpus(), tree)


def test_money_distinguishes_ceiling_budget_and_actual():
    c = corpus(
        "预算金额：1.02万元 最高限价：9,999元 已签金额：人民币9000元",
        "预算 10200元；限价 9998元；合同签订金额：0.9万元",
        "签约金额 1元/天",
    )
    result = execute("amounts", {"corpus": c})
    assert [x["cny"] for x in result["values"]] == [
        "10200.00",
        "9999.00",
        "9000.00",
        "10200.00",
        "9998.00",
        "9000.00",
    ]
    assert result["conflicts"] == ["ceiling"]
    assert result["values"][4]["address"] == address(c, 1)


def test_paragraph_never_falls_back_to_different_document_and_rechecks_duplicates():
    c = corpus("💡\n许可\n报价")
    anchor = {
        "address": address(c, 0),
        "start": 2,
        "end": 4,
        "paragraph_digest": sha256("许可".encode()).hexdigest(),
    }

    def locate():
        return execute("locate", {"corpus": c, "anchor": anchor})

    assert locate()["status"] == "exact"
    c["scope"]["revision"] = c["projects"][0]["ledger"]["snapshot"] = "f" * 64
    row = entries(c)[0]
    row.update(text="摘要\n许可", text_digest=sha256("摘要\n许可".encode()).hexdigest())
    assert locate()["status"] == "review_rebase"
    assert locate()["start"] == 3
    row.update(text="许可\n许可", text_digest=sha256("许可\n许可".encode()).hexdigest())
    assert locate()["status"] == "ambiguous"
    row.update(document="e" * 64)
    assert locate()["status"] == "unavailable"


def mixed():
    c = corpus("验收", "验交", "回执")
    c["model"] = "local-v1"
    c["features"] = [
        {"address": address(c, 1), "vector": [0.99, 0.01]},
        {"address": address(c, 2), "cues": {"sales": ["预算"], "delivery": ["验收"]}},
    ]
    c["embeddings"] = {"验收": [1, 0]}
    return c


def test_independent_lanes_and_role():
    c = mixed()
    hits = query(c, "验收")["hits"]
    assert [list(h["reasons"]) for h in hits] == [
        ["keyword"],
        ["semantic"],
        ["experience"],
    ]
    assert not query(c, "预算")["hits"]
    c["role"] = "sales"
    assert len(query(c, "验收")["hits"]) == 2
    assert query(c, "预算")["hits"][0]["address"] == address(c, 2)


def test_holdout_keeps_all_channels_and_cuts_at_five():
    c = mixed()
    trial = [{"tree": "验收", "relevant": [address(c, 1)["ref"]]}]
    result = execute("score", {"corpus": c, "holdout": trial})
    assert result["hit_at_5"] == {
        "keyword": 0,
        "semantic": 1,
        "experience": 0,
        "fusion": 1,
    }
    with pytest.raises(ValueError):
        execute("score", {"corpus": c, "holdout": trial + trial})
    c = corpus(*["验收"] * 6)
    result = execute(
        "score",
        {
            "corpus": c,
            "holdout": [{"tree": "验收", "relevant": [address(c, 5)["ref"]]}],
        },
    )
    assert result["hit_at_5"]["fusion"] == 0


@pytest.mark.parametrize(
    "patch",
    [{"vector": [0, 0]}, {"vector": [0.1, 0.9, 0.3]}, {"vector": [1, float("inf")]}],
)
def test_invalid_vectors(patch):
    c = mixed()
    c["features"][0].update(patch)
    with pytest.raises(ValueError):
        query(c, "验收")


def test_foreign_or_revoked_vectors_rejected():
    c = mixed()
    c["features"][0]["address"]["lot"] = "other"
    with pytest.raises(ValueError):
        query(c, "验收")
    c = mixed()
    entries(c)[1]["event"] = {"action": "withdraw"}
    with pytest.raises(ValueError):
        query(c, "验收")


def test_diagnostics_and_no_stale_matches():
    c = corpus()
    assert query(c, "外包")["status"] == "no_match"
    entries(c)[1]["lot"] = "B"
    assert not query(c, "验收")["hits"]
    entries(c)[0]["event"] = {"action": "withdraw"}
    assert not query(c, "发票")["hits"]
    c["projects"][0]["ledger"]["index_verified"] = False
    assert query(c, "验收")["status"] == "index_pending"
    c["scope"]["space_id"] = str(uuid4())
    assert query(c, "验收")["status"] == "unavailable"


@pytest.mark.parametrize("action", ["changed", "duplicate", "revision"])
def test_conflicting_candidates_fail_closed(action):
    c = corpus()
    if action == "changed":
        entries(c)[0]["text"] = "验收"
    elif action == "duplicate":
        entries(c).append(dict(entries(c)[0]))
    else:
        c["scope"]["revision"] = "f" * 64
    assert not query(c, "验收")["hits"]


def test_relax_requires_exact_scope_and_explicit_confirmation():
    c = corpus()
    data = {"corpus": c, "tree": {"all": ["交付", "验收"]}}
    proposal = execute("relax", data)
    assert "hits" not in proposal and "any" in proposal["proposed"]
    confirmed = {**data, "confirm": proposal["confirmation"]}
    assert len(execute("relax", confirmed)["hits"]) == 2
    entries(c)[0]["event"] = {"action": "withdraw"}
    with pytest.raises(ValueError):
        execute("relax", confirmed)


def updated(c):
    revised = deepcopy(c)
    revised["scope"]["revision"] = revised["projects"][0]["ledger"]["snapshot"] = (
        "c" * 64
    )
    entries(revised)[0].update(
        text="新条款", text_digest=sha256("新条款".encode()).hexdigest()
    )
    return revised


def without_revision(c):
    return {k: v for k, v in c["scope"].items() if k != "revision"}


def test_queries_during_rebuild_and_lot_isolation(monkeypatch):
    p = Partitions("delivery")
    a, b = corpus(), corpus()
    revised = updated(a)
    s = p.rebuild(a)
    other = p.rebuild(b)
    entered, release = Event(), Event()
    init = Engine.__init__

    def block(self, export):
        entered.set()
        assert release.wait(timeout=10)
        return init(self, export)

    monkeypatch.setattr(Engine, "__init__", block)
    with ThreadPoolExecutor(max_workers=1) as pool:
        build = pool.submit(p.rebuild, revised, previous=s["revision"])
        try:
            assert entered.wait(timeout=10)
            result = p.query(s, "发票")
            result["hits"][0]["address"]["ref"] = "tampered"
            assert p.query(s, "发票")["hits"][0]["address"] == address(a, 0)
            assert not p.query(s, "新条款")["hits"]
        finally:
            release.set()
        current = build.result(timeout=10)
    assert p.query(s, "发票")["status"] == "unavailable"
    assert p.query(other, "发票")["status"] == "matched"
    assert p.query(current, "新条款")["hits"][0]["address"] == address(revised, 0)
    assert p.sweep() == {"pending": 0, "cleared": 1}
    with pytest.raises(ValueError):
        p.rebuild(a, previous=s["revision"])


def test_revoke_fences_inflight_reader_then_clears_all_copies(monkeypatch):
    p = Partitions("delivery")
    c = corpus()
    s = p.rebuild(c)
    search = Engine.search
    entered, release = Event(), Event()

    def pause(self, *args):
        entered.set()
        assert release.wait(timeout=10)
        return search(self, *args)

    monkeypatch.setattr(Engine, "search", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        q = pool.submit(p.query, s, "发票")
        try:
            assert entered.wait(timeout=10)
            s2 = p.rebuild(updated(c), previous=s["revision"])
            p.revoke(without_revision(c))
            assert p.sweep() == {"pending": 1, "cleared": 1}
            assert not p.query(s2, "新条款")["hits"]
        finally:
            release.set()
        assert q.result(timeout=10) == {
            "access_granted": False,
            "hits": [],
            "status": "unavailable",
        }
    assert p.sweep() == {"pending": 0, "cleared": 1}
    assert p.sweep() == {"pending": 0, "cleared": 0}
    with pytest.raises(ValueError):
        p.rebuild(c)


def test_writer_cannot_restore_revoked_partition(monkeypatch):
    p = Partitions("delivery")
    c = corpus()
    scope = p.rebuild(c)
    init = Engine.__init__

    def revoke(self, export):
        p.revoke(without_revision(c))
        return init(self, export)

    monkeypatch.setattr(Engine, "__init__", revoke)
    with pytest.raises(ValueError):
        p.rebuild(updated(c), previous=scope["revision"])
    assert not p.query(scope, "发票")["hits"]


def test_mismatched_role_and_failed_build_dont_replace_partition():
    p = Partitions("delivery")
    c = corpus()
    scope = p.rebuild(c)
    for change in [{"role": "sales"}, {"model": "bad", "embeddings": {"test": [0, 0]}}]:
        with pytest.raises(ValueError):
            p.rebuild({**c, **change}, previous=scope["revision"])
    assert p.query(scope, "发票")["hits"]


def test_anchor_is_local_only_and_round_trips_code_points():
    c = corpus("🧾\r\n最终ＡＢＣ答复\n其他材料")
    c["dictionary"] = {"role": "delivery", "version": 1, "aliases": {"A类": ["ABC"]}}
    item = query(c, "A类")["hits"][0]
    assert item["anchor"]["start"] == 3 and "最终" not in str(item)
    assert (
        execute("locate", {"corpus": c, "anchor": item["anchor"]})["status"] == "exact"
    )
    assert query(mixed(), "验收")["hits"][1]["anchor"] is None


def test_unconfirmed_terms_and_price_bands_do_not_establish_a_signed_total():
    c = corpus(
        "未签约金额：10,000元，拟签约金额：8000元，签约金额1万元至2万元。签约金额3元 / 天"
    )
    assert execute("amounts", {"corpus": c})["values"] == []


def test_held_ref_duplicate_cannot_be_revived_using_different_document():
    c = corpus()
    rows = entries(c)
    rows[1].update(ref=rows[0]["ref"], event={"action": "withdraw"})
    assert query(c, "发票")["status"] == "unavailable"
