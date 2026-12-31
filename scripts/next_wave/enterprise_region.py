"""Project-bound translations, calendars and two-person partner exports.

All inputs are project-internal. Nothing is sent. An external-format DOCX is
generated only from the separately reviewed rows covered by a live permit.
"""

import base64
import re
import unicodedata
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from forecast_io import ensure, instant
from guarded import digest
from lingua import Packet, benchmark, normalized, sample
from lingua_days import amount, resolve, validate_pack, visible_text, windows
from lingua_doc import make_doc


def _demo():
    data = sample()
    for k in ("project", "schema_version", "confirmed_region", "proposed_terms"):
        data.pop(k, None)
    for row in data["lines"] + data["terms"]:
        row.pop("approved_digest")
        row.pop("project", None)
    data["terms"].extend(
        [
            dict(
                data["terms"][0],
                id="t3",
                original="投标保证金",
                translation="Bid Security",
                aliases=["投标保函", "Bid Bond"],
            ),
            dict(
                data["terms"][0],
                id="t4",
                original="履约保证金",
                translation="Performance Security",
                aliases=["履约保函", "Performance Bond"],
            ),
        ]
    )
    data["lines"].append(
        dict(
            data["lines"][0],
            id="4",
            audience="internal",
            content="Internal notes only.",
        )
    )
    for i, (zh, en, expected) in enumerate(
        (
            ("投标邀请", "Invitation to Tender", "t1"),
            ("报价请求", "Request for Quotation", "t2"),
            ("投标保证金", "Bid Security", "t3"),
            ("投标保函", "Bid Bond", "t3"),
            ("履约保证金", "Performance Security", "t4"),
            ("履约保函", "Performance Bond", "t4"),
            ("询价及招标邀请", "RFQ and ITT", None),
            ("授权范围", "Submitted", None),
            ("保修期限", "Warranty", None),
        )
    ):
        data["questions"].append(
            {"id": "q" + str(i), "versions": {"zh": zh, "en": en}, "expected": expected}
        )
    return data


def _packet(ctx, form):
    # Neither scope nor approval fingerprints are client assertions.
    rows = form["lines"]
    ensure(
        not set(form)
        & {"schema_version", "confirmed_region", "proposed_terms", "project"}
    )
    ensure(isinstance(rows, list) and isinstance(form["terms"], list))
    ensure(
        not any("approved_digest" in r or "project" in r for r in rows + form["terms"])
    )
    data = Packet.model_validate(
        {
            **form,
            "project": ctx["project"],
            "schema_version": "lingua/1",
            "lines": [{**r, "project": ctx["project"]} for r in rows],
        }
    )
    for group in (data.lines, data.questions, data.terms):
        ensure(len({r.id for r in group}) == len(group))
    for line in data.lines:
        ensure(
            visible_text(line.content)
            and not any(
                unicodedata.category(c) in {"Cc", "Cf", "Cn", "Cs"}
                for c in line.content
            )
        )
    for t in data.terms:
        ensure(t.region == data.customer.region and t.language == data.language)
        ensure(
            all(
                visible_text(normalized(v))
                for v in (t.original, t.translation, *t.aliases)
            )
        )
    ensure(all(visible_text(k) for k in set(data.source) | set(data.translations)))
    ensure(
        len(data.terms) <= 100
        and len(data.questions) <= 100
        and sum(2 + len(t.aliases) for t in data.terms) <= 600
    )
    ensure(len(data.questions[0].versions) > 1)
    for q in data.questions:
        ensure(set(q.versions) == set(data.questions[0].versions))
        ensure(q.expected is None or any(q.expected == t.id for t in data.terms))
        ensure(all(visible_text(normalized(v)) for v in q.versions.values()))
    return data


def _select(p):
    return [
        r
        for r in p.lines
        if r.audience == "partner"
        and r.project == p.project
        and r.region == p.customer.region
        and r.language == p.language
        and r.recipient == p.recipient
    ]


def _inspect(packet, confirmed=None):
    selected = _select(packet)
    pack = validate_pack(packet.source, packet.translations)
    date = resolve(packet.date_text, confirmed)
    blockers = []
    if not pack["ready"]:
        blockers.append("language_pack")
    if date["confirmation_needed"]:
        blockers.append("date")
    if not selected:
        blockers.append("recipient")
    if any(re.search(r"[{}]|%[sd]", r.content) for r in selected):
        blockers.append("placeholder")
    return {
        "pack": pack,
        "date": date,
        "schedule": windows(packet),
        "amounts": {
            l: amount(packet.money, packet.currency, l) for l in ("zh", "en", "de")
        },
        "scope": {
            "project": packet.project,
            "region": packet.customer.region,
            "language": packet.language,
            "recipient": packet.recipient,
        },
        "selected": [r.id for r in selected],
        "blocked": blockers,
    }


def _stamp(ctx, form, confirmed):
    return digest(
        [ctx["space"], ctx["project"], ctx["region"], ctx["basis"], form, confirmed]
    )


