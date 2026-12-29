"""6.10–6.19. Project-local, deterministic cases. Real office probe is separate."""

import json
from base64 import b64decode
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import enterprise_region as svc
import pytest


def person(actor="writer"):
    return {
        "project": "f7a2a576-f16f-41db-ac43-80083c1587b6",
        "space": "one",
        "region": "LOCAL",
        "basis": "A",
        "actor": actor,
        "editors": ["writer", "owner", "other"],
        "admins": ["owner"],
        "now": "2030-05-01T10:00:00+00:00",
        "_tickets": {
            "writer": "first-secret",
            "owner": "second-secret",
            "other": "third-secret",
        },
    }


def option(state, action, actor="writer"):
    ctx = person(actor)
    return deepcopy(
        next(
            entry["cmd"]
            for entry in svc.examples(ctx, svc.visible(ctx, state))
            if entry["cmd"]["action"] == action
        )
    )


def invoke(state, action, actor="writer", **overrides):
    cmd = option(state, action, actor)
    cmd.update(overrides)
    return svc.run(person(actor), state, cmd)


def approved():
    s = {}
    invoke(s, "prepare")
    invoke(s, "confirm_date")
    invoke(s, "publish", "owner")
    return s


@pytest.mark.parametrize(
    ("target", "error"),
    [
        ({}, "missing"),
        ({"due": " "}, "missing"),
        ({"due": "Submit now."}, "placeholder"),
        ({"due": "{due}{due}"}, "placeholder"),
        ({"due": "{due}", "new": "bad"}, "unknown_key"),
    ],
)
def test_610_release_gate_rejects_pack_issues(target, error):
    form = svc._demo()
    form.update(date_text="2030-05-02", translations=target)
    s = {}
    result = invoke(s, "prepare", form=form)
    assert list(result["pack"]["issues"].values()) == [error]
    with pytest.raises(ValueError):
        svc.run(person("owner"), s, {"action": "publish", "stamp": s["stamp"]})
    assert "published" not in s


def test_610_independent_editor_cannot_forge_publish_or_set_scope():
    s = {}
    invoke(s, "prepare")
    invoke(s, "confirm_date")
    cmd = option(s, "publish", "owner")
    for actor in ("writer", "other"):
        with pytest.raises(ValueError):
            svc.run(person(actor), s, cmd)
    bad = deepcopy(s["form"])
    bad["terms"][0]["approved_digest"] = "0" * 64
    with pytest.raises(ValueError):
        invoke(s, "prepare", form=bad)
    svc.run(person("owner"), s, cmd)
    clean = svc.visible(person(), s)
    assert clean["approved"] and "secret" not in json.dumps(clean)
    assert s["journal"][0]["reviewer"] == "owner"


def test_611_term_change_keeps_previous_and_requires_a_second_read():
    s = approved()
    old = s["stamp"]
    form = deepcopy(s["form"])
    form["terms"][0]["translation"] = "Notice inviting tenders"
    invoke(s, "prepare", form=form)
    invoke(s, "confirm_date")
    shown = svc.visible(person(), s)
    assert not shown["approved"]
    assert shown["published"]["terms"][0]["translation"] == "Invitation to Tender"
    assert shown["form"]["terms"][0]["original"] == "投标邀请"
    with pytest.raises(ValueError):
        invoke(s, "publish", "owner", stamp=old)
    with pytest.raises(ValueError):
        svc.run(person(), s, {"action": "lookup", "term": "ITT"})
    invoke(s, "publish", "owner")
    assert (
        len(s["journal"]) == 2
        and s["published"]["terms"][0]["translation"] == "Notice inviting tenders"
    )


def test_612_customer_week_and_holiday_change_deadline_in_purchase_zone():
    s = {}
    sch = invoke(s, "prepare")["schedule"]
    assert sch["internal_due_date"] == "2030-05-07"
    form = deepcopy(s["form"])
    form["customer"].update(holidays=[], week=[1, 2, 3, 4])
    sch = invoke(s, "prepare", form=form)["schedule"]
    assert sch["internal_due_date"] == "2030-05-08"
    form["deadline"] = "2030-05-11T18:00:00Z"
    form["customer"]["extra"] = ["2030-05-11"]
    form["lead_days"] = 1
    sch = invoke(s, "prepare", form=form)["schedule"]
    assert (
        sch["deadline_local"].startswith("2030-05-12")
        and sch["internal_due_date"] == "2030-05-11"
    )
    form["customer"]["holidays"] = ["2030-05-11"]
    with pytest.raises(ValueError):
        invoke(s, "prepare", form=form)


