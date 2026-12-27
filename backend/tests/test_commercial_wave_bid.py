"""Synthetic projects, isolated database, no collector or third-party services."""

import base64
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO

from app.services import commercial_wave_bid as wave
from app.services import commercial_wave_bid_pages as pages
from openpyxl import load_workbook
from test_commercial_r12_bid import split_and_review, workflow  # noqa: F401
from test_commercial_response_collaboration import Joint
from test_commercial_v3_volumes import channel, desk, pdf, reader, team  # noqa: F401
from test_commercial_v3_volumes_access import member, policy


def request(req, base, data=None, role="admin", status=200):
    res = req(role, "POST", base + "/review-lab/bid", data or {})
    assert res.status_code == status, res.text[:300]
    if status != 200:
        return res
    assert "no-store" in res.headers["Cache-Control"]
    payload = res.json()
    assert payload["manual_review"] and not payload["write_allowed"]
    return payload


def audit(client, *args, **kwargs):
    return request(
        client.desk.req, client.desk.url.removesuffix("/bidroom"), *args, **kwargs
    )


def sheet(**updates):
    row = {
        "id": "A-1",
        "currency": "CNY",
        "quantity": "3",
        "unit_price": "10.0017",
        "subtotal": "30.01",
        "tax_base": "30.01",
        "tax_rate_pct": "10",
        "tax_included": False,
    }
    return {
        "schema": "quote-check-1",
        "currency": "CNY",
        "rounding": "half_up",
        "rows": [{**row, **updates}],
    }


def test_authenticated_scan_and_stale_quote(reader):  # noqa: F811
    assert audit(reader)["result"] == {"books": [], "volumes": []}
    reader.new(
        "Table B | TECH-7 | Provide onsite training continued on next page",
        "Table B | TECH-7 | continued from previous page in the support period",
    )
    view = audit(reader)
    vol = view["result"]["volumes"][0]
    line = vol["continuations"][0]
    assert line["status"] == "candidate"
    assert [p["page"] for p in line["trace"]] == [1, 2]
    assert [p["ref"] for p in line["trace"]] == [r["ref"] for r in reader.rows]
    assert "onsite training in the support period" in line["joined"]
    body = {
        "action": "quote",
        "stamp": view["stamp"],
        "lot": "A",
        "quote_sheet": sheet(),
    }
    answer = audit(reader, body)
    assert answer["result"]["totals"] == {
        "net": "30.01",
        "tax": "3.00",
        "gross": "33.01",
    }
    diff = audit(reader, {**body, "quote_sheet": sheet(subtotal="30.00")})
    assert diff["result"]["rows"][0]["subtotal_delta_minor"] == "-1"
    tax = audit(reader, {**body, "quote_sheet": sheet(tax_base=None)})
    assert "totals" not in tax["result"] and tax["result"]["rows"][0]["issues"] == [
        "tax_base_required"
    ]
    assert reader.read()["revision"] == reader.data["revision"]
    audit(reader, {**body, "lot": "hidden"}, status=403)
    audit(reader, {**body, "stamp": "0" * 64}, status=409)
    raw = audit(reader, {**body, "invalid": "Confidential"}, status=422)
    assert "Confidential" not in raw.text
    reader.respond()
    audit(reader, body, status=409)


def test_no_hidden_lot_or_cross_actor_cache(reader):  # noqa: F811
    reader.new("Table | TECH-1 | Complete")
    reader.new("Hidden document must include certificate", lot="PrivateLot")
    previous = audit(reader, role="editor")
    policy(reader, member(reader, "A"))
    scoped = audit(reader, role="editor")
    assert "PrivateLot" not in str(scoped) and "Hidden document" not in str(scoped)
    assert [row["lot"] for row in scoped["result"]["volumes"]] == ["A"]
    old = {
        "action": "quote",
        "lot": "A",
        "stamp": previous["stamp"],
        "quote_sheet": sheet(),
    }
    audit(reader, old, role="editor", status=409)
    audit(
        reader,
        {**old, "stamp": scoped["stamp"], "lot": "PrivateLot"},
        role="editor",
        status=403,
    )
    audit(reader, {**old, "stamp": scoped["stamp"]}, status=409)
    response = reader.desk.req(
        "external",
        "POST",
        reader.desk.url.removesuffix("/bidroom") + "/review-lab/bid",
        {},
    )
    assert response.status_code in (403, 404) and "PrivateLot" not in response.text


