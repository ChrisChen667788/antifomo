"""V9 approval / pursuit integration tests using isolated project records."""

from copy import deepcopy

import enterprise_pursuit as sales
import enterprise_sourcing as sourcing
import pytest
from test_enterprise_pursuit import Lab as SalesLab
from test_enterprise_pursuit import advance
from test_enterprise_sourcing import Lab, approve, base, event, page, submit


class Intake(SalesLab):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.tickets = source.tickets
        self.now = source.now

    def ctx(self, who):
        c = super().ctx(who)
        c["_sourcing"] = sourcing.bridge(c, self.source.record)
        c["_origin_pins"] = {
            item["id"]: item["stamp"]
            for row in self.record.get("items", {}).values()
            if (link := row.get("source_link"))
            and (item := sourcing.bridge(c, self.source.record, link["id"]))
        }
        return c


def launch(source):
    lead = approve(source.send, source.get)
    lab = Intake(source)
    cmd = lab.cmd("accept_source")
    assert cmd == {"action": "accept_source", "stamp": lead["stamp"]}
    for actor, invalid in [
        ("editor", cmd),
        ("admin", {**cmd, "notice": lead["notice"]}),
        ("admin", {**cmd, "stamp": "1" * 64}),
    ]:
        with pytest.raises(ValueError):
            lab.send(actor, invalid)
        assert not lab.record
    lab.send("admin", cmd)
    assert lab.active["source_link"] == {"id": lead["id"], "stamp": lead["stamp"]}
    with pytest.raises(ValueError):
        lab.send("admin", cmd)
    return lab


def test_intake_demo_qualification_renewal_clears_prior_work():
    lab = launch(Lab())
    assert advance(lab.send, lab.get) == lab.hand()
    origin = lab.active["source_link"]
    lab.source.do("revoke", note="采购人需要重新核实")
    assert not lab.hand() and not lab.get()["state"]["rows"][0]["trusted"]
    next_lead = approve(lab.source.send, lab.source.get)
    assert not lab.hand() and next_lead["stamp"] != origin["stamp"]
    assert lab.do("accept_source")["version"] == 2
    assert not lab.hand() and not lab.active["work"]
    assert lab.active["revisions"][0]["source_link"] == origin
    assert lab.active["history"][0]["work"]["release"]
    assert advance(lab.send, lab.get) == lab.hand()
    lab.tickets["admin"] = "replacement"
    assert not lab.hand()


def test_intake_no_auto_evidence_and_no_silent_amend():
    lab = launch(base())
    assert not lab.get()["state"]["demo"] and not lab.active["anchors"]
    original = deepcopy(lab.active)
    doc = sales.current(original)
    for attempted in [
        {
            "action": "amend",
            "id": lab.active["id"],
            "notice": {**doc["data"], "published": lab.now.isoformat()},
            "stamp": doc["stamp"],
            "reason": "重写正文",
        },
        {
            "action": "ingest",
            "batch": "manual",
            "rows": [{**doc["data"], "url": doc["data"]["url"] + "-alias"}],
        },
    ]:
        with pytest.raises(ValueError):
            lab.send("admin", attempted)
    submit(lab.source, page(event(2, title="更正公告")))
    assert lab.active == original and not lab.get()["state"]["rows"][0]["trusted"]
    approve(lab.source.send, lab.source.get)
    assert lab.active == original
    assert lab.do("accept_source")["version"] == 2
    assert sales.current(lab.active)["data"]["title"] == "更正公告"
    assert not lab.active["anchors"]


def test_intake_source_manual_revocation_cannot_be_reenabled():
    source = base()
    ref = approve(source.send, source.get)
    lab = Intake(source)
    attempted = lab.cmd("accept_source")
    lab.do("source", host=ref["host"], enabled=True, evidence="3" * 64)
    lab.do("source", host=ref["host"], enabled=False, evidence="4" * 64)
    snapshot = deepcopy(lab.record)
    with pytest.raises(ValueError):
        lab.send("admin", attempted)
    assert snapshot == lab.record
    assert all(e["cmd"]["action"] != "accept_source" for e in lab.get()["examples"])


def test_intake_preexisting_buyer_alias_and_manual_notice_protected():
    source = base()
    ref = approve(source.send, source.get)
    lab = Intake(source)
    lab.do("source", host=ref["host"], enabled=True, evidence="3" * 64)
    lab.do("buyer", code="existing", name="机构全名", aliases=[ref["notice"]["buyer"]])
    lab.do("ingest", rows=[ref["notice"]])
    original = deepcopy(lab.record)
    with pytest.raises(ValueError):
        lab.do("accept_source")
    assert original == lab.record
