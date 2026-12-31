"""Change-order review. Never recognise revenue or publish project evidence to peers."""

import re
import unicodedata
from copy import deepcopy
from datetime import timedelta

from enterprise_library import clean
from enterprise_response import CURRENCIES, live, number, observer, strip
from forecast_io import ensure, instant
from guarded import digest

COMMANDS = {
    "open": "source",
    "allocate": "stamp item cause amount proof",
    "remove": "stamp index reason",
    "assign": "stamp owner due remedy metric subject",
    "measure": "stamp before after evidence",
    "review": "stamp approve share reason",
    "withdraw": "stamp reason",
    "report": "stamp",
    "learn": "question role",
}
READS = {"report", "learn"}
LIMIT = 10**12
# Codes are the entire cross-project vocabulary. Never pass a project string through.
CAUSES = {
    "scope": (
        "范围蔓延",
        "合同之外|合同外|扩围|扩项|范围外|临时增加|塞需求|没收钱|免费加|没收费|新增需求|新增功能|白做|增项|额外|顺手做|超出合同|加项|赠送|加几个|多做|超范围|追加|白干|免费|无偿|加需求|加功能|scope creep|outside the agreed scope|outside scope|out of scope|extra work|free work|add ons|unpaid|at no charge|additional requests",
        "把原合同和追加清单分列，请客户确认哪些需要重新报价。",
    ),
    "rework": (
        "重复返工",
        "整改|验收没过|没通过|又测|反复修|再测|返工|改了又改|重做|缺陷|打回|复测|返修|返厂|重测|重新验收|修了几轮|修复|bug|rework|redo|defect|defects|retest|retesting|fixes|bugs|failed acceptance|tested again",
        "拿出首次失败的样本，重跑同一验收条件后再签认。",
    ),
    "dependency": (
        "外部依赖",
        "干等|没准备好|外部系统|合作方|合作伙伴|供应商|协作方|等待|排队|external blocker|等甲方|卡在客户|接口没|等接口|等客户|卡在接口|第三方|外协|上游|联调|vendor|blocked|dependency|integration|waiting|delayed by|supplier|third party",
        "在排期前确认接口交付人、依赖日期和超期替代方案。",
    ),
    "estimate": (
        "估算偏差",
        "人日|人天|工作量|估算|estimate|estimated|超时费|预估|人力|估多|漏估|少算|低估|估少|漏算|工时|估时|估价|估错|underestimate|underestimated|effort|hours|labor|labour|man days|person days|underquoted",
        "把固定启动投入和按站点增加的工时拆开重算。",
    ),
    "reuse": (
        "资产复用",
        "复用|节省|省工|自动化|通用模块|成熟组件|现成组件|接着用|starter kit|省下|节约|模板|沿用|套用|脚本|existing connector|existing component|saved by|reuse|automation|template|saved time|reused|reusing|saving time",
        "核实已复用组件的适用条件，并保留人工复核样本。",
    ),
    "stable": (
        "符合预算",
        "偏差为零|偏差是零|完全一样|没多花也没|刚好用了|持平|无差额|等于预算|刚好够用|match the budget|zero variance|没超没省|与预算一致|按预算|on budget|break even|within budget|as estimated",
        "保留报价与实耗对照样本，避免用一次持平推断长期收益。",
    ),
}
ROLES = {
    "销售": "跟客户澄清",
    "售前": "在方案评审确认",
    "交付": "在下一轮验收检查",
    "服务": "在复验工单记录",
}
METRICS = {"返工分钟", "等待分钟", "超出预算的工时", "未达标条目数"}
NEGATION = re.compile(
    r"不用|除去|不含|别看|不考虑|不谈|不想看|不是|并非|不要|不看|排除|不涉及|没有|也没|没出现|不查|先别|不要再|不需要|无需|无关|\b(?:not|without|exclude|no|didn't|don't|did not|never)\b"
)
BREAK = re.compile(r"[,，。;；!！?？\n]|而是|但是|只看|\b(?:but|instead)\b")


def pattern(alias):
    return (
        re.escape(alias)
        if not alias.isascii()
        else r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
    )


TERMS = {
    k: re.compile("|".join(pattern(a) for a in (label, *terms.split("|"))))
    for k, (label, terms, _) in CAUSES.items()
}


