from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.services import commercial_bidroom as internal
from app.services.commercial_response_collaboration import commitment_review
from test_commercial_r12_bid import signed, split_and_review, workflow  # noqa: F401
from test_commercial_v3_volumes import Reader
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import ok
from test_r22_bids import STAMP


class Joint:
    def __init__(self, w):
        self.w = w
        self.base = w["url"].split("/response-book/")[0]
        self.url = w["url"] + "/collaboration"
        self.view = self.read()

    def read(self, actor="admin"):
        r = self.w["req"](actor, "GET", self.url)
        assert "no-store" in r.headers["Cache-Control"]
        return ok(r)

    def send(self, action, actor="admin", expected=200, **extra):
        if action in (
            "propose_release",
            "approve_release",
            "register_receipt",
            "match_receipt",
            "handoff",
            "return_handoff",
            "revoke_release",
        ):
            extra.setdefault("dispatch_revision", self.view["dispatch_revision"])
        r = self.w["req"](
            actor,
            "POST",
            self.url,
            {
                "action": action,
                "bid_revision": self.view["bid_revision"],
                "expected_revision": self.view["revision"],
                "idempotency_key": str(uuid4()),
                **extra,
            },
        )
        assert r.status_code == expected, r.text[:450]
        if expected == 200:
            self.view = r.json()
        return r.json()

    def grant(self, actor, role):
        req = self.w["req"]
        url = self.base + "/staffing"
        rev = ok(req("admin", "GET", url))["revision"]
        ok(
            req(
                "admin",
                "POST",
                url,
                {
                    "user_id": self.w["people"][actor],
                    "role": role,
                    "action": "grant",
                    "expected_revision": rev,
                    "idempotency_key": str(uuid4()),
                },
            )
        )


def test_frozen_volumes_selective_adoption_and_undo(workflow, monkeypatch):  # noqa: F811
    w = workflow
    monkeypatch.setattr(internal, "clock", lambda: STAMP)
    cid = split_and_review(w)
    joint = Joint(w)
    joint.grant("admin", "manager")
    d = SimpleNamespace(
        url=joint.base + "/bidroom", req=w["req"], c={"ids": w["people"]}
    )
    r = Reader(d)
    r.new("Staff must train")
    r.respond()
    r.review()
    assert not joint.read()["candidates"]
    r.send("freeze", checksum=r.book["checksum"])
    plan = joint.read()
    assert len(plan["candidates"]) == 1
    row = plan["candidates"][0]
    payload = {
        "plan": plan["plan"],
        "slot": plan["slot"],
        "ref": row["key"],
        "criterion": cid,
        "heading": "培训",
        "wording": "现场培训",
        "checked_for_disclosure": True,
        "expected_revision": plan["revision"],
        "idempotency_key": str(uuid4()),
    }
    joint.send("adopt", expected=409, **dict(payload, slot=plan["slot"] - 1))
    assert len(joint.send("adopt", **payload)["sections"]) == 1
    assert len(joint.send("adopt", **payload)["sections"]) == 1
    assert "现场培训" == w["read"]()["sections"][0]["wording"]
    joint.send("undo_import", ref=row["key"])
    assert not w["read"]()["sections"]
    fresh = joint.read()
    adopted = joint.send(
        "adopt",
        **dict(
            payload,
            plan=fresh["plan"],
            expected_revision=fresh["revision"],
            idempotency_key=str(uuid4()),
        ),
    )
    s = adopted["sections"][0]
    joint.send("edit_section", section=s["id"], version=s["version"], wording="新答复")
    joint.send("undo_import", ref=row["key"], expected=409)
    assert joint.view["candidates"][0]["state"] == "conflict"