def test_authorisation_drops_after_initial_read(reader, monkeypatch):  # noqa: F811
    reader.new("Must include certificate")
    original = wave.source
    calls = []

    def changed(*args):
        stamp, *rest = original(*args)
        calls.append(stamp)
        return ("0" * 64 if len(calls) > 1 else stamp, *rest)

    monkeypatch.setattr(wave, "source", changed)
    res = audit(reader, status=409)
    assert len(calls) == 2 and "certificate" not in res.text


def test_proof_ownership_and_delay(reader):  # noqa: F811
    reader.new("Proof of certificate is required")
    gap = audit(reader)["result"]["volumes"][0]["gaps"][0]
    assert gap["reason"] == "attach" and gap["owner"] == reader.member
    reader.proof("Expires", end="2027-01-15", lots=["A", "B"])
    reader.respond(rule={"kind": "licence"}, proofs=[reader.data["proofs"][0]["id"]])
    assert audit(reader)["result"]["volumes"][0]["gaps"][0]["reason"] == "confirm"
    reader.review()
    first = audit(reader)
    assert first["result"]["volumes"][0]["verified"] == 1
    old = {
        "action": "delay",
        "lot": "A",
        "stamp": first["stamp"],
        "dates": {
            "deadline": "2026-12-02",
            "opening": "2026-12-12",
            "performance": "2027-01-15",
        },
    }
    assert not audit(reader, old)["result"]["tasks"]
    future = audit(
        reader, {**old, "dates": {**old["dates"], "performance": "2027-01-16"}}
    )["result"]
    assert (
        future["tasks"][0]["reason"] == "renew"
        and "performance" in future["tasks"][0]["missing"]
    )
    assert not future["notified"]
    audit(
        reader, {**old, "dates": {**old["dates"], "opening": "2026-12-01"}}, status=422
    )
    reader.new("Additional certificate required for second package", lot="B")
    result = audit(reader)["result"]["volumes"]
    assert [(r["lot"], r["verified"]) for r in result] == [("A", 1), ("B", 0)]


def test_amendment_only_matches_whole_anchors(reader):  # noqa: F811
    reader.new("Table | TECH-7 | Price Q-1 and Q-10", "Table | TECH-70 | Price Q-10")
    rows = pages.track(reader.book, "Reply: TECH-7 and Q-10", ["TECH-7", "Q-1", "Q-10"])
    assert [r["status"] for r in rows] == ["candidate", "manual", "manual"]
    assert [p["page"] for p in rows[0]["positions"]] == [1]
    assert not rows[1]["in_reply"] and len(rows[2]["positions"]) == 2


def choose(j):
    scan = request(j.w["req"], j.base)
    bid_id = j.w["url"].split("/")[-1]
    lot = next(item["lot"] for item in scan["result"]["books"] if item["id"] == bid_id)
    cmd = {"stamp": scan["stamp"], "lot": lot, "bid_id": bid_id}
    result = request(j.w["req"], j.base, {"action": "book", **cmd})["result"]
    return {**cmd, "book_stamp": result["book_stamp"]}, result


def test_native_workbook_paragraph_diff_and_stale_receipt(workflow):  # noqa: F811
    cid = split_and_review(workflow)
    j = Joint(workflow)
    cmd, context = choose(j)
    assert context["questions"] == 1
    source = j.view["sheet"]["sheet"]
    raw = workflow["req"]("admin", "POST", j.url + "/sheet", {"sheet": source}).content

    def answer(text):
        book = load_workbook(BytesIO(raw))
        book.active["C2"] = text
        output = BytesIO()
        book.save(output)
        return base64.b64encode(output.getvalue()).decode()

    pair = {
        "before": answer("Line 1\nPrivate quote"),
        "after": answer("Line 1\nNew terms"),
    }
    post = {**cmd, "action": "compare", "sheets": pair}
    report = request(workflow["req"], j.base, post)
    assert "Private quote" not in str(report)
    assert report["result"]["items"][0]["changes"] == [
        {"before": [2, 1], "after": [2, 1]}
    ]
    denial = request(
        workflow["req"],
        j.base,
        {**post, "sheets": {**pair, "after": answer("=SUM(A1)")}},
        status=422,
    )
    assert "SUM" not in denial.text
    j.send("import_answers", sheet=source, answers={cid: "Reviewed"}, confirm=True)
    request(workflow["req"], j.base, post, status=409)