def intent(q):
    question = unicodedata.normalize("NFKC", clean(q, 160)).casefold().replace("-", " ")
    # A zero fee expresses scope, unlike a negated request. Hours can also
    # describe reuse or rework without referring to an estimate.
    question = re.sub(r"\bno (?:extra )?(?:charge|cost)\b", "free work", question)
    question = question.replace("有没有", "有无").replace("没多花也没节省", "持平")
    include, exclude = set(), set()
    estimate_evidence = False
    for clause in BREAK.split(question):
        neg = NEGATION.search(clause)
        for key, regex in TERMS.items():
            for m in regex.finditer(clause):
                if (
                    re.search(r"排除掉|不考虑$", clause[m.end() :])
                    or (neg and m.start() >= neg.end())
                    or clause[m.end() :].startswith("无关")
                ):
                    exclude.add(key)
                else:
                    include.add(key)
                    if key == "estimate" and m[0] not in {
                        "effort",
                        "hours",
                        "工时",
                        "人天",
                        "人日",
                    }:
                        estimate_evidence = True
    matches = include - exclude
    if matches.intersection({"reuse", "rework"}) and not estimate_evidence:
        matches.discard("estimate")
    return matches


ROLE_CHECKS = {
    "销售": {
        "scope": "先问清客户愿不愿意另签，未核准前保留原承诺。",
        "rework": "核对原承诺中的验收标准，再约客户复核。",
        "estimate": "请售前重新拆分工作量后再讨论让价。",
        "dependency": "请客户确认外部接口负责人和可用日期。",
        "reuse": "把可沿用的部分与新购服务分开向客户说明。",
        "stable": "确认成本持平是否伴随额外承诺或延期。",
    },
    "售前": {
        "scope": "在需求对照表标出原条款和新增边界。",
        "rework": "复核首次失败的指标和测试条件。",
        "estimate": "补算多站点适配工时和跨团队沟通成本。",
        "dependency": "把接口版本、样例和到位日期写进实施前提。",
        "reuse": "比较组件版本、部署环境和授权范围。",
        "stable": "核准估算假设在新客户现场是否仍成立。",
    },
    "交付": {
        "scope": "新工单关联变更编号，未签项目先排除在交付包外。",
        "rework": "锁定修复版本和原样本，独立复测。",
        "estimate": "分开登记正常实施、等待与返工工时。",
        "dependency": "登记阻塞开始时间，超过窗口后按计划升级。",
        "reuse": "实测部署时长，单独记录适配及回归投入。",
        "stable": "对照估算逐项核销，防止正负差额抵消。",
    },
    "服务": {
        "scope": "核实保内范围，把新增需求转给客户负责人。",
        "rework": "保留原工单，复验及客户确认后再关闭。",
        "estimate": "核对重复工单是否漏计排障工时。",
        "dependency": "标明等待外部支持的时间及下次跟踪人。",
        "reuse": "在知识条目写明有效版本和失效条件。",
        "stable": "核对是否还有未关工单需要预留成本。",
    },
}


def learn(pool, question, role):
    ensure(role in ROLES)
    cards = []
    matched = sorted(intent(question))
    for k in matched:
        votes = [row[k] for row in pool["projects"] if k in row]
        if votes:
            count = sum(votes)
            cards.append(
                {
                    "cause": k,
                    "label": CAUSES[k][0],
                    "projects": len(votes),
                    "improved": count,
                    "unchanged": len(votes) - count,
                    "action": ROLES[role] + " · " + ROLE_CHECKS[role][k],
                    "check": CAUSES[k][2],
                }
            )
    return {
        "matched": [CAUSES[k][0] for k in matched],
        "cards": sorted(cards, key=lambda v: -v["projects"]),
        "limited": pool["limited"],
    }


