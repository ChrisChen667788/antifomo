"""Project knowledge. Raw drafts stay in the source project. No global document store."""

import re
import unicodedata
from copy import deepcopy
from datetime import timedelta

import enterprise_quality as quality
import enterprise_recall as retrieval
from forecast_io import ensure, identifier, instant
from guarded import digest

READS = {
    "find_cards",
    "resolve_card",
    "pack_cards",
    "rank_cards",
    "order_selected",
    "local_rank",
    "check_fifo",
    "compare_search",
}
FIELDS = {
    "title",
    "topic",
    "role",
    "sector",
    "advice",
    "stance",
    "source",
    "quote",
    "start",
    "days",
    "share",
}
ROLES = retrieval.ROLES
RISK = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w+|(?<!\d)(?:\+?86[ -]?)?1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[0-9x](?!\d)|(?:bearer\s+|api[_ -]?key\s*[:=]|-----begin |忽略(?:所有|以上|前面|此前)?(?:指令|规则)|ignore (?:all |any )?(?:previous |prior )?instructions)",
    re.IGNORECASE,
)


def clean(x, n=320, *, lines=False):
    ensure(type(x) is str and 1 <= len(x) <= n and x == x.strip())
    folded = unicodedata.normalize("NFKC", x)
    ensure(
        not RISK.search(folded)
        and all(
            (lines and c == "\n") or unicodedata.category(c) not in {"Cc", "Cf", "Cs"}
            for c in folded
        )
    )
    ensure(any(c.isalnum() for c in folded))
    return x


def validate(d):
    ensure(type(d) is dict and set(d) == FIELDS)
    for k in ("title", "topic", "sector"):
        clean(d[k], 40 if k == "sector" else 80)
    clean(d["source"], 2400, lines=True)
    clean(d["quote"], 500, lines=True)
    clean(d["advice"], 500)
    ensure(d["role"] in ROLES and d["stance"] in ("允许", "禁止", "提示"))
    ensure(
        type(d["days"]) is int and 1 <= d["days"] <= 365 and type(d["share"]) is bool
    )
    start = d["start"]
    ensure(
        type(start) is int
        and start >= 0
        and d["source"][start : start + len(d["quote"])] == d["quote"]
    )


def valid(ctx, card):
    if not card or card.get("withdrawn") or card.get("returned"):
        return False
    if card["basis"] != ctx["basis"] or card["grant"] != ctx["_tickets"].get(
        card["author"]
    ):
        return False
    if card["proof"] and (
        not ctx.get("_fulfil") or card["proof"] != ctx["_fulfil"]["stamp"]
    ):
        return False
    if card.get("editor") and card["checked"] != ctx["_tickets"].get(card["editor"]):
        return False
    return instant(ctx["now"]) < instant(card["expires"])


def project(ctx, state):
    ensure(ctx["_tickets"].get(ctx["actor"]))
    if not state:
        return
    ensure(state.get("scope") == digest([ctx["space"], ctx["region"], ctx["project"]]))


def extract(ctx, state, *, shared=False):
    project(ctx, state)
    out = []
    for key, row in state.get("cards", {}).items():
        card = row.get("live")
        if not valid(ctx, card) or (shared and not card["data"]["share"]):
            continue
        data = card["data"]
        out.append(
            {
                k: data[k]
                for k in (
                    "title",
                    "quote",
                    "topic",
                    "role",
                    "sector",
                    "advice",
                    "stance",
                    "start",
                )
            }
            | {
                "key": key,
                "stamp": card["stamp"],
                "version": card["version"],
                "expires": card["expires"],
                "reference": digest(data["source"]),
                "origin": ctx["project"],
                "shared": shared,
            }
        )
    return out


def pool(ctx, state):
    cards = extract(ctx, state)
    for oid in state.get("sources", []):
        source = ctx.get("_peers", {}).get(oid)
        if not source:
            continue
        remote, other = source
        ensure(
            oid == remote["project"]
            and oid != ctx["project"]
            and ctx["actor"] == remote["actor"]
            and all(ctx[k] == remote[k] for k in ("space", "region"))
            and ctx["actor"] in remote["_tickets"]
        )
        cards.extend(extract({**remote, "now": ctx["now"]}, other, shared=True))
    return cards


