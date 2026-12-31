"""Synthetic cross-project suggestion experiment. No production data or model."""

import json
from collections import Counter

from enterprise_finder import search
from forecast_io import ensure
from test_enterprise_reliable import Site

# Two distinct, invented expressions for each concept, taught to both sources.
# The third expression for each concept is deliberately never taught.
TERMS = (
    ("杉桥回环", "交付", "rework"),
    ("青瓦折线", "交付", "rework"),
    ("纸舟泊岸", "售前", "dependency"),
    ("松果候风", "售前", "dependency"),
)
FULL = [{"rework": True}, {"rework": False}, {"dependency": True}]
PARTIAL = [{"rework": False}]


def _teach(site, term, role, cause, suffix):
    key = site.propose(term, role=role, expected=cause)
    site.samples(key, term + suffix, term + "彩排")
    checked = site.act("check", key=key)["result"]["evaluation"]
    ensure(not checked["errors"])
    site.act("submit", key=key)
    site.act("decide", "admin", key)
    for who in ("editor", "admin"):
        site.act("report", who, key)
    site.act("promote", "admin", key)
    return key


def _cases():
    for term, role, cause in TERMS:
        yield "new_sentence", role, f"今天接手的单子里有{term}，下一步先做什么", cause
        yield "new_sentence", role, f"轮到我们处理{term}了，有什么经验", cause
        yield "exception", role, f"下午只做{term}彩排", None
        yield "other_role", "销售", f"这次碰上{term}了", None
        yield "negated", role, f"不要查{term}", None
        yield "definition", role, f"{term}是什么意思", None
        # Same spelling in an unrelated domain. These are not training exceptions.
        yield "homonym", role, f"晚会节目{term}第几个上场", None
    yield "two_aliases", "交付", "杉桥回环或者青瓦折线碰到了怎么办", "rework"
    yield "two_aliases", "售前", "纸舟泊岸也叫松果候风该怎么办", "dependency"
    yield "untaught", "交付", "这笔单子碰上云梯回航怎么办", "rework"
    yield "untaught", "售前", "这次又是竹帆停泊该怎么处理", "dependency"


def _measure(target, peers, lessons):
    ctx = {
        **target.ctx("other"),
        "_calibration": target.bridge("other"),
        "_suggestions": peers,
        "_lessons": {"projects": lessons, "limited": False},
    }
    total = Counter()
    groups = {}
    for kind, role, question, expected in _cases():
        result = search(ctx, question, role)
        guide = result["guidance"]
        options = guide["options"] if guide["origin"] == "peers" else []
        ensure(not any(p["source"] in str(result) for p in peers))
        ensure(not (options and (result["routes"] or result["cards"])))
        state = "no_prompt"
        if options:
            ensure(len(options) == 1 and guide["question"])
            state = "correct_prompt" if options == [expected] else "wrong_prompt"
            # Counterfactual: accept every prompt, including mistakes. Never use
            # the answer key to choose a category or skip a poor suggestion.
            confirmed = search(ctx, "", role, options)
            if confirmed["cards"]:
                (card,) = confirmed["cards"]
                ensure(card["cause"] == options[0])
                votes = [row[card["cause"]] for row in lessons if card["cause"] in row]
                ensure(
                    card["projects"] == len(votes) and card["improved"] == sum(votes)
                )
                total["cards_if_confirmed"] += 1
                total["wrong_cards_if_confirmed"] += int(state == "wrong_prompt")
            else:
                ensure(confirmed["status"] == "no_evidence")
                total["no_evidence_if_confirmed"] += 1
        total["cases"] += 1
        total["positives"] += int(bool(expected))
        total["cards_before_confirmation"] += len(result["cards"])
        total["unrecognized"] += int(
            bool(expected) and not options and not result["routes"]
        )
        total[state] += 1
        groups.setdefault(kind, Counter())[state] += 1
    return {
        **{
            key: total[key]
            for key in (
                "cases",
                "positives",
                "correct_prompt",
                "wrong_prompt",
                "unrecognized",
                "cards_before_confirmation",
                "cards_if_confirmed",
                "wrong_cards_if_confirmed",
                "no_evidence_if_confirmed",
            )
        },
        "by_kind": groups,
    }


