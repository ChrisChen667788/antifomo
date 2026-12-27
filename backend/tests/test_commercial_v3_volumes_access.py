"""Real authenticated HTTP checks for opt-in per-lot routing and the V4 reader."""

from datetime import timedelta
from uuid import uuid4

from app.services import commercial_bidroom as bids
from test_commercial_v3_volumes import channel, desk, part, pdf, reader, team  # noqa: F401
from test_commercial_v4_documents import Panel, file
from test_r21_channels import STAMP


def member(api, *lots):
    return {
        "user_id": api.member,
        "lots": list(lots),
        "expires": (STAMP + timedelta(hours=2)).isoformat(),
    }


def policy(api, *grants, actor="admin", code=200, **overrides):
    payload = {
        "action": "lot_access",
        "basis": api.data["basis"],
        "grants": list(grants),
        "reason": "Confidential annexes",
        "expected_revision": api.data["revision"],
        "idempotency_key": uuid4().hex,
        **overrides,
    }
    result = api.desk.req(actor, "POST", api.url, payload)
    assert result.status_code == code, result.text[:200]
    if code == 200:
        api.data = result.json()
    return result.json()


def test_protected_cross_lot_access_and_old_positions(reader, monkeypatch):  # noqa: F811
    reader.new("Shared line", "Must train")
    first = reader.book
    reader.proof("First-only")
    reader.proof("Dual-secret", lots=["A", "B-secret"])
    shared = reader.data["proofs"][-1]["id"]
    reader.new("Shared line", "Classified annex", lot="B-secret", title="Hidden budget")
    hidden = reader.book
    reader.proof("Forbidden", lots=["B-secret"])
    reader.send("position", "editor", ref=hidden["rows"][0]["ref"])
    assert reader.read("editor")["position"]
    before = reader.data["revision"]
    a = member(reader, "A")
    policy(reader, a, actor="editor", code=403)
    policy(reader, a, a, code=422)
    policy(reader, member(reader, "Unknown"), code=422)
    policy(reader, {**a, "expires": STAMP.isoformat()}, code=422)
    policy(reader, a)
    policy(reader, expected_revision=before, code=409)
    visible = reader.read("editor")
    assert (
        visible["lot_access"] == {"restricted": True, "expires": a["expires"]}
        and visible["position"] is None
    )
    assert [v["lot"] for v in visible["volumes"]] == ["A"]
    assert visible["volumes"][0]["rows"][0]["status"] == "scope"
    assert [d["serial"] for d in visible["proofs"]] == ["First-only"]
    for secret in (
        "B-secret",
        "Dual-secret",
        "Hidden budget",
        "Classified annex",
        "Forbidden",
        hidden["id"],
        shared,
    ):
        assert secret not in str(visible)
    assert reader.data["lot_access"]["grants"][0]["active"]
    reader.send(
        "assign",
        start=1,
        end=1,
        owner=reader.member,
        arbitration="assign hidden",
        code=403,
    )
    reader.send("position", "editor", ref=hidden["rows"][0]["ref"], code=403)
    reader.respond(1, code=403)
    reader.proof("Escalation", actor="editor", lots=["B-secret"], code=403)
    reader.send(
        "respond",
        "editor",
        volume=first["id"],
        ref=first["rows"][1]["ref"],
        note="Bad proof",
        proofs=[shared],
        rule={"kind": "licence"},
        code=403,
    )
    reader.send(
        "respond",
        "editor",
        volume=first["id"],
        ref=first["rows"][1]["ref"],
        note="Allowed reply",
    )
    reader.send("position", "editor", ref=first["rows"][1]["ref"])
    assert reader.read("editor")["position"]
    policy(reader)
    denied = reader.read("editor")
    assert denied["volumes"] == denied["proofs"] == [] and denied["position"] is None
    policy(reader, a)
    assert not reader.read("editor")["position"]
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(hours=2))
    assert reader.read("editor")["volumes"] == []
    assert not reader.read()["lot_access"]["grants"][0]["active"]


def test_unlisted_lot_excluded_from_v4_and_replacement(reader):  # noqa: F811
    raw = pdf("Restricted appendix")
    reader.register([part(raw)], lot="Vault")
    reader.parse(raw)
    restricted = reader.book
    panel = Panel(reader.desk)
    assert panel.source.book["parts"][0]["digest"] == file("1-1.pdf", raw)["digest"]
    panel.send("index", **file("1-1.pdf", raw))
    assert panel.get("editor")["documents"]
    reader.new("Open terms")
    policy(reader, member(reader, "A"))
    assert not panel.get("editor")["documents"]
    panel.send("page", "editor", page=1, **file("1-1.pdf", raw), code=409)
    reader.parse(raw, volume=restricted["id"], actor="editor", code=409)
    reader.register(
        restricted["parts"],
        lot="Vault",
        replaces=restricted["id"],
        actor="editor",
        code=422,
    )
    reader.register(
        [
            {
                "start": 1,
                "end": 1,
                "name": "1-1.pdf",
                "digest": file("1-1.pdf", raw)["digest"],
            }
        ],
        lot="Vault",
        replaces=restricted["id"],
        actor="editor",
        code=403,
    )
    role = reader.book["spans"][0]["owner"]["job"]
    reader.desk.c["staff"]("editor", role, "deny")
    reader.desk.c["staff"]("editor", role)
    assert not reader.read("editor")["volumes"]
    assert not reader.read()["lot_access"]["grants"][0]["active"]


def test_multi_lot_proof_chain_and_unlisted_new_lots_stay_private(reader):  # noqa: F811
    reader.new("Must train")
    reader.proof("Dual-issuer", lots=["A", "Second"])
    previous = reader.data["proofs"][0]["id"]
    reader.proof(
        "Dual-issuer",
        lots=["A"],
        replaces=previous,
        digest="e" * 64,
        start="2028-01-02",
        end="2029-01-01",
    )
    replacement = reader.data["proofs"][1]["id"]
    reader.send(
        "respond",
        "editor",
        ref=reader.rows[0]["ref"],
        note="Draft with hidden evidence",
        proofs=[previous, replacement],
        rule={"kind": "licence"},
    )
    policy(reader, member(reader, "A"))
    current = reader.read("editor")
    assert current["proofs"] == []
    assert all(
        value not in str(current)
        for value in (previous, replacement, "Second", "Draft with hidden evidence")
    )
    reader.respond(code=403)
    reader.register([part(pdf("Unlisted annex"))], lot="New contract", title="New lot")
    assert [v["lot"] for v in reader.read("editor")["volumes"]] == ["A"]
    policy(reader, member(reader, "A", "New contract"))
    assert len(reader.read("editor")["volumes"]) == 2
    reader.desk.c["staff"]("admin", "manager", "deny")
    reader.desk.c["staff"]("admin", "manager")
    assert reader.read("editor")["volumes"] == []