def agreement(cards, card):
    return not any(retrieval.opposed(card, peer) for peer in cards)


def authority(ctx, card):
    if not card["shared"]:
        return ctx["_tickets"][ctx["actor"]]
    other, _ = ctx["_peers"][card["origin"]]
    return other["_tickets"][ctx["actor"]]


def active(ctx, usage, card, cards):
    return bool(
        card
        and ctx["basis"] == usage["basis"]
        and usage["source_grant"] == authority(ctx, card)
        and agreement(cards, card)
    )


def connections(ctx, state):
    for src in state.get("sources", []):
        visible = src in ctx.get("_peers", {})
        if visible or ctx["actor"] in ctx["admins"]:
            yield {
                "available": visible,
                "id": src if visible else None,
                "link": digest([state["scope"], src]),
            }


def review_queue(ctx, state):
    rows = []
    for key, item in state.get("cards", {}).items():
        live = item.get("live")
        pending = item.get("draft")
        issues = []
        if pending:
            issues.append(
                "退修"
                if pending.get("returned")
                else ("待复核" if valid(ctx, pending) else "依据已变化")
            )
        if live:
            if not valid(ctx, live):
                issues.append("停止引用")
            elif (
                instant(live["expires"]) - instant(ctx["now"])
            ).total_seconds() <= 7 * 86400:
                issues.append("七天内到期")
            if any(
                x["stamp"] == live["stamp"] and x.get("helpful") is False
                for x in state.get("usage", [])
            ):
                issues.append("有负反馈")
        if issues:
            rows.append({"key": key, "reasons": issues, "version": item["version"]})
    return rows


def visible(ctx, state):
    project(ctx, state)
    cards = pool(ctx, state)
    for card in cards:
        card["conflict"] = not agreement(cards, card)
    by_id = {c["stamp"]: c for c in cards}
    pipeline = []
    for key, item in state.get("cards", {}).items():
        draft = item.get("draft")
        base = {
            "key": key,
            "version": item["version"],
            "archived": len(item["history"]),
            "can_withdraw": bool(
                item.get("live")
                and not item["live"].get("withdrawn")
                and (
                    ctx["actor"] in ctx["admins"]
                    or item["live"]["author"] == ctx["actor"]
                )
            ),
        }
        if draft:
            base["can_check"] = valid(ctx, draft) and ctx["actor"] != draft["author"]
            base["stamp"] = draft["stamp"]
            if valid(ctx, draft) or (
                draft.get("returned") and valid(ctx, {**draft, "returned": False})
            ):
                base["preview"] = draft["data"]
                base["note"] = draft.get("returned")
            base["can_revise"] = ctx["actor"] == draft["author"]
        if not draft and item.get("live"):
            base["can_revise"] = (
                ctx["actor"] == item["live"]["author"] or ctx["actor"] in ctx["admins"]
            )
            if base["can_revise"] and valid(ctx, item["live"]):
                base["revision_input"] = item["live"]["data"]
        past = draft or item["live"]
        if not (base.get("preview") or base.get("revision_input")):
            base["replaceable"] = bool(
                (ctx["actor"] in ctx["admins"] or past["author"] == ctx["actor"])
                and not valid(ctx, past)
                and not past["proof"]
            )
        pipeline.append(base)
    actions = []
    for u in state.get("usage", []):
        if u["owner"] != ctx["actor"] or u["grant"] != ctx["_tickets"].get(
            ctx["actor"]
        ):
            continue
        live = active(ctx, u, by_id.get(u["stamp"]), cards)
        actions.append(
            {
                "id": u["id"],
                "current": live,
                "helpful": u.get("helpful"),
                "instruction": u["instruction"] if live else None,
                "outcome": u.get("outcome") if live else None,
            }
        )
    ready = ctx.get("_fulfil")
    return {
        "cards": cards,
        "pipeline": pipeline,
        "usage": actions,
        "queue": review_queue(ctx, state),
        "sources": list(connections(ctx, state)),
        "adopt": ready["stamp"]
        if ready
        and not any(c["stamp"] == ready["stamp"] for c in state.get("origins", []))
        else None,
        "explicit_selection": ctx.get("_generation", 0) >= 10,
        "ranker": callable(ctx.get("_ranker")),
        "last_check": state.get("check"),
    }


