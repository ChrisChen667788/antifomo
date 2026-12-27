"""Cross-source plan isolation through the authenticated commercial API."""

from types import SimpleNamespace

import pytest
from app.services import commercial_reference_inventory as inv
from app.services.commercial_reference_preview import get_settings
from app.services.commercial_runtime import digest
from test_commercial_r12_bid import signed, workflow  # noqa: F401
from test_commercial_reference_preview import get, post
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, ok  # noqa: F401
from test_r22_bids import desk  # noqa: F401


@pytest.fixture(autouse=True)
def flag(monkeypatch):
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", True)


def item(n):
    return {
        "source_kind": "synthetic",
        "legacy_key": digest(["row", n]),
        "text_digest": digest(["text", n]),
        "locator_digest": digest(["locator", n]),
        "document_digest": digest(["file", n]),
        "reason": "",
    }


def request(d, source, plan=None, who="admin", **extra):
    url = d.url.replace("/bidroom", "/reference-inventory?source=" + source)
    if plan is None:
        response = d.req(who, "GET", url)
        if response.status_code == 200:
            assert "no-store" in response.headers["cache-control"]
        return response
    return d.req(
        who,
        "POST",
        url,
        dict(plan_id=plan["plan_id"], expected_revision=plan["revision"], **extra),
    )


def verify(d, plan, **fields):
    url = d.url.replace("/bidroom", "/reference-verify")
    body = {
        "expected_revision": plan["revision"],
        "plan_id": plan["plan_id"],
        "source": plan.get("source", "bid"),
        "references": plan.get("references", []),
    }
    return d.req("admin", "POST", url, {**body, **fields})


def test_batches_reject_untrusted_and_cross_source_inputs(desk, monkeypatch):  # noqa: F811
    data = [
        item(1),
        item(2),
        item(3),
        item(3),
        {**item(4), "reason": "missing_proof"},
        {**item(5), "reason": "unknown_private_detail"},
        {**item(6), "text_digest": ""},
    ]
    monkeypatch.setattr(inv, "_collect", lambda *_: data)
    monkeypatch.setattr(inv.marking, "LIMIT", 1)
    a = ok(request(desk, "formal"))
    assert a["eligible"] == 2 and a["blocked"] == 5 and not a["mapped"]
    assert a["reasons"] == {"missing": 2, "unsupported": 1, "conflict": 2}
    assert "private" not in str(a) and "digest" not in str(a)
    assert request(desk, "notice", a).status_code == 409
    assert request(desk, "formal", a, who="editor").status_code == 403
    assert request(desk, "formal", a, page=2).status_code == 422
    assert request(desk, "fake").status_code == 422
    data.reverse()
    b = ok(request(desk, "formal", a))
    assert b["mapped"] == 1 and ok(request(desk, "formal", a)) == b
    c = ok(request(desk, "formal", b))
    assert c["mapped"] == 2 and ok(request(desk, "formal", a)) == c
    assert ok(verify(desk, c)) == {"checked": 2, "write_authorized": False}
    assert verify(desk, c, page=2).status_code == 422
    assert verify(desk, c, references=[]).status_code == 422
    assert verify(desk, c, references=c["references"] * 2).status_code == 409
    assert verify(desk, c, references=["0" * 64] + c["references"]).status_code == 409
    assert verify(desk, b).status_code == 409
    p = ok(request(desk, "notice"))
    assert not p["mapped"]
    q = ok(request(desk, "notice", p))
    assert verify(desk, c, references=q["references"]).status_code == 409
    assert get(desk)["mapped"] == 0
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", False)
    assert verify(desk, c).status_code == 404
    assert request(desk, "notice").status_code == 404


def test_revoke_or_change_midflight_cannot_commit(desk, monkeypatch):  # noqa: F811
    rows = [item(0)]
    monkeypatch.setattr(inv, "_collect", lambda *_: rows)
    plan = ok(request(desk, "notice"))
    calls = iter([rows, [item(0), item(1)]])
    monkeypatch.setattr(inv, "_collect", lambda *_: next(calls))
    assert request(desk, "notice", plan).status_code == 409
    monkeypatch.setattr(inv, "_collect", lambda *_: rows)
    assert ok(request(desk, "notice")) == plan
    mapped = ok(request(desk, "notice", plan))
    rows[0]["document_digest"] = digest("changed")
    assert verify(desk, mapped).status_code == 409
    blocked = ok(request(desk, "notice"))
    assert blocked["reasons"] == {"conflict": 1} and blocked["mapped"] == 0
    assert ok(request(desk, "notice", blocked)) == blocked
    rows[0] = item(0)
    assert ok(request(desk, "notice")) == mapped
    for role in desk.refresh()["roles"]:
        desk.c["staff"]("admin", role, "deny")
    assert verify(desk, mapped).status_code in (403, 404)
    assert request(desk, "notice", mapped).status_code in (403, 404)


def test_bid_reference_becomes_unusable_after_replacement(desk):  # noqa: F811
    desk.edition()
    plan = ok(post(desk, get(desk)))
    refs = [plan["entries"][0]["reference_id"]]
    assert ok(verify(desk, plan, references=refs))["checked"] == 1
    assert verify(desk, plan, references=[1]).status_code == 422
    desk.edition(replace=desk.book["id"], text="only the current edition is available")
    assert verify(desk, plan, references=refs).status_code == 409
    assert verify(desk, get(desk), references=refs).status_code == 409


def test_real_signed_book_and_older_notice_use_distinct_authorised_references(workflow):  # noqa: F811
    w = workflow
    _, receipt = signed(w)
    d = SimpleNamespace(
        url=w["url"].split("/response-book/")[0] + "/bidroom", req=w["req"]
    )
    a = ok(request(d, "notice"))
    b = ok(request(d, "formal"))
    assert a["eligible"] >= 1 and not a["blocked"]
    assert b["eligible"] == 2 and not b["blocked"]
    notice = ok(request(d, "notice", a))
    proof = ok(request(d, "formal", b))
    assert ok(verify(d, proof)) == {"checked": 2, "write_authorized": False}
    assert verify(d, notice, references=proof["references"]).status_code == 409
    assert w["read"]()["receipts"][-1] == receipt
    for p in (notice, proof):
        assert not any(
            k in str(p)
            for k in (
                "隔离测评",
                "内评保密",
                "内部资料",
                "采购人",
                "content_digest",
                "legacy_key",
            )
        )
        assert ok(request(d, p["source"], p)) == p
    from test_commercial_r7_radar import SOURCES

    supplier = w["supplier"]
    ok(
        w["req"](
            "admin",
            "PATCH",
            f"{SOURCES}/{supplier['id']}",
            {
                **supplier["config"],
                "expected_revision": supplier["revision"],
                "access_revoked": True,
            },
        )
    )
    assert verify(d, proof).status_code in (403, 404, 409)
    assert ok(verify(d, notice))["checked"] == len(notice["references"])