def _valid(ctx, entry):
    return (
        entry
        and entry["actor"] in ctx["editors"]
        and (ctx["_tickets"].get(entry["actor"]) == entry["ticket"])
    )


def _identity(ctx):
    return {
        "actor": ctx["actor"],
        "ticket": ctx["_tickets"][ctx["actor"]],
        "at": ctx["now"],
    }


def _current(ctx, state):
    return bool(
        _valid(ctx, state["author"])
        and _stamp(ctx, state["form"], state["confirmed"]) == state["stamp"]
    )


def _approved(ctx, state):
    reviewer = state.get("reviewer")
    return bool(
        _current(ctx, state)
        and _valid(ctx, reviewer)
        and reviewer["actor"] in ctx["admins"]
        and reviewer["actor"] != state["author"]["actor"]
        and reviewer["stamp"] == state["stamp"]
    )


def _permitted(ctx, state):
    permit = state.get("permit")
    return bool(
        _approved(ctx, state)
        and _valid(ctx, permit)
        and permit["actor"] in ctx["admins"]
        and permit["scope"] == state["check"]["scope"]
        and permit["stamp"] == state["stamp"]
        and instant(permit["at"]) <= instant(ctx["now"]) < instant(permit["until"])
    )


def _address(doc, data, permit):
    # Only transform the local, static template. Recipient codes are schema-limited.
    # An opaque per-approval reference avoids putting project/member IDs in a file.
    ref = digest([permit["stamp"], permit["at"], permit["until"], permit["evidence"]])[
        :20
    ]
    label = f"{data.customer.region} / {data.recipient} / {ref}"
    output = BytesIO()
    with ZipFile(BytesIO(doc)) as template, ZipFile(output, "w") as package:
        for name in template.namelist():
            value = template.read(name)
            if name == "word/document.xml":
                # Append to the title, not the first numbered delivery item.
                ensure(b"</w:t>" in value)
                value = value.replace(
                    b"</w:t>", b"   |   " + label.encode("ascii") + b"</w:t>", 1
                )
            package.writestr(ZipInfo(name), value, compress_type=ZIP_DEFLATED)
    return output.getvalue(), ref


def _reviewed_doc(data, internal, permit=None):
    if internal:
        # Synthetic layout proof never includes unapproved text.
        sentence = {
            "en": "Layout proof only",
            "zh": "仅供版式复核",
            "de": "Nur zur Layoutprüfung",
        }[data.language]
        rows = [sentence for _ in range(max(1, len(_select(data))))]
    else:
        rows = [r.content for r in _select(data)]
    doc, checks = make_doc(data.customer.region, data.language, rows)
    if not internal:
        ensure(permit and permit["scope"]["recipient"] == data.recipient)
        doc, checks["reference"] = _address(doc, data, permit)
        checks["digest"] = sha256(doc).hexdigest()
    return {
        "docx": base64.b64encode(doc).decode("ascii"),
        "proof": checks,
        "internal": internal,
        "sent": False,
    }