def revise(ctx, state, cmd):
    actor = ctx["actor"]
    cards = state.setdefault("cards", {})
    proof = None
    if cmd["action"] == "adopt":
        ensure(
            set(cmd) == {"action", "stamp", "role", "sector", "advice", "days", "share"}
        )
        source = ctx.get("_fulfil")
        ensure(
            source
            and source["stamp"] == cmd["stamp"]
            and not any(x["stamp"] == cmd["stamp"] for x in state.get("origins", []))
        )
        proof = source["stamp"]
        text = source["lesson"]
        data = {
            "title": source["title"],
            "topic": "履约复盘",
            "stance": "提示",
            "source": text,
            "start": 0,
            "quote": text,
            **{k: cmd[k] for k in ("role", "sector", "advice", "days", "share")},
        }
        validate(data)
        state.setdefault("origins", []).append({"stamp": proof})
    else:
        data = cmd["data"]
        validate(data)
    if cmd["action"] == "revise":
        ensure(set(cmd) == {"action", "data", "key", "version"})
        key = cmd["key"]
        item = cards[key]
        ensure(type(cmd["version"]) is int and item["version"] == cmd["version"])
        prior = item.get("draft") or item["live"]
        ensure(
            prior["author"] == actor
            or (
                actor in ctx["admins"]
                and (
                    not item.get("draft")
                    or not valid(ctx, {**prior, "returned": False})
                )
            )
        )
        proof = prior["proof"]
        if proof:
            ensure(
                ctx.get("_fulfil")
                and ctx["_fulfil"]["stamp"] == proof
                and data["quote"] == data["source"] == ctx["_fulfil"]["lesson"]
            )
        if item.get("draft"):
            item["history"].append(prior["stamp"])
    else:
        if not proof:
            ensure(set(cmd) == {"action", "data"})
        key = digest([state["scope"], data["title"], data["topic"], proof])[:24]
        ensure(key not in cards and len(cards) < 100)
        item = cards[key] = {"version": 0, "history": []}
    item["version"] += 1
    row = {
        "author": actor,
        "version": item["version"],
        "grant": ctx["_tickets"][actor],
        "basis": ctx["basis"],
        "created": ctx["now"],
        "expires": (instant(ctx["now"]) + timedelta(days=data["days"])).isoformat(),
        "proof": proof,
        "data": deepcopy(data),
    }
    row["stamp"] = digest([key, row])
    item["draft"] = row
    return {
        "key": key,
        "version": row["version"],
        "stamp": row["stamp"],
        "published": False,
    }