def test_native_three_volume_reconstruction_and_revocation(team, monkeypatch):  # noqa: F811
    from app.services import commercial_pdf_queue as queue
    from r15_bid_fixture import finalize, offers
    from test_commercial_bid_publication import conversion

    monkeypatch.setattr(
        queue, "render_pdf", lambda word: pdf("Issued body", "Second page")
    )
    w, _ = offers(team, 2)
    receipt = finalize(w)
    formats = ["bid_summary", "bid_technical", "bid_sources"]
    for doc in formats:
        conversion(w, receipt, doc)
    j = Joint(w)
    base = {"files": [receipt["sha256"]], "recipient": "buyer", "reason": "reviewed"}
    item = j.send(
        "propose_release",
        "editor",
        **base,
        formats=formats,
        expires=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
    )
    j.send("approve_release", **{**base, "files": item["release"]["files"]})
    cmd, book = choose(j)
    sections = [s["id"] for s in book["sections"]]
    terms = {"scope": sections[:1], "acceptance": sections[1:], "exclusions": []}
    assert book["formats"] == formats

    def post(action, status=200, **extra):
        return request(
            w["req"], j.base, {"action": action, **cmd, **extra}, status=status
        )

    area = {"left": 0.1, "top": 0.1, "right": 0.3, "bottom": 0.3}
    seal = {"page": 1, "allowed": area, "proposed": area, "protected": [area]}
    layout = {"document": "bid_summary", "seals": [seal, {**seal, "page": 3}]}
    findings = post("seals", layout=layout)["result"]
    assert findings["placements"][0]["issues"] == ["obscured_content"]
    assert "missing_page" in findings["placements"][1]["issues"]
    post("freeze", 422, terms={**terms, "exclusions": sections[:1]})
    frozen = post("freeze", terms=terms)["result"]
    assert "buyer" not in str(frozen)
    post("restore", 409, terms=terms, snapshot="0" * 64)
    report = post("restore", terms=terms, snapshot=frozen["snapshot"])["result"]
    assert report["reproduced"] and len(report["inventory"]) == 7
    package = w["req"](
        "admin",
        "POST",
        j.url + "/package",
        {"recipient": "buyer", "dispatch_revision": j.view["dispatch_revision"]},
    )
    assert sha256(package.content).hexdigest() == report["archive"]
    j.send("revoke_release", **base)
    post("restore", 409, terms=terms, snapshot=frozen["snapshot"])


def test_rounding_and_minimum_currency_unit():
    base = sheet(quantity="1", unit_price="0.025", subtotal="0.03", tax_base="0.03")

    def check(data):
        return wave.quote.review(wave.quote.Quote.model_validate(data))

    report = check(base)
    assert report["totals"] == {"gross": "0.03", "tax": "0.00", "net": "0.03"}
    half = check({**base, "rounding": "half_even"})
    assert half["rows"][0]["subtotal_delta_minor"] == "1" and "totals" not in half
    jpy = {
        **sheet(
            currency="JPY",
            unit_price="100",
            quantity="1",
            subtotal="100",
            tax_base="100",
        ),
        "currency": "JPY",
    }
    assert check(jpy)["totals"]["gross"] == "110"
    kwd = {
        **sheet(
            currency="KWD",
            unit_price="1.005",
            quantity="1",
            subtotal="1.005",
            tax_base="1.005",
        ),
        "currency": "KWD",
    }
    assert check(kwd)["rows"][0]["minor_unit"] == "0.001"
    missing = check(sheet(tax_base=None))
    assert (
        "tax_base_required" in missing["rows"][0]["issues"] and "totals" not in missing
    )
    invalid = check({**base, "declared_total": "0.02"})
    assert invalid["total_delta_minor"] == "-1" and "totals" not in invalid
    gross = sheet(
        quantity="1",
        unit_price="1.01",
        subtotal="1.01",
        tax_base="0.50",
        tax_rate_pct="100",
        tax_included=True,
    )
    assert check({**gross, "inclusive_split": "tax_first"})["totals"]["tax"] == "0.51"
    assert (
        check({**gross, "inclusive_split": "net_first"})["rows"][0]["base_delta_minor"]
        == "-1"
    )