def test_613_different_calendar_days_and_intersection():
    sched = invoke({}, "prepare")["schedule"]
    assert (
        "2030-05-08" in sched["customer_open"]
        and "2030-05-08" not in sched["delivery_open"]
    )
    assert (
        "2030-05-09" in sched["delivery_open"]
        and "2030-05-09" not in sched["customer_open"]
    )
    assert sched["shared_dates"] == ["2030-05-07", "2030-05-10"]


@pytest.mark.parametrize(
    ("raw", "english", "german"),
    [
        ("1050.0300", "SGD 1,050.0300", "1.050,0300 SGD"),
        ("-0.000001", "SGD -0.000001", "-0,000001 SGD"),
    ],
)
def test_614_three_displays_no_conversion(raw, english, german):
    form = svc._demo()
    form["money"] = raw
    out = invoke({}, "prepare", form=form)["amounts"]
    assert {m["source"] for m in out.values()} == {raw}
    assert (
        out["en"]["display"] == out["zh"]["display"] == english
        and out["de"]["display"] == german
    )


def test_615_no_language_guess_and_no_preset_confirmation():
    s = {}
    out = invoke(s, "prepare")
    assert out["blocked"] == ["date"] and out["date"]["date"] is None
    with pytest.raises(ValueError):
        invoke(s, "prepare", form={**s["form"], "confirmed_region": "SG"})
    with pytest.raises(ValueError):
        svc.run(person("other"), s, option(s, "confirm_date"))
    with pytest.raises(ValueError):
        invoke(s, "confirm_date", stamp="x")
    assert invoke(s, "confirm_date", region="US")["date"] == "2030-05-06"
    invoke(s, "prepare")
    assert invoke(s, "confirm_date", region="GB")["date"] == "2030-06-05"


def test_616_alias_lookup_preserves_ambiguity_and_source():
    s = approved()
    result = invoke(s, "lookup", term=" ＩＴＴ ")
    assert not result["ambiguous"]
    assert result["matches"][0]["scope"] == "procurement"
    assert result["matches"][0]["source_class"] == "demo-notice"
    assert invoke(s, "lookup", term="sitting")["matches"] == []
    form = deepcopy(s["form"])
    form["terms"][1]["aliases"].append("ITT")
    invoke(s, "prepare", form=form)
    invoke(s, "confirm_date")
    invoke(s, "publish", "owner")
    assert invoke(s, "lookup", term="itt")["ambiguous"]


@pytest.mark.parametrize(
    ("region", "lang", "expected", "size"),
    [
        ("CN", "zh", "第 1 项", 11906),
        ("US", "en", "US-01", 12240),
        ("GB", "de", "GB-01", 11906),
        ("SG", "en", "SG-01", 11906),
    ],
)
def test_617_verify_document_and_redact_unapproved_material(
    region, lang, expected, size
):
    form = svc._demo()
    form["customer"]["region"] = region
    form["language"] = lang
    for row in form["terms"] + form["lines"]:
        row.update(language=lang, region=region)
    s = {}
    invoke(s, "prepare", form=form)
    result = invoke(s, "proof")
    raw = b64decode(result["docx"])
    assert result["internal"] and result["proof"]["size_twips"][0] == size
    assert result["proof"]["numbering"][0] == expected and result["proof"]["page_field"]
    assert sha256(raw).hexdigest() == result["proof"]["digest"]
    with ZipFile(BytesIO(raw)) as arc:
        text = arc.read("word/document.xml").decode()
        assert expected in text and "Review the delivery" not in text
        assert "PAGE" in arc.read("word/footer1.xml").decode()


