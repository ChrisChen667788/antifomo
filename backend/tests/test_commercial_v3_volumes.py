"""Isolated projects and synthetic, byte-checked PDF parts only."""

import base64
from hashlib import sha256
from uuid import uuid4

import pytest
from app.schemas import commercial_v3_volumes as commands
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_v3_volumes_proofs as proof
from test_bid_documents import pdf
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, ok  # noqa: F401
from test_r22_bids import desk  # noqa: F401


class Reader:
    def __init__(self, desk):  # noqa: F811
        self.desk = desk
        self.url = desk.url + "/volumes"
        self.member = desk.c["ids"]["editor"]
        self.data = self.read()

    def read(self, actor="admin"):
        result = self.desk.req(actor, "GET", self.url)
        assert "no-store" in result.headers["cache-control"]
        return ok(result)

    @property
    def book(self):
        return self.data["volumes"][-1]

    @property
    def rows(self):
        return self.book["rows"]

    def send(self, action, actor="admin", code=200, **kwargs):
        body = {
            "action": action,
            "expected_revision": self.data["revision"],
            "idempotency_key": uuid4().hex,
            "basis": self.data["basis"],
        }
        if action not in {"evidence", "revoke", "register"}:
            body["volume"] = self.book["id"]
        if action == "position":
            body["position_revision"] = self.read(actor)["position_revision"]
        body.update(kwargs)
        result = self.desk.req(actor, "POST", self.url, body)
        assert result.status_code == code, result.text[:500]
        if code == 200:
            self.data = result.json()
        return result.json()

    def register(self, parts, **kwargs):
        return self.send(
            "register",
            **dict(
                {
                    "lot": "A",
                    "title": "Invitation",
                    "total": max(p["end"] for p in parts),
                    "parts": parts,
                    "bidder": "Direct",
                    "issuer": "OEM",
                    "product": "Rack",
                    "delegated": True,
                    "deadline": "2026-12-01T00:00:00Z",
                    "opening": "2026-12-12T00:00:00Z",
                    "performance": "2027-01-15T00:00:00Z",
                },
                **kwargs,
            ),
        )

    def parse(self, raw, part=1, **kwargs):
        return self.send(
            "parse",
            part=part,
            digest=sha256(raw).hexdigest(),
            content=base64.b64encode(raw).decode(),
            **kwargs,
        )

    def new(self, *lines, **kwargs):
        data = pdf(*lines)
        self.register([part(data, 1, len(lines))], **kwargs)
        self.parse(data)
        self.send("assign", start=1, end=len(lines), owner=self.member)

    def respond(self, index=0, **kwargs):
        ref = self.rows[index]["ref"]
        return self.send(
            "respond", "editor", ref=ref, note="Training on site", **kwargs
        )

    def review(self, index=0, **kwargs):
        return self.send(
            "review",
            ref=self.rows[index]["ref"],
            approve=True,
            reason="Checked against authorised materials",
            **kwargs,
        )

    def proof(self, name, **kwargs):
        return self.send(
            "evidence",
            **dict(
                {
                    "serial": name,
                    "kind": "licence",
                    "issuer": "OEM",
                    "bidder": "Direct",
                    "product": "Rack",
                    "lots": ["A"],
                    "delegate": True,
                    "location": "Ref 4",
                    "digest": sha256(name.encode()).hexdigest(),
                    "start": "2026-11-30",
                    "end": "2028-01-01",
                },
                **kwargs,
            ),
        )


def part(data, start=1, end=1):
    return {
        "start": start,
        "end": end,
        "digest": sha256(data).hexdigest(),
        "name": f"{start}-{end}.pdf",
    }


@pytest.fixture
def reader(desk):  # noqa: F811
    return Reader(desk)