def run(ctx, state, cmd):
    ensure(ctx["actor"] in ctx["editors"])
    action = cmd["action"]

    def fields(*keys):
        ensure(set(cmd) == {"action", *keys})

    if action == "prepare":
        fields("form")
        data = _packet(ctx, cmd["form"])
        check = _inspect(data)
        # Explicitly keep the last approved vocabulary for a side-by-side diff.
        retained = {k: state[k] for k in ("published", "journal") if k in state}
        state.clear()
        state.update(
            retained,
            form=deepcopy(cmd["form"]),
            confirmed=None,
            author=_identity(ctx),
            stamp=_stamp(ctx, cmd["form"], None),
            check=check,
        )
        return check

    ensure("form" in state)
    admin = ctx["actor"] in ctx["admins"]
    if action == "revoke":
        fields("stamp")
        ensure(admin and state.get("permit") and cmd["stamp"] == state["stamp"])
        del state["permit"]
        return {"permitted": False}
    ensure(_current(ctx, state))
    data = _packet(ctx, state["form"])
    if action == "confirm_date":
        fields("region", "stamp")
        ensure(
            ctx["actor"] == state["author"]["actor"]
            and state["check"]["date"]["confirmation_needed"]
        )
        ensure(cmd["stamp"] == state["stamp"] and cmd["region"] in ("GB", "SG", "US"))
        check = _inspect(data, cmd["region"])
        state.update(
            check=check,
            confirmed=cmd["region"],
            stamp=_stamp(ctx, state["form"], cmd["region"]),
        )
        return check["date"]
    if action == "proof":
        fields()
        return _reviewed_doc(data, True)
    if action == "publish":
        fields("stamp")
        ensure(
            admin
            and ctx["actor"] != state["author"]["actor"]
            and not state.get("reviewer")
        )
        ensure(state["stamp"] == cmd["stamp"] and not state["check"]["blocked"])
        # Re-run all checks. Both source text and translations are bound to this revision.
        ensure(_inspect(data, state["confirmed"]) == state["check"])
        state["reviewer"] = {**_identity(ctx), "stamp": state["stamp"]}
        state["published"] = {
            "terms": deepcopy(state["form"]["terms"]),
            "stamp": state["stamp"],
            "language": data.language,
            "region": data.customer.region,
            "at": ctx["now"],
        }
        state["journal"] = [
            *state.get("journal", [])[-49:],
            {
                "author": state["author"]["actor"],
                "reviewer": ctx["actor"],
                "stamp": state["stamp"],
                "at": ctx["now"],
            },
        ]
        return {"published": True, "stamp": state["stamp"]}
    ensure(_approved(ctx, state))
    if action == "grant":
        fields("scope", "until", "evidence", "stamp")
        ensure(
            admin
            and cmd["scope"] == state["check"]["scope"]
            and cmd["stamp"] == state["stamp"]
        )
        ensure(re.fullmatch(r"[0-9a-f]{64}", cmd["evidence"]))
        ensure(
            timedelta(0)
            < instant(cmd["until"]) - instant(ctx["now"])
            <= timedelta(days=30)
        )
        state["permit"] = {
            **_identity(ctx),
            "scope": deepcopy(cmd["scope"]),
            "stamp": cmd["stamp"],
            "until": cmd["until"],
            "evidence": cmd["evidence"],
        }
        return {"permitted": True, "until": cmd["until"]}
    if action == "handover":
        fields("scope", "stamp")
        ensure(
            _permitted(ctx, state)
            and cmd["scope"] == state["check"]["scope"]
            and cmd["stamp"] == state["stamp"]
        )
        ensure(not _inspect(data, state["confirmed"])["blocked"])
        return {
            **_reviewed_doc(data, False, state["permit"]),
            "scope": cmd["scope"],
            "rows": state["check"]["selected"],
        }
    if action == "lookup":
        fields("term")
        ensure(
            type(cmd["term"]) is str
            and 0 < len(cmd["term"]) <= 1000
            and normalized(cmd["term"])
        )
        hits = [
            t.model_dump(exclude={"approved_digest"})
            for t in data.terms
            if any(
                normalized(cmd["term"]) == normalized(v)
                for v in (t.original, t.translation, *t.aliases)
            )
        ]
        # Discovery hints never count as approved terminology or affect exports.
        suggestions = []
        if not hits and normalized(cmd["term"]) in {
            "price request",
            "quotation request",
            "request for quote",
        }:
            suggestions = [
                t.model_dump(exclude={"approved_digest"})
                for t in data.terms
                if t.scope == "procurement"
                and "request for quotation"
                in {normalized(x) for x in (t.original, t.translation, *t.aliases)}
            ]
        return {"matches": hits, "ambiguous": len(hits) > 1, "suggestions": suggestions}
    if action == "benchmark":
        fields()
        results = benchmark({t.id: t for t in data.terms}, data.questions)
        return {"test": results, "questions": len(data.questions)}
    raise ValueError("invalid_action")


def visible(ctx, state):
    if not state:
        return {}
    public = {
        k: state[k]
        for k in ("form", "check", "confirmed", "stamp", "published", "journal")
        if k in state
    }
    public.update(
        author=state["author"]["actor"],
        current=_current(ctx, state),
        approved=_approved(ctx, state),
        permitted=_permitted(ctx, state),
        until=state.get("permit", {}).get("until"),
        reviewer=state.get("reviewer", {}).get("actor"),
    )
    return public


def examples(ctx, state):
    items = []

    def add(label, action, **kw):
        items.append({"label": label, "cmd": {"action": action, **kw}})

    add(
        "更新地区交接草稿" if state else "载入地区交接草稿",
        "prepare",
        form=state.get("form", _demo()),
    )
    if not state:
        return items
    admin = ctx["actor"] in ctx["admins"]
    stamp = state["stamp"]
    if state["until"] and admin:
        add("撤销交接授权", "revoke", stamp=stamp)
    if not state["current"]:
        return items
    check = state["check"]
    add("生成内部样张", "proof")
    if check["date"]["confirmation_needed"] and ctx["actor"] == state["author"]:
        for label, region in (
            ("按新加坡日月顺序确认", "SG"),
            ("按英国日月顺序确认", "GB"),
            ("按美国月日顺序确认", "US"),
        ):
            add(label, "confirm_date", region=region, stamp=stamp)
    if (
        not check["blocked"]
        and not state["reviewer"]
        and admin
        and ctx["actor"] != state["author"]
    ):
        add("复核并核准本版", "publish", stamp=stamp)
    if state["approved"]:
        add("查询采购术语", "lookup", term=state["form"]["terms"][0]["original"])
        add("运行同题检索", "benchmark")
        if admin:
            add(
                "登记收件授权",
                "grant",
                scope=check["scope"],
                stamp=stamp,
                evidence="",
                until=(instant(ctx["now"]) + timedelta(days=7)).isoformat(),
            )
        if state["permitted"]:
            add("生成核准交接文件", "handover", scope=check["scope"], stamp=stamp)
    return items