def test_two_sections_independent_save_and_comments_block_signing(workflow):  # noqa: F811
    w = workflow
    cid = split_and_review(w)
    for name in ("第一节", "第二节"):
        w["send"]("paragraph", criteria=[cid], heading=name, wording="原文待核查")
    j = Joint(w)
    assert len(j.view["matrix"]) == 1 and len(j.view["matrix"][0]["sections"]) == 2
    rev = j.view["revision"]
    a, b = j.view["sections"]
    j.send(
        "edit_section",
        actor="editor",
        section=a["id"],
        version=a["version"],
        wording="已核实审计",
    )
    j.send(
        "edit_section",
        actor="editor",
        section=b["id"],
        version=b["version"],
        expected_revision=rev,
        wording="通过复测",
    )
    j.send(
        "edit_section",
        actor="editor",
        section=b["id"],
        version=b["version"],
        expected_revision=rev,
        wording="晚到",
        expected=409,
    )
    b = j.view["sections"][1]
    for start in (0, 2):
        j.send(
            "comment",
            actor="editor",
            section=b["id"],
            version=b["version"],
            start=start,
            end=start + 2,
            severity="block",
            reason="要求补件",
        )
    first, second = j.view["comments"]
    assert second["quote"] == "复测"
    j.send(
        "resolve", actor="editor", comment=first["id"], reason="自行关闭", expected=403
    )
    j.send("resolve", comment=first["id"], reason="已附证据")
    assert j.view["stops"] == ["unresolved"]
    w["send"](
        "sign", actor="admin", expected_sha256=w["read"]()["sha256"], expected=409
    )
    j.send("resolve", comment=second["id"], reason="已补件")
    assert not j.view["stops"]
    j.send("reopen", comment=first["id"], reason="重核")
    assert j.view["stops"] == ["unresolved"]
    j.send("disclosure", blind=True, forbidden=["审计"], requirement=cid)
    assert a["id"] in j.view["risk_sections"]


def test_partner_answers_stale_scope_and_formulas(workflow):  # noqa: F811
    cid = split_and_review(workflow)
    j = Joint(workflow)
    sheet = j.view["sheet"]
    payload = {"sheet": sheet["sheet"], "answers": {cid: "审核后采纳"}, "confirm": True}
    j.send("import_answers", expected=422, **dict(payload, answers={cid: " =1+2"}))
    j.send(
        "import_answers",
        expected=409,
        **dict(payload, answers={str(uuid4()): "未知项"}),
    )
    j.send("import_answers", **payload)
    assert j.view["sections"][0]["wording"] == "审核后采纳"
    j.send("import_answers", expected=409, **payload)


def test_receipt_distinguishes_registration_matching_and_handoff(workflow):  # noqa: F811
    w = workflow
    cid, receipt = signed(w)
    j = Joint(w)
    kwargs = {"files": [receipt["sha256"]], "recipient": "采购方", "reason": "核对标包"}
    j.send(
        "propose_release",
        "editor",
        expires=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
        **kwargs,
    )
    j.send("approve_release", expected=409, **dict(kwargs, recipient="不同对象"))
    j.send("approve_release", **kwargs)
    now = datetime.now(UTC).isoformat()
    j.send(
        "register_receipt",
        "editor",
        number="R-1",
        submitted=now,
        **dict(kwargs, files=[]),
    )
    j.send("match_receipt", number="R-1", expected=409, **kwargs)
    j.send("register_receipt", "editor", number="R-1", submitted=now, **kwargs)
    j.send("match_receipt", "editor", number="R-1", expected=409, **kwargs)
    j.send("match_receipt", number="R-1", **kwargs)
    j.grant("admin", "manager")
    j.send("return_handoff", criterion=cid, **kwargs)
    j.send("handoff", criterion=cid, **kwargs)
    assert j.view["release"]["items"][cid]["action"] == "handoff"
    j.send("revoke_release", **kwargs)
    assert not j.view["release"]["live"]
    j.send("handoff", criterion=cid, expected=409, **kwargs)


def test_compare_metrics_and_tax_separately():
    terms = commitment_review(
        [
            {"id": "a", "wording": "P95 1秒。平均 2 秒。含税 1 万元"},
            {"id": "b", "wording": "P95 1000ms。未税 8000元"},
        ]
    )
    assert any(
        t["scope"] == "p95"
        and len(t["observations"]) == 2
        and t["status"] == "consistent"
        for t in terms
    )
    assert len(terms) == 4