def rate(n, d):
    return (1 if n >= 0 else -1) * ((abs(n) * 10000 + d // 2) // d) if d else None


def costs(source):
    total, cost, actual = (
        number(source[k], 0, LIMIT) for k in ("total", "cost", "actual")
    )
    ensure(source["currency"] in CURRENCIES)
    return {
        "planned": total - cost,
        "gross": total - actual,
        "delta": actual - cost,
        "impact": cost - actual,
        "planned_bp": rate(total - cost, total),
        "gross_bp": rate(total - actual, total),
        "loss": max(0, actual - total),
        "free": not total,
    }


def namespace(c):
    return digest(["variance.1", c["space"], c["region"], c["project"]])


def audience(c):
    return digest([[v, c["_tickets"].get(v)] for v in sorted(c["_controllers"])])


def valid(c, r):
    return bool(
        r
        and r.get("_audience") == audience(c)
        and not r.get("withdrawal")
        and c.get("_signoff") == r["source"]
        and c["basis"] == r["basis"]
        and instant(r["updated"]) <= instant(c["now"]) < instant(r["source"]["expires"])
        and all(
            live(c, a)
            for a in (
                r["author"],
                r.get("plan", {}).get("owner", r["author"]),
                *[
                    v["reviewer"]
                    for v in r["attempts"]
                    if "reviewer" in v and v["approved"]
                ],
            )
        )
    )


def phase(c, r):
    if not r:
        return "empty"
    if r.get("withdrawal"):
        return "withdrawn"
    if not valid(c, r):
        return "stale"
    if not r.get("plan"):
        return "draft"
    if not r["attempts"]:
        return "assigned"
    last = r["attempts"][-1]
    if "approved" not in last:
        return "submitted"
    return "closed" if last["approved"] else "returned"


def active(r):
    return [a for a in r["lines"] if "removal" not in a]


def gap(r):
    return costs(r["source"])["delta"] - sum(a["amount"] for a in active(r))


def bridge(c, s):
    if not s or s.get("space_key") != namespace(c):
        return None
    r = s["rounds"][-1]
    if phase(c, r) != "closed":
        return None
    trial = r["attempts"][-1]
    lessons = (
        {r["plan"]["subject"]: trial["after"] < trial["before"]}
        if trial["share"]
        else {}
    )
    return {"stamp": digest(r), "lessons": lessons}


def proof_key(value):
    text = unicodedata.normalize("NFKC", clean(value)).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def run(c, s, cmd):
    who = observer(c)
    action = cmd["action"]
    ensure(
        type(action) is str
        and action in COMMANDS
        and set(cmd) == {"action", *COMMANDS[action].split()}
    )
    ensure(not s or s["space_key"] == namespace(c))
    if action == "learn":
        if c.get("_generation", 14) >= 15:
            from enterprise_finder import search

            return search(c, cmd["question"], cmd["role"])
        return learn(
            c.get("_lessons", {"projects": [], "limited": False}),
            cmd["question"],
            cmd["role"],
        )
    ensure(c["actor"] in c["_controllers"])
    now = instant(c["now"])
    rounds = s.get("rounds", [])
    row = deepcopy(rounds[-1]) if rounds else {}
    p = phase(c, row)
    if action == "open":
        ensure(p in ("empty", "withdrawn", "stale") and len(rounds) < 20)
        source = c.get("_signoff")
        ensure(
            source
            and source["stamp"] == cmd["source"]
            and now < instant(source["expires"])
            and source["items"]
        )
        costs(source)
        ensure(not row or instant(row["updated"]) <= now)
        rounds = [
            *rounds,
            {
                "source": deepcopy(source),
                "_audience": audience(c),
                "author": who,
                "basis": c["basis"],
                "updated": c["now"],
                "attempts": [],
                "lines": [],
            },
        ]
        s.update(space_key=namespace(c), rounds=rounds)
        return
    ensure(p not in ("empty", "withdrawn", "stale") and cmd["stamp"] == digest(row))
    author = who["by"] == row["author"]["by"]
    if action == "report":
        ensure(p == "closed")
        return {
            "report": dict(
                version=digest(row),
                internal=True,
                **costs(row["source"]),
                record=strip(row),
            )
        }
    if action == "withdraw":
        ensure(author or c["actor"] in c["admins"])
        row["withdrawal"] = dict(who, reason=clean(cmd["reason"]))
    elif action == "allocate":
        ensure(p == "draft" and author and len(row["lines"]) < 100)
        item, cause = cmd["item"], cmd["cause"]
        ensure(item in {a["id"] for a in row["source"]["items"]} and cause in CAUSES)
        amount = number(cmd["amount"], -LIMIT, LIMIT)
        ensure((amount == 0) == (cause == "stable"))
        ensure(
            not any(
                (a["item"], a["cause"]) == (item, cause)
                or proof_key(a["proof"]) == proof_key(cmd["proof"])
                or "stable" in (a["cause"], cause)
                for a in active(row)
            )
        )
        row["lines"].append(
            {
                "item": item,
                "cause": cause,
                "amount": amount,
                "proof": clean(cmd["proof"]),
                "at": c["now"],
            }
        )
    elif action == "remove":
        ensure(p == "draft" and author)
        line = row["lines"][number(cmd["index"], 0, len(row["lines"]) - 1)]
        ensure("removal" not in line)
        line["removal"] = dict(who, reason=clean(cmd["reason"]))
    elif action == "assign":
        ensure(p == "draft" and author and active(row) and gap(row) == 0)
        ensure(
            now < instant(cmd["due"]) < instant(row["source"]["expires"])
            and cmd["metric"] in METRICS
            and cmd["subject"] in {a["cause"] for a in active(row)}
        )
        owner = observer(c, cmd["owner"])
        ensure(
            owner["by"] == cmd["owner"]
            and owner["by"] in c["_controllers"]
            and c["_controllers"] - {owner["by"], who["by"]}
        )
        row["plan"] = {
            "owner": owner,
            "metric": cmd["metric"],
            "subject": cmd["subject"],
            "due": cmd["due"],
            "remedy": clean(cmd["remedy"]),
        }
    elif action == "measure":
        ensure(
            p in ("assigned", "returned")
            and c["actor"] == row["plan"]["owner"]["by"]
            and len(row["attempts"]) < 20
        )
        evidence = clean(cmd["evidence"])
        ensure(
            all(
                proof_key(a["evidence"]) != proof_key(evidence) for a in row["attempts"]
            )
        )
        before, after = (number(cmd[k], 0, 10**8) for k in ("before", "after"))
        ensure(not row["attempts"] or row["attempts"][0]["before"] == before)
        row["attempts"].append(
            dict(
                who,
                before=before,
                after=after,
                evidence=evidence,
                late=now > instant(row["plan"]["due"]),
            )
        )
    else:
        ensure(
            p == "submitted" and not author and c["actor"] != row["plan"]["owner"]["by"]
        )
        ensure(
            type(cmd["approve"]) is bool
            and type(cmd["share"]) is bool
            and (cmd["approve"] or not cmd["share"])
        )
        row["attempts"][-1].update(
            reviewer=who,
            approved=cmd["approve"],
            share=cmd["share"],
            reason=clean(cmd["reason"]),
        )
    row["updated"] = c["now"]
    rounds[-1] = row


def visible(c, s):
    observer(c)
    ensure(not s or s["space_key"] == namespace(c))
    if c["actor"] not in c["_controllers"]:
        return {
            "phase": "restricted" if c.get("_signoff") or s else "empty",
            "available": None,
            "roles": list(ROLES),
        }
    rows = s.get("rounds", [])
    r = rows[-1] if rows else {}
    status = phase(c, r)

    # A new signoff draft or a reassigned person cannot inherit private
    # evidence. Preserve cycle count without leaking the former title or reason.
    def can_show(i):
        return (
            i.get("_audience") == audience(c)
            and c.get("_signoff") == i["source"]
            and i["basis"] == c["basis"]
            and instant(i["updated"])
            <= instant(c["now"])
            < instant(i["source"]["expires"])
        )

    state = {
        "phase": status,
        "current": strip(r) if r and can_show(r) else {},
        "stamp": digest(r),
        "available": c.get("_signoff"),
        "causes": {k: a[0] for k, a in CAUSES.items()},
        "metrics": sorted(METRICS),
        "roles": list(ROLES),
        "history": [
            {
                "updated": i["updated"],
                "title": i["source"]["title"] if can_show(i) else "先前轮次",
                "reason": i.get("withdrawal", {}).get("reason", "依据更新")
                if can_show(i)
                else "依据更新",
            }
            for i in rows[:-1]
        ],
    }
    if state["current"]:
        state.update(
            costs(r["source"]),
            gap=gap(r),
            late=bool(
                r.get("plan")
                and instant(c["now"]) > instant(r["plan"]["due"])
                and state["phase"] in ("assigned", "returned")
            ),
        )
    return state


def examples(c, v):
    items = []

    def add(label, a, **extra):
        items.append({"label": label, "cmd": dict(action=a, stamp=v["stamp"], **extra)})

    p = v["phase"]
    if p in ("empty", "restricted", "withdrawn", "stale"):
        if v["available"]:
            items.append(
                {
                    "label": "从验收单开始复盘",
                    "cmd": {"action": "open", "source": v["available"]["stamp"]},
                }
            )
    else:
        r = v["current"]
        mine = r["author"]["by"] == c["actor"]
        if mine or c["actor"] in c["admins"]:
            add("撤回复盘", "withdraw", reason="")
        if p == "draft" and mine:
            add(
                "登记差额",
                "allocate",
                item=r["source"]["items"][0]["id"],
                cause="rework" if v["gap"] else "stable",
                amount=v["gap"],
                proof="",
            )
            if active(r):
                add(
                    "移除归因",
                    "remove",
                    index=next(
                        i for i, a in enumerate(r["lines"]) if not a.get("removal")
                    ),
                    reason="",
                )
                if v["gap"] == 0:
                    now = instant(c["now"])
                    due = min(
                        now + timedelta(days=3),
                        instant(r["source"]["expires"]) - timedelta(seconds=1),
                    )
                    if due > now:
                        add(
                            "由我跟进整改",
                            "assign",
                            owner=c["actor"],
                            metric="返工分钟",
                            subject=active(r)[0]["cause"],
                            due=due.isoformat(),
                            remedy="",
                        )
        if p in ("assigned", "returned") and r["plan"]["owner"]["by"] == c["actor"]:
            add(
                "提交实测",
                "measure",
                before=r["attempts"][0]["before"] if r["attempts"] else 0,
                after=0,
                evidence="",
            )
        if p == "submitted" and not mine and r["plan"]["owner"]["by"] != c["actor"]:
            add("复核结果", "review", approve=True, share=False, reason="")
        if p == "closed":
            add("生成内部复盘单", "report")
    items.append(
        {
            "label": "查找同类经验",
            "cmd": {"action": "learn", "role": "售前", "question": ""},
        }
    )
    return [i for i in items if not c.get("readonly") or i["cmd"]["action"] in READS]