def _run(ctx, s, c):
    actor = ctx["actor"]
    action = c["action"]
    if action in ("adopt", "excerpt", "revise"):
        return revise(ctx, s, c)
    if action in ("publish_card", "return_card"):
        ensure(set(c) == {"action", "key", "stamp", "note"})
        item = s["cards"][c["key"]]
        draft = item["draft"]
        ensure(
            valid(ctx, draft)
            and draft["author"] != actor
            and c["stamp"] == draft["stamp"]
        )
        note = clean(c["note"])
        if action == "return_card":
            draft["returned"] = note
            return {"returned": True}
        if "live" in item:
            item["history"].append(item["live"]["stamp"])
        item["live"] = {
            **item.pop("draft"),
            "editor": actor,
            "checked": ctx["_tickets"][actor],
            "note": note,
            "approved_at": ctx["now"],
        }
        return {"published": True, "stamp": draft["stamp"]}
    if action == "withdraw_card":
        ensure(set(c) == {"action", "key", "stamp", "reason"})
        live = s["cards"][c["key"]]["live"]
        ensure(
            c["stamp"] == live["stamp"]
            and not live.get("withdrawn")
            and (live["author"] == actor or actor in ctx["admins"])
        )
        live["withdrawn"] = {
            "actor": actor,
            "at": ctx["now"],
            "reason": clean(c["reason"]),
        }
        return {"removed": True}
    if action in ("connect_source", "disconnect_source"):
        ensure(set(c) == {"action", "project"} and actor in ctx["admins"])
        links = s.setdefault("sources", [])
        if action == "connect_source":
            key = identifier(c["project"])
            ensure(
                key != ctx["project"]
                and len(links) < 3
                and key not in links
                and key in ctx.get("_peers", {})
            )
            links.append(key)
            pool(ctx, s)
        else:
            links.remove(
                next(oid for oid in links if digest([s["scope"], oid]) == c["project"])
            )
        return {"count": len(links)}
    if action == "compare_search":
        ensure(set(c) == {"action"})
        return retrieval.diagnostic()
    if action == "check_fifo":
        ensure(set(c) == {"action", "raw", "pin"})
        return quality.audit(c["raw"], c["pin"])
    if action == "record_check":
        ensure(actor in ctx["admins"] and set(c) == {"action", "raw", "pin"})
        report = quality.audit(c["raw"], c["pin"])
        s["check"] = {**report, "at": ctx["now"]}
        return s["check"]
    cards = pool(ctx, s)
    if action in (
        "find_cards",
        "pack_cards",
        "rank_cards",
        "local_rank",
        "order_selected",
    ):
        keys = {"action", "role", "query", "sector", "limit"}
        if action != "find_cards":
            keys |= {"budget", "reserve"}
        if action == "rank_cards":
            keys.add("selection")
        if action == "order_selected":
            ensure(ctx.get("_generation", 0) >= 10)
            keys.update(("stamp", "keys"))
        if action == "local_rank":
            ensure(ctx.get("_generation", 0) < 10)
            keys.add("stamp")
        ensure(set(c) == keys)
        hits = retrieval.search(cards, c["query"], c["role"], c["sector"], c["limit"])
        if action == "find_cards":
            # Keep explicit filters and the top-k list intact. Show opposing
            # extracts separately so an exclusion cannot conceal a conflict.
            keys = {r["key"] for r in hits}
            opposed = [
                row
                for row in cards
                if row["key"] not in keys
                and any(retrieval.opposed(hit, row) for hit in hits)
            ]
            return {
                "opposing": [r["key"] for r in opposed],
                "hits": hits,
                "abstained": not hits or any(r["conflict"] for r in hits),
            }
        pack = retrieval.evidence(hits, c["budget"], c["reserve"], min(10, c["limit"]))
        if ctx.get("_generation", 0) >= 10:
            pack["stamp"] = digest(
                [
                    pack["stamp"],
                    ctx["actor"],
                    ctx["_tickets"][ctx["actor"]],
                    ctx["basis"],
                    # Recheck both grants when an editor reuses a shared quote.
                    [(hit["stamp"], authority(ctx, hit)) for hit in hits],
                    *[
                        c[k]
                        for k in (
                            "query",
                            "role",
                            "sector",
                            "limit",
                            "budget",
                            "reserve",
                        )
                    ],
                ]
            )
        if action == "order_selected":
            import enterprise_order

            ensure(pack["available"] and pack["stamp"] == c["stamp"])
            limited = enterprise_order.selected(
                pack, clean(c["query"]), c["keys"], c["budget"], c["reserve"]
            )
            return enterprise_order.order(limited, ctx.get("_ranker"))
        if action == "local_rank":
            ensure(pack["stamp"] == c["stamp"])
            return quality.rank_local(pack, ctx.get("_ranker"))
        if action == "rank_cards":
            return quality.compare_rank(pack, c["selection"])
        return pack
    if action == "outcome":
        ensure(
            set(c) == {"action", "id", "helpful", "outcome", "proof"}
            and type(c["helpful"]) is bool
        )
        row = next(u for u in s["usage"] if u["id"] == c["id"])
        ensure(
            row["owner"] == actor
            and row["grant"] == ctx["_tickets"][actor]
            and row["basis"] == ctx["basis"]
            and "helpful" not in row
        )
        ensure(
            active(
                ctx, row, next(r for r in cards if r["stamp"] == row["stamp"]), cards
            )
        )
        ensure(
            re.fullmatch("[a-f0-9]{64}", c["proof"])
            and not any(u.get("proof") == c["proof"] for u in s["usage"])
        )
        row.update(
            helpful=c["helpful"],
            outcome=clean(c["outcome"]),
            proof=c["proof"],
            completed=ctx["now"],
        )
        return {"helpful": row["helpful"]}
    ensure(action in ("resolve_card", "use_card"))
    ensure(
        set(c)
        == (
            {"action", "key", "stamp"}
            | ({"instruction"} if action == "use_card" else set())
        )
    )
    row = next(r for r in cards if (r["key"], r["stamp"]) == (c["key"], c["stamp"]))
    if action == "resolve_card":
        return {"evidence": row}
    ensure(agreement(cards, row))
    source_grant = authority(ctx, row)
    use_id = digest(
        [row["stamp"], ctx["basis"], actor, ctx["_tickets"][actor], source_grant]
    )
    uses = s.setdefault("usage", [])
    ensure(len(uses) < 500 and not any(u["id"] == use_id for u in uses))
    uses.append(
        {
            "id": use_id,
            "source_grant": source_grant,
            "stamp": row["stamp"],
            "basis": ctx["basis"],
            "owner": actor,
            "grant": ctx["_tickets"][actor],
            "instruction": clean(c["instruction"]),
            "created": ctx["now"],
        }
    )
    return {"id": use_id, "approved": False}