def test_three_format_pairs_independent_delivery_and_page_limit(team, monkeypatch):  # noqa: F811
    import json
    import os
    import subprocess
    from hashlib import sha256
    from io import BytesIO
    from pathlib import Path
    from zipfile import ZipFile

    from app.services import commercial_pdf_queue as queue
    from r15_bid_fixture import finalize, offers
    from test_bid_documents import pdf
    from test_commercial_bid_publication import conversion, request

    real = os.environ.get("AF_R15_REAL_PDF") == "1"
    if not real:
        monkeypatch.setattr(
            queue, "render_pdf", lambda word: pdf("First page", "Extra page")
        )
    a, _ = offers(team, 6 if real else 2)
    issued = finalize(a, long=real)
    formats = ["bid_summary", "bid_technical", "bid_sources"]
    pages, evidence = [], {}
    for doc in formats:
        cmd, state = conversion(a, issued, doc)
        if not real:
            pages.append(2)
            continue
        raw = request(a, "/issued/pdf", cmd).content
        assert sha256(raw).hexdigest() == state["pdf_sha256"]
        text = subprocess.check_output(["pdftotext", "-", "-"], input=raw).decode()
        leaves = text.removesuffix("\f").split("\f")
        assert all(t.strip() for t in leaves)
        compact = "".join(text.split())
        assert "内部笔记哨兵" not in compact and "独立测评" not in compact
        assert state["manifest"]["business_sha256"] in compact
        for row in state["manifest"]["rows"]:
            assert "".join(row["pin"]["quote"].split()) in compact
            if doc != "bid_sources":
                assert "".join(row["wording"].split()) in compact
        pages.append(len(leaves))
        evidence[doc] = {
            "pages": len(leaves),
            "characters": [len(t.strip()) for t in leaves],
            "clauses": len(state["manifest"]["rows"]),
            "pdf": state["pdf_sha256"],
            "docx": state["docx_sha256"],
        }
    if real:
        assert max(pages) > 1
    j = Joint(a)
    before = a["read"]()["revision"]
    base = {"files": [issued["sha256"]], "reason": "checked", "recipient": "buyer"}
    payload = {
        **base,
        "formats": formats,
        "expires": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    j.send(
        "propose_release", "editor", expected=409, max_pages=sum(pages) - 1, **payload
    )
    result = j.send("propose_release", "editor", max_pages=sum(pages), **payload)
    assert a["read"]()["revision"] == before
    files = result["release"]["files"]
    assert len(files) == 7
    assert [
        f["pages"] for f in result["release"]["manifest"] if f["name"].endswith(".pdf")
    ] == pages

    def fetch(recipient):
        return a["req"](
            "editor",
            "POST",
            j.url + "/package",
            {"recipient": recipient, "dispatch_revision": j.view["dispatch_revision"]},
        )

    assert fetch("buyer").status_code == 409
    j.send("approve_release", expected=409, **dict(base, files=list(reversed(files))))
    j.send("approve_release", **dict(base, files=files))
    assert fetch("wrong").status_code == 409
    res = fetch("buyer")
    assert res.status_code == 200, res.text[:150]
    with ZipFile(BytesIO(res.content)) as z:
        assert len(z.namelist()) == 7
        with ZipFile(BytesIO(z.read("bid_sources.docx"))) as word:
            document = word.read("word/document.xml").decode()
            assert "核查位置目录" in document and "引用答疑" in document
            assert "对应答复" not in document
    j.send("revoke_release", **base)
    assert fetch("buyer").status_code == 409
    if real:
        with ZipFile(BytesIO(res.content)) as z:
            for doc in formats:
                for ext in ("pdf", "docx"):
                    assert (
                        sha256(z.read(doc + "." + ext)).hexdigest()
                        == evidence[doc][ext]
                    )
        if out := os.environ.get("AF_OFFICE_REPORT"):
            Path(out).write_text(
                json.dumps(
                    {
                        "engine": subprocess.check_output(["soffice", "--version"])
                        .decode()
                        .strip(),
                        "volumes": evidence,
                        "max_pages": sum(pages),
                        "files": 7,
                        "rejected_limit": sum(pages) - 1,
                        "revoke": 409,
                    },
                    indent=2,
                )
            )