def test_618_same_bilingual_questions_count_misses_independently():
    s = approved()
    result = invoke(s, "benchmark")
    en, zh = (result["test"][lang] for lang in ("en", "zh"))
    assert result["questions"] == 12
    assert en["targets"] == zh["targets"] == 8
    assert en["recall_at_1"] == 7 / 8 and zh["recall_at_1"] == 1
    assert en["error_rate"] == 1 / 12 and zh["error_rate"] == 0
    assert [t["question"] for t in en["runs"] if t["wrong"]] == ["b"]
    form = deepcopy(s["form"])
    del form["questions"][-1]["versions"]["zh"]
    with pytest.raises(ValueError):
        invoke(s, "prepare", form=form)


def test_619_scoped_delivery_grant_revoke_and_change():
    s = approved()
    cmd = option(s, "grant", "owner")
    with pytest.raises(ValueError):
        svc.run(person("owner"), s, cmd)
    cmd["evidence"] = "a" * 64
    with pytest.raises(ValueError):
        svc.run(person(), s, cmd)
    svc.run(person("owner"), s, cmd)
    export = option(s, "handover")
    res = svc.run(person(), s, export)
    assert not res["sent"] and not res["internal"] and res["rows"] == ["1", "3"]
    with ZipFile(BytesIO(b64decode(res["docx"]))) as z:
        doc = z.read("word/document.xml").decode()
        assert "Please confirm" in doc and "&amp;" in doc
        assert "Excluded" not in doc and "Internal notes" not in doc
    for k in ("project", "recipient", "region", "language"):
        bad = deepcopy(export)
        bad["scope"][k] = "other"
        with pytest.raises(ValueError):
            svc.run(person(), s, bad)
    for ctx in [
        dict(person(), project="other"),
        dict(person(), space="other"),
        dict(person(), region="other"),
        dict(person(), now=cmd["until"]),
        dict(person(), basis="other"),
    ]:
        with pytest.raises(ValueError):
            svc.run(ctx, s, export)
    for key in ("owner", "writer"):
        ctx = person()
        ctx["_tickets"][key] = "new"
        with pytest.raises(ValueError):
            svc.run(ctx, s, export)
    invoke(s, "revoke", "owner")
    with pytest.raises(ValueError):
        svc.run(person(), s, export)
    invoke(s, "grant", "owner", evidence="a" * 64)
    invoke(s, "prepare")
    with pytest.raises(ValueError):
        svc.run(person(), s, export)


@pytest.mark.parametrize("key", ["project", "approved_digest"])
def test_619_never_accept_caller_scope_or_signature(key):
    form = svc._demo()
    form["lines"][0][key] = "forged"
    with pytest.raises(ValueError):
        invoke({}, "prepare", form=form)


def test_610_no_invisible_translation_can_be_approved():
    for invisible in ["\u200b", "\u200e\ufeff", "\u0308"]:
        s = {}
        form = svc._demo()
        form.update(
            source={"key": "交付"},
            translations={"key": invisible},
            date_text="2030-05-01",
        )
        result = invoke(s, "prepare", form=form)
        assert result["pack"]["issues"] == {"key": "missing"}
        with pytest.raises(ValueError):
            svc.run(person("owner"), s, {"action": "publish", "stamp": s["stamp"]})


def test_619_same_body_has_distinct_recipient_bound_offline_documents():
    codes = set()
    docs = set()
    for recipient in ("partner-a", "partner-b"):
        s = {}
        form = svc._demo()
        form["recipient"] = recipient
        form["lines"] = [{**form["lines"][0], "recipient": recipient}]
        invoke(s, "prepare", form=form)
        invoke(s, "confirm_date")
        invoke(s, "publish", "owner")
        invoke(s, "grant", "owner", evidence="a" * 64)
        result = invoke(s, "handover")
        blob = b64decode(result["docx"])
        ref = result["proof"]["reference"]
        assert result["proof"]["digest"] == sha256(blob).hexdigest()
        with ZipFile(BytesIO(blob)) as z:
            doc = z.read("word/document.xml").decode()
            assert recipient in doc and ref in doc
            assert person()["project"] not in doc and "a" * 64 not in doc
            assert result["proof"]["numbering"] == ["SG-01"]
        codes.add(ref)
        docs.add(blob)
    assert len(codes) == len(docs) == 2