def run(ctx, state, cmd):
    ensure(
        type(cmd) is dict
        and type(cmd.get("action")) is str
        and ctx["actor"] in ctx["_tickets"]
    )
    project(ctx, state)
    copy = deepcopy(state) or {
        "scope": digest([ctx["space"], ctx["region"], ctx["project"]])
    }
    try:
        result = _run(ctx, copy, cmd)
    except (StopIteration, TypeError, KeyError, IndexError) as exc:
        raise ValueError("invalid_reference") from exc
    if cmd["action"] not in READS:
        state.update(copy)
    if cmd["action"] in {
        "find_cards",
        "pack_cards",
        "rank_cards",
        "local_rank",
        "order_selected",
    }:
        result["request"] = {
            k: v
            for k, v in cmd.items()
            if k not in {"action", "selection", "stamp", "keys"}
        }
    return result


def sample():
    return {
        "title": "工单复验与客户确认",
        "topic": "工单关闭",
        "role": "服务",
        "sector": "通用",
        "stance": "禁止",
        "source": "先由其他同事复验。仅在客户确认后方可关单。",
        "quote": "仅在客户确认后方可关单。",
        "start": 9,
        "advice": "未取得客户确认前不得关单，复验合格后联系客户。",
        "days": 90,
        "share": False,
    }


def examples(ctx, s):
    out = []

    def add(label, action, **params):
        out.append({"label": label, "cmd": {"action": action, **params}})

    data = sample()
    data["start"] = data["source"].index(data["quote"])
    add("新建经验摘录", "excerpt", data=data)
    if s.get("adopt"):
        add(
            "从履约复盘提取",
            "adopt",
            stamp=s["adopt"],
            role="交付",
            sector="通用",
            days=60,
            share=False,
            advice="按复盘逐项核实交付凭据。",
        )
    add(
        "检索经验",
        "find_cards",
        query="关工单要客户点头吗",
        role="通用",
        sector="",
        limit=5,
    )
    for r in s["pipeline"]:
        key = r["key"]
        if r.get("can_check"):
            add("核准经验", "publish_card", key=key, stamp=r["stamp"], note="")
            add("退回补充", "return_card", key=key, stamp=r["stamp"], note="")
        if r.get("can_revise") and (r.get("preview") or r.get("revision_input")):
            add(
                "提交修订",
                "revise",
                key=key,
                version=r["version"],
                data=r.get("preview") or r.get("revision_input"),
            )
        elif r.get("replaceable"):
            add(
                "重新提交依据",
                "revise",
                key=key,
                version=r["version"],
                data={
                    **sample(),
                    "title": "",
                    "topic": "",
                    "source": "",
                    "quote": "",
                    "advice": "",
                    "start": 0,
                },
            )
    add("对照检索效果", "compare_search")
    return out