def test_333_334_six_hundred_pages_restart_only_unfinished_parts(reader, monkeypatch):
    raws = [
        pdf(*(f"Section {i} must provide item {j}" for j in range(150)))
        for i in range(4)
    ]
    parts = [part(raw, n * 150 + 1, n * 150 + 150) for n, raw in enumerate(raws)]
    reader.register([parts[0], part(raws[1], 150, 299)], code=422)
    reader.register([part(raws[0], 1, 201)], code=413)
    reader.register([parts[0], parts[1], part(raws[2], 302, 450), parts[3]])
    assert reader.book["manifest_missing"] == [[301, 301]]
    reader.register(list(reversed(parts)), replaces=reader.book["id"])
    calls = []
    real = volumes.documents.inspect_document

    def run(name, content):
        calls.append(name)
        return real(name, content)

    monkeypatch.setattr(volumes.documents, "inspect_document", run)
    reader.parse(raws[0], idempotency_key="first")
    reader.parse(raws[0], idempotency_key="first", expected_revision=2)
    reader.parse(raws[1], 2)
    again = Reader(reader.desk)
    assert again.book["missing"] == [[301, 600]]
    again.parse(raws[0], 1, code=409)
    again.parse(raws[0], 3, code=409)
    again.parse(raws[2], 3)
    # Keep a copy of the isolated input to exercise the whole service pipeline
    # without writing 1,200 historical state snapshots into the database.
    inputs = []
    view = volumes._view

    def observe(*args):
        inputs.append(args)
        return view(*args)

    monkeypatch.setattr(volumes, "_view", observe)
    again.parse(raws[3], 4)
    assert len(calls) == len(set(calls)) == 4
    assert again.book["counts"]["pages"] == 600
    assert [r["page"] for r in again.rows] == list(range(1, 601))
    assert not again.book["ready"]
    assert len({r["ref"] for r in again.rows}) == 600
    assert [p["count"] for p in again.book["parts"]] == [150] * 4
    vol, state, auth, *rest = inputs[-1]
    manager = volumes.ticket(auth, reader.desk.c["ids"]["admin"], ["manager"])
    editor = volumes.ticket(auth, reader.member, volumes.ALL)

    def request():
        return {
            "volume": vol["id"],
            "basis": again.data["basis"],
            "idempotency_key": uuid4().hex,
            "expected_revision": again.data["revision"],
        }

    volumes._assign(
        vol,
        commands.Assign(
            **request(), action="assign", start=1, end=600, owner=reader.member
        ),
        manager,
        auth,
    )
    old = state["volumes"][vol["replaces"]]
    refs = [r["ref"] for r in vol["rows"]]
    for i in range(0, 600, 12):
        volumes._map(
            vol,
            old,
            commands.Map(
                **request(),
                action="map",
                decision="added",
                before=[],
                after=refs[i : i + 12],
                reason="New clauses",
            ),
            manager,
            auth,
        )
    for i, ref in enumerate(refs, 1):
        volumes._line(
            vol,
            state,
            commands.Respond(
                **request(), action="respond", ref=ref, note=f"Response for page {i}"
            ),
            editor,
            auth,
        )
        if i == 600:
            pending = view(vol, state, auth, *rest)
            assert pending["counts"]["reviewed"] == 599 and not pending["ready"]
        volumes._line(
            vol,
            state,
            commands.Review(
                **request(),
                action="review",
                ref=ref,
                approve=True,
                reason="Independent synthetic check",
            ),
            manager,
            auth,
        )
    complete = view(vol, state, auth, *rest)
    assert complete["ready"] and complete["checksum"] and not complete["frozen"]
    assert complete["counts"]["reviewed"] == complete["counts"]["applicable"] == 600
    volumes._assign(
        vol,
        commands.Assign(
            **request(),
            action="assign",
            start=301,
            end=301,
            owner=reader.member,
            arbitration="Border needs review",
        ),
        manager,
        auth,
    )
    changed = view(vol, state, auth, *rest)
    assert changed["counts"]["reviewed"] == 599 and not changed["ready"]
    assert [r["page"] for r in changed["rows"] if r["status"] != "approved"] == [301]


def test_334_bad_pages_retry_limits(reader):
    raw = pdf("One page", None)
    reader.register([part(raw, 1, 2)])
    for attempt in range(1, 4):
        reader.parse(raw)
        assert reader.book["parts"][0]["attempts"] == attempt
        assert not reader.book["ready"] and not reader.rows
    reader.parse(raw, code=429)
    other = pdf("Page count mismatch")
    reader.register([part(other, 1, 2)], replaces=reader.book["id"])
    reader.parse(other)
    assert reader.book["parts"][0]["issue"] == "pages"
    assert reader.book["missing"] == [[1, 2]]