def experiment():
    a, b = Site("source-a"), Site("source-b")
    full, partial = Site("target-full"), Site("target-partial")
    sites = (a, b, full, partial)
    ensure(len({x.ctx()["project"] for x in sites}) == len(sites))
    for site in sites:
        site.grants = {actor: site.name + "-" + actor for actor in site.grants}
    pending = []
    for term, role, cause in TERMS:
        key = _teach(a, term, role, cause, "排查")
        a.act("share", key=key)
        a.act("share", "admin", key)
        key = _teach(b, term, role, cause, "处置")
        b.act("share", key=key)
        pending.append(key)
    ensure(a.source() and not b.source())
    targets = {"full": (full, FULL), "partial": (partial, PARTIAL)}

    def compare(peers):
        return {k: _measure(t, peers, pool) for k, (t, pool) in targets.items()}

    control = compare([])
    ensure(compare([a.source()]) == compare([a.source()] * 2) == control)
    for key in pending:
        b.act("share", "admin", key)
    peers = [a.source(), b.source()]
    ensure(peers[0]["source"] != peers[1]["source"])
    shared = compare(peers)
    for name in targets:
        ensure(shared[name]["correct_prompt"] > control[name]["correct_prompt"])
        ensure(not shared[name]["cards_before_confirmation"])
        for group in ("exception", "other_role", "negated", "definition", "homonym"):
            ensure(shared[name]["by_kind"][group] == {"no_prompt": len(TERMS)})
    # Match the positive sentence exactly apart from one changed condition.
    # A neutral sentence alone could be blocked by the work-context gate.
    for term, role, _ in TERMS:
        question = f"今天接手的单子里有{term}，下一步先做什么"
        ctx = {
            **full.ctx("other"),
            "_suggestions": peers,
            "_lessons": {"projects": FULL, "limited": False},
        }
        ensure(search(ctx, question, role)["guidance"]["origin"] == "peers")
        for negative, who in (
            (question, "销售"),
            (question.replace(term, term + "彩排"), role),
        ):
            result = search(ctx, negative, who)
            ensure(result["guidance"]["origin"] != "peers" and not result["cards"])
    ensure(
        shared["full"]["cards_if_confirmed"] > shared["partial"]["cards_if_confirmed"]
    )
    ensure(shared["partial"]["no_evidence_if_confirmed"] > 0)
    # Re-read the live source instead of reusing earlier suggestions after withdrawal.
    for key in pending:
        b.act("unshare", "admin", key)
    ensure(not b.source() and b.bridge() and not full.s and not partial.s)
    withdrawn = compare([x.source() for x in (a, b) if x.source()])
    ensure(withdrawn == control)

    # Separate probes: distinct aliases cannot be pooled as votes for one
    # phrase. Likewise a shared spelling with conflicting meanings is unsafe.
    for site, synonym, cause in ((a, "秋山转舵", "rework"), (b, "远湾回舟", "scope")):
        for term, expected in ((synonym, "rework"), ("新荷移枝", cause)):
            key = _teach(site, term, "交付", expected, "追踪")
            site.act("share", key=key)
            site.act("share", "admin", key)
    refreshed = [a.source(), b.source()]
    for term in ("秋山转舵或远湾回舟", "新荷移枝"):
        query = f"今天接手的单子里有{term}，下一步先做什么"
        ctx = {
            **full.ctx("other"),
            "_suggestions": refreshed,
            "_lessons": {"projects": FULL, "limited": False},
        }
        result = search(ctx, query, "交付")
        ensure(result["guidance"]["origin"] != "peers" and not result["cards"])
    ensure(not full.s and not partial.s)
    return {
        "synthetic": True,
        "real_participants": 0,
        "production_approved": False,
        "confirmation_policy": "simulate accepting every peer suggestion, including errors",
        "distinct_queries": len({text for _, _, text, _ in _cases()}),
        "without_sharing": control,
        "one_source_equals_control": True,
        "duplicate_source_equals_control": True,
        "with_sharing": shared,
        "after_unshare_equals_control": True,
        "role_and_exception_checked_in_work_context": True,
        "different_phrases_not_pooled": True,
        "conflicting_meanings_blocked": True,
    }


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2, ensure_ascii=False))