def test_335_336_345_personal_position_and_review(reader):
    reader.new("Staff must train", "Project introduction")
    ref = reader.rows[0]["ref"]
    reader.send("assign", start=1, end=2, owner=reader.member, code=409)
    reader.send(
        "assign",
        start=2,
        end=2,
        owner=reader.desk.c["ids"]["admin"],
        arbitration="Switch owner",
    )
    assert len(reader.book["spans"]) == 2
    reader.send("position", "editor", ref=ref, offset=3)
    assert reader.read("editor")["position"] == {
        "part": 1,
        "volume": reader.book["id"],
        "ref": ref,
        "offset": 3,
    }
    assert reader.read()["position"] is None
    reader.send("position", "editor", ref=None)
    assert not reader.read("editor")["position"]
    reader.send("position", "editor", ref=ref)
    reader.send(
        "scope",
        ref=ref,
        decision="shared",
        source="Page 1",
        reason="Introduction",
        code=409,
    )
    reader.send(
        "scope",
        ref=reader.rows[1]["ref"],
        decision="shared",
        source="Page 2",
        reason="Introduction",
    )
    reader.respond()
    reader.review(actor="editor", code=403)
    reader.review()
    assert reader.book["ready"] and reader.book["counts"]["applicable"] == 1
    reader.send("freeze", checksum="a" * 64, code=409)
    reader.send("freeze", checksum=reader.book["checksum"])
    assert reader.read()["volumes"][0]["frozen"]
    reader.new("1. Staff must train", replaces=reader.book["id"])
    assert not reader.read("editor")["position"]
    assert not reader.book["ready"] and not reader.book["frozen"]
    reader.send("position", "editor", ref=ref, code=409)
    reader.send(
        "map",
        before=[ref],
        after=[reader.rows[0]["ref"]],
        decision="link",
        carry=True,
        reason="Renumber only",
    )
    assert reader.rows[0]["draft"] == "Training on site"
    assert reader.rows[0]["task"] == "number" and reader.rows[0]["status"] == "respond"
    assert "review" not in reader.rows[0]


def test_337_338_344_repeated_moved_split_merge_and_separate_work(reader):
    reader.new(
        "We must train", "We must train", "Offer monthly review", "Report progress"
    )
    a, b, c, d = [row["ref"] for row in reader.rows]
    reader.new(
        "Offer monthly progress review",
        "We must train",
        "Train users",
        "Train staff",
        "Train vendors",
        replaces=reader.book["id"],
    )
    new = [r["ref"] for r in reader.rows]
    suggestion = reader.book["suggestions"][new[1]]
    assert suggestion["count"] == 2 and "moved" in suggestion["candidates"][0]["cues"]
    assert all(row["status"] == "mapping" for row in reader.rows)
    reader.send(
        "map",
        decision="unmatched",
        before=[a],
        after=[new[1]],
        reason="Ambiguous scope",
    )
    reader.respond(1, code=409)
    reader.send(
        "map", decision="link", before=[a], after=[new[1]], reason="Reviewed numbering"
    )
    reader.send(
        "map",
        decision="link",
        before=[c, d],
        after=new[:1],
        reason="Joint progress check",
    )
    reader.send("map", decision="link", before=[b], after=new[2:], reason="Three teams")
    assert not reader.book["counts"]["arbitrations"]
    for n in range(2, 4):
        reader.respond(n)
        reader.review(n)
    assert reader.rows[4]["status"] == "respond" and not reader.book["ready"]
    assert reader.book["counts"]["reviewed"] == 2


def test_339_scope_exclusions_are_per_lot(reader):
    reader.new("We must provide training")
    reader.new("We must provide training", lot="B")
    first, second = reader.data["volumes"]
    assert first["rows"][0]["common"] == ["B"]
    assert second["rows"][0]["status"] == "scope"
    reader.send(
        "scope",
        decision="exclude",
        ref=first["rows"][0]["ref"],
        volume=first["id"],
        reason="Applies to lot B only",
        source="Clause 2",
    )
    assert reader.data["volumes"][0]["counts"]["applicable"] == 0
    assert reader.rows[0]["status"] == "scope" and not reader.book["ready"]
    reader.send(
        "scope",
        decision="include",
        ref=second["rows"][0]["ref"],
        reason="Applies to lot B only",
        source="Clause 2",
    )
    reader.respond()
    reader.review()
    assert reader.book["ready"] and not reader.data["volumes"][0]["ready"]


def test_340_341_345_certificate_scope_dates_and_revocation(reader):
    reader.new("We must provide an authorization certificate")
    reader.respond(code=422)
    reader.proof("Wrong", delegate=False, bidder="Subsidiary", lots=["B"])
    wrong = reader.data["proofs"][-1]["id"]
    rule = {"kind": "licence"}
    reader.respond(rule=rule, proofs=[wrong])
    assert set(reader.rows[0]["check"]["errors"][wrong]) == {
        "delegate",
        "bidder",
        "lot",
    }
    reader.review(code=409)
    reader.proof("Serial", end="2026-12-31")
    old = reader.data["proofs"][-1]["id"]
    reader.proof("Serial", replaces=old, start="2027-01-02", digest="b" * 64)
    late = reader.data["proofs"][-1]["id"]
    assert reader.data["proofs"][-1]["gap_days"] == 1
    reader.respond(rule=rule, proofs=[old, late])
    assert reader.rows[0]["check"]["errors"][old] == ["gap"]
    reader.review(code=409)
    reader.proof("Serial", replaces=late, start="2027-01-01", digest="c" * 64)
    new = reader.data["proofs"][-1]["id"]
    reader.respond(rule=rule, proofs=[old, new])
    reader.review()
    assert reader.book["ready"]
    checksum = reader.book["checksum"]
    reader.send("freeze", checksum=checksum)
    assert reader.book["frozen"]
    reader.send("revoke", proof=new, reason="Withdrawn by issuer")
    assert not reader.book["frozen"] and not reader.book["ready"]
    assert reader.book["handoff"]["checksum"] == checksum
    assert reader.rows[0]["check"]["errors"][new] == ["revoked"]
    reader.send("freeze", checksum=checksum, code=409)


METRIC = {
    "environment": "env-r2",
    "name": "Throughput",
    "hardware": "CPU-X",
    "precision": "FP16",
    "load": "32 streams",
    "unit": "t/s",
    "compare": "ge",
    "mode": "sustained",
    "value": "128.3",
}


def test_342_measurement_is_bound_to_operating_conditions(reader):
    reader.new("Throughput must exceed our minimum")
    reader.proof(
        "Peak", metric=dict(METRIC, mode="peak", hardware="CPU-A", value="113.4")
    )
    peak = reader.data["proofs"][-1]["id"]
    reader.respond(rule={"kind": "licence"}, proofs=[peak], metric=METRIC)
    assert set(reader.rows[0]["check"]["errors"][peak]) == {"mode", "hardware", "value"}
    reader.review(code=409)
    reader.proof("Sustained", metric=METRIC)
    reader.respond(
        rule={"kind": "licence"},
        proofs=[reader.data["proofs"][-1]["id"]],
        metric=METRIC,
    )
    reader.review()
    assert reader.book["counts"]["usable"] == 1


def leaf(kind):
    return {"kind": kind, "children": [], "take": None}


def branch(*nodes, take=None):
    return {"kind": None, "children": list(nodes), "take": take}


def test_343_minimum_gap_distinct_exclusive_proofs_and_manual_limit():
    rule = branch(leaf("main"), branch(leaf("x"), leaf("y"), leaf("z"), take=2))
    docs = {
        "main": [({"A"}, "A")],
        "x": [({"A"}, "renamed A"), ({"B", "exclusive"}, "B")],
        "y": [({"C", "exclusive"}, "C")],
    }
    assert len(proof.solve(rule, docs)["gaps"]) == 1
    docs["z"] = [({"D"}, "D")]
    check = proof.solve(rule, docs)
    assert not check["gaps"] and len(set(check["match"])) == 3 and "D" in check["match"]
    docs["x"] = [({str(n)}, str(n)) for n in range(12)]
    assert proof.solve(branch(*(leaf("x") for _ in range(8))), docs)["manual"]


def test_345_gap_stale_writer_and_authority_invalidation(reader):
    raw = pdf("Monthly support")
    reader.register([part(raw)], total=2)
    reader.parse(raw)
    reader.send("assign", start=1, end=2, owner=reader.member)
    reader.send("position", "editor", ref=reader.rows[0]["ref"])
    prior = reader.data["revision"]
    reader.respond()
    reader.review(expected_revision=prior, code=409)
    reader.review()
    assert reader.book["counts"]["reviewed"] == 1
    assert not reader.book["ready"] and reader.book["missing"] == [[2, 2]]
    owner = reader.book["spans"][0]["owner"]
    reader.desk.c["staff"]("editor", owner["job"], "deny")
    reader.desk.c["staff"]("editor", owner["job"], "grant")
    current = reader.read("editor")
    assert current["position"] is None
    assert current["volumes"][0]["rows"][0]["status"] == "unassigned"


def test_335_revoked_reader_blocks_stale_line_then_rechecks_same_original(reader):
    raw = pdf("First readable part")
    other = pdf("Second readable part")
    reader.register([part(raw), part(other, 2, 2)])
    reader.parse(raw, actor="editor")
    reader.parse(other, 2)
    role = reader.book["parts"][0]["reader"]["job"]
    reader.send("assign", start=1, end=2, owner=reader.member)
    old = reader.rows[0]["ref"]
    reader.respond()
    reader.review()
    reader.send("position", ref=old)
    reader.desk.c["staff"]("editor", role, "deny")
    reader.desk.c["staff"]("editor", role)
    latest = reader.read()
    book = latest["volumes"][0]
    assert latest["position"] is None
    assert [r["page"] for r in book["rows"]] == [2]
    assert book["missing"] == [[1, 1]] and not book["ready"]
    assert book["parts"][0]["recheckable"]
    reader.send("position", ref=old, code=409)
    reader.send("review", ref=old, approve=True, reason="Old tab", code=409)
    reader.parse(other, recheck="current", code=409)
    reader.parse(raw, recheck="current", idempotency_key="verify-1")
    assert [r["page"] for r in reader.rows] == [1, 2]
    assert reader.rows[0]["ref"] == old
    assert not reader.rows[0].get("review") and not reader.rows[0].get("response")
    assert reader.book["counts"]["reviewed"] == 0
    reader.parse(raw, recheck="current", code=409)


def test_337_prior_recheck_drops_mapping_and_carried_text(reader):
    raw = pdf("First edition")
    reader.register([part(raw)])
    reader.parse(raw, actor="editor")
    role = reader.book["parts"][0]["reader"]["job"]
    reader.send("assign", start=1, end=1, owner=reader.member)
    reader.respond()
    reader.review()
    previous = reader.rows[0]["ref"]
    reader.new("1. First edition", replaces=reader.book["id"])
    target = reader.rows[0]["ref"]
    match = {
        "before": [previous],
        "after": [target],
        "decision": "link",
        "carry": True,
        "reason": "Moved only",
    }
    reader.send("map", **match)
    assert reader.rows[0]["draft"]
    reader.desk.c["staff"]("editor", role, "deny")
    reader.desk.c["staff"]("editor", role)
    book = reader.read()["volumes"][0]
    assert not book["before"] and not book["maps"] and not book["suggestions"]
    assert not book["rows"][0]["draft"] and book["invalid_prior"][0]["recheckable"]
    reader.send("map", code=409, **match)
    reader.parse(raw, recheck="prior")
    assert not reader.book["invalid_prior"] and reader.book["before"][0]["pending"]
    assert reader.rows[0]["status"] == "mapping" and not reader.book["maps"]
    reader.send("map", code=409, **match)
    reader.send("map", **dict(match, carry=False))
    assert reader.rows[0]["status"] == "unassigned"
