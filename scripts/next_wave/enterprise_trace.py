"""Project-only evidence lookup and verification. Never index free-form project text."""

import re
from copy import deepcopy
from unicodedata import normalize

from enterprise_response import live, number, observer, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"ask", "page", "locate", "manifest"}
FIELDS = {
    "ask": "question stage",
    "page": "cursor",
    "locate": "id token",
    "pick": "stamp picks",
    "remove": "stamp id",
    "move": "stamp id direction",
    "submit": "stamp",
    "check": "stamp id token",
    "fix": "stamp id reason",
    "seal": "stamp",
    "manifest": "stamp",
    "withdraw": "reason",
}
PAGE = 5
MAX_LIST = 20
STAGES = {
    "scope": (
        "需求变更",
        "本项已核准，列入变更计价范围。",
        "核对计价清单和本次变更范围",
    ),
    "estimate": (
        "变更报价",
        "已登记客户接受本版报价。",
        "核对报价编号及接受记录，不据此确认付款",
    ),
    "signoff": (
        "变更验收",
        "本次整单已验收，含此条目。",
        "核对分项验收及签收版本，不据此确认回款",
    ),
    "variance": (
        "变更复盘",
        "本轮复盘已经独立复核。",
        "核对前后实测和复核记录，单项变化不代表因果",
    ),
}
TOPICS = {
    "scope": "范围蔓延",
    "rework": "返工",
    "dependency": "外部等待",
    "estimate": "估算偏差",
    "reuse": "资产复用",
    "stable": "预算持平",
}
FIXES = ("编号待核", "依据不足", "阶段不符")
CANCEL = ("依据更新", "重新选取", "停止交接")
INVALID = (KeyError, ValueError, TypeError, AttributeError, IndexError, OverflowError)
ALIASES = {
    "scope": r"范围|增项|变更(?!报价|验收|复盘|计价|交付|签收)|需求变更|改需求|改了什么|改了哪些|额外需求|新增|置换|追加|加功能|加需求|多做|改动|扩项|\b(?:scope|changes?|change requests?|extra work|add ons?)\b",
    "estimate": r"报价|议价|让价|计价|估价|询价|报过价|报了价|报没报价|这版价格|认价|定价|接受回执|客户接受|调价|折扣|让步|认可价格|价格确认|\b(?:quotes?|quotations?|pricing|estimates?|offer|price approval)\b",
    "signoff": r"验收|签收|签认|交付|缺陷|整改验收|交验|复验|复测|接收|签字|签了|签没签|收货|收了|验过没|验完没|验没验|\b(?:sign ?off|signed off|delivery|accepted|acceptance|handover|defects?)\b",
    "variance": r"复盘|复查结果|改进|改善|偏差|哪里吃亏|下次注意|踩坑|归因|返工|复核结果|经验|教训|复盘单|有没有好转|整改效果|\b(?:variance|lessons?|retrospective|rework|improvement|postmortem|post mortem)\b",
}
MATCH = {k: re.compile(v) for k, v in ALIASES.items()}
DENIED = re.compile(
    r"成本|毛利|金额|报价多少|多少钱|多少元|什么价|报的多少|价格是多少|几个钱|报多少|花了多少|总价|总额|单价|折扣率|费用|税费|回款|利润|净价|收入|营收|款项|到账|费率|报了多少|付款|人名|谁|名字|人员|联系人|负责人|电话|号码|邮箱|账号|地址|原文|原件|全文|原话|下载|导出|密钥|其他项目|其它项目|别的项目|别家|跨项目|所有项目|上个项目|隔壁项目|其他客户|其它客户|别的客户|跨客户|跨空间|[¥$€£@]|"
    r"\b(?:costs?|profit|revenue|margin|amount|how much|paid|money|payments?|cash|price(?! approval)|names?|who|owner|staff|phone|email|contact|raw|verbatim|transcript|original|download|export|other projects?|all projects?|another project|across projects?|other clients?)\b"
)
ALL = re.compile(
    r"全链|全流程|查全部|全部依据|所有依据|所有记录|各阶段|全部阶段|证据链|整个流程|项目进度|走到哪|做到哪|什么进度|各环节|\b(?:timeline|all stages|all evidence|full chain)\b"
)
NEG = re.compile(
    r"不看|不要|别看|排除|别查|不查|不含|无需|不用|不是|不问|不是问|无关|不包括|不要查|不想看|\b(?:not|without|except|exclude|excluding|skip|ignore|don't|do not)\b"
)
SPLIT = re.compile(
    r"[,;。!?]|而是|但(?:是)?|只看|只要|只查|只问|改查|\b(?:but|instead|only)\b"
)
LINE = re.compile(r"line-[1-9][0-9]{0,5}")
NUMBER = re.compile(
    r"(?:第\s*|\b(?:item|line|row|entry)\s*[#-]?\s*|条目\s*|编号\s*|#)([0-9]+|[一二三四五六七八九十两]+)(?![.][0-9])"
)
CN = "零一二三四五六七八九"


def _num(raw):
    if raw.isascii():
        return int(raw)
    raw = raw.replace("两", "二")
    if re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?", raw):
        a, b = raw.split("十")
        return CN.index(a or "一") * 10 + CN.index(b or "零")
    return CN.index(raw) if raw in CN and len(raw) == 1 else 0


def _query(q, stage):
    ensure(stage == "all" or stage in STAGES)
    value = normalize("NFKC", text(q, 180)).casefold().strip().replace("’", "'")
    if DENIED.search(value):
        return "private"
    if re.search(
        r"第\s*[0-9一二三四五六七八九十两]+\s*(?:步|次|阶段|轮|天|周|年|月)", value
    ):
        return "unknown"
    refs = []
    for match in NUMBER.finditer(value):
        n = _num(match[1])
        if not 1 <= n <= 999999:
            return "number"
        key = f"line-{n}"
        if key not in refs:
            refs.append(key)
    if len(refs) > 20:
        return "number"
    # Do not treat a malformed number or an unparsed range as a request for all rows.
    if re.search(r"\d", NUMBER.sub("", value)):
        return "number"
    value = value.replace("-", " ")
    yes, no = set(), set()
    broad = False
    for part in SPLIT.split(value):
        neg = NEG.search(part)
        if any(not neg or m.start() < neg.start() for m in ALL.finditer(part)):
            broad = True
        for key, matcher in MATCH.items():
            for m in matcher.finditer(part):
                if m[0] in ("accepted", "acceptance") and MATCH["estimate"].search(
                    part
                ):
                    continue
                if (neg and m.start() >= neg.end()) or part[m.end() :].startswith(
                    "无关"
                ):
                    no.add(key)
                else:
                    yes.add(key)
    if broad or (refs and not yes and not no):
        yes.update(STAGES)
    if not yes - no:
        return "unknown"
    selected = [k for k in STAGES if k in yes - no and stage in ("all", k)]
    if not selected:
        return "filter"
    return {"modules": selected, "refs": refs, "stage": stage, "broad": broad}


def _scope(c):
    return digest(["trace.1", c["region"], c["space"], c["project"]])


def _controllers(c):
    return c.get("_controllers") or set()


def _rows(c, *, handover=False):
    """Only identifiers generated by scope and a fixed vocabulary can leave this function."""
    catalog = {}
    tag = digest([_scope(c), c["basis"]])
    now = instant(c["now"])
    ids = None
    expiry = None
    for module, (title, conclusion, path) in STAGES.items():
        src = c.get("_" + module)
        if (
            not src
            or not isinstance(src, dict)
            or not isinstance(src.get("stamp"), str)
            or not src["stamp"]
        ):
            break
        try:
            if module == "variance":
                if not handover and c["actor"] not in _controllers(c):
                    break
                keys = ["all"]
            else:
                items = src["items"]
                ensure(type(items) is list and 1 <= len(items) <= 20)
                keys = [item["id"] for item in items]
                ensure(
                    all(LINE.fullmatch(x) for x in keys) and len(set(keys)) == len(keys)
                )
                ensure(ids is None or ids == keys)
                ids = keys
                deadline = instant(src["expires"])
                ensure(now < deadline and (expiry is None or deadline <= expiry))
                expiry = deadline
        except INVALID:
            break
        tag = digest([tag, module, src["stamp"], keys, expiry.isoformat()])
        if module == "variance":
            lessons = src.get("lessons", {})
            if isinstance(lessons, dict) and len(lessons) == 1:
                key, flag = next(iter(lessons.items()))
                if key in TOPICS and type(flag) is bool:
                    conclusion += (
                        " 受测分类为"
                        + TOPICS[key]
                        + "，"
                        + ("观察到改善。" if flag else "未观察到改善。")
                    )
                    tag = digest([tag, key, flag])
        for key in keys:
            ref = module + "." + key
            label = "整单" if key == "all" else "条目 " + key[5:]
            catalog[ref] = {
                "id": ref,
                "title": title + " · " + label,
                "module": module,
                "item": key,
                "fact": conclusion,
                "path": path,
                "expires": expiry.isoformat(),
                "version": tag[:12],
                "_proof": digest([tag, ref]),
            }
    return catalog


def _snapshot(c, rows):
    return digest(
        [
            _scope(c),
            c["basis"],
            c["actor"],
            c["_tickets"][c["actor"]],
            [v["_proof"] for v in rows.values()],
        ]
    )


def _card(c, row):
    return {
        **{k: v for k, v in row.items() if not k.startswith("_")},
        "token": digest([row["_proof"], c["actor"], c["_tickets"][c["actor"]]]),
    }


def _locate(c, rows, ref, token):
    row = rows.get(ref)
    ensure(row and token == _card(c, row)["token"])
    return row


def _empty(reason):
    return {"reason": reason, "cards": [], "count": 0}


def _search(c, rows, cmd):
    version = _snapshot(c, rows)
    if cmd["action"] == "ask":
        query = _query(cmd["question"], cmd["stage"])
        if isinstance(query, str):
            return _empty(query)
        pos = 0
    else:
        cursor = cmd["cursor"]
        query, pos = cursor["query"], number(cursor["pos"], 0, 100)
        if cursor["guard"] != digest([version, query, pos]):
            return _empty("changed")
    modules, refs = query["modules"], query["refs"]
    selected = [
        row
        for row in rows.values()
        if row["module"] in modules and (not refs or row["item"] in refs)
    ]
    if not selected:
        if modules == ["variance"] and refs:
            return _empty("aggregate")
        return _empty("missing" if not refs else "item")

    def cursor(start):
        if 0 <= start < len(selected):
            return {
                "query": query,
                "pos": start,
                "guard": digest([version, query, start]),
            }

    found = {r["item"] for r in selected}
    available = {r["module"] for r in selected}
    why = "全流程" if query["broad"] else ("编号核对" if refs else "问题命中")
    return {
        "cards": [
            {**_card(c, r), "why": why + " · " + STAGES[r["module"]][0]}
            for r in selected[pos : pos + PAGE]
        ],
        "count": len(selected),
        "offset": pos,
        "missing_items": len(set(refs) - found),
        "missing_modules": [
            STAGES[m][0]
            for m in modules
            if m not in available and not (refs and m == "variance")
        ],
        "aggregate_excluded": bool(refs and "variance" in modules),
        "current": cursor(pos),
        "prev": cursor(pos - PAGE),
        "next": cursor(pos + PAGE),
    }


def _seal(s):
    return digest({k: v for k, v in s.items() if k != "_seal"})


def _valid(c, s, rows):
    if not s.get("phase") or s["_scope"] != _scope(c) or s["_seal"] != _seal(s):
        return False
    return (
        s["_basis"] == c["basis"]
        and instant(s["_at"]) <= instant(c["now"])
        and live(c, s["_author"])
        and live(c, s["_reviewer"])
        and s["_author"]["by"] != s["_reviewer"]["by"]
        and all(rows.get(r["id"], {}).get("_proof") == r["_proof"] for r in s["items"])
        and (
            not any(r["id"] == "variance.all" for r in s["items"])
            or {s["_author"]["by"], s["_reviewer"]["by"]} <= _controllers(c)
        )
    )


def _participant(c, s):
    return c["actor"] in (s["_author"]["by"], s["_reviewer"]["by"])


def _reviewer(c):
    valid = [k for k in c["editors"] if k != c["actor"] and c["_tickets"].get(k)]
    for pool in (
        _controllers(c) if c["actor"] in _controllers(c) else (),
        c["admins"],
        valid,
    ):
        if match := next((k for k in valid if k in pool), None):
            return match
    return None


def _selected(s, ref):
    return next((x for x in s["items"] if x["id"] == ref), None)


def _bind(c, s, rows, cmd):
    picks = cmd["picks"]
    ensure(type(picks) is list and 1 <= len(picks) <= MAX_LIST)
    if not s.get("phase"):
        reviewer = _reviewer(c)
        ensure(reviewer)
        s.update(
            _scope=_scope(c),
            _basis=c["basis"],
            _author=observer(c),
            _reviewer=observer(c, reviewer),
            edition=s.get("edition", 0) + 1,
            phase="draft",
            items=[],
        )
    ensure(s["phase"] == "draft" and c["actor"] == s["_author"]["by"])
    ensure(len(s["items"]) + len(picks) <= MAX_LIST)
    for item in picks:
        ensure(set(item) == {"id", "token"})
        row = _locate(c, rows, item["id"], item["token"])
        ensure(not _selected(s, row["id"]))
        s["items"].append({"id": row["id"], "_proof": row["_proof"], "checked": False})
    if any(r["id"] == "variance.all" for r in s["items"]):
        ensure(s["_reviewer"]["by"] in _controllers(c))


def _edit(c, s, rows, cmd):
    action = cmd["action"]
    author = c["actor"] == s["_author"]["by"]
    if s["phase"] == "draft":
        ensure(author)
        if action == "submit":
            ensure(s["items"])
            s["phase"] = "review"
            return
        item = _selected(s, cmd["id"])
        ensure(item)
        i = s["items"].index(item)
        if action == "remove":
            s["items"].pop(i)
            return
        ensure(action == "move")
        j = i + number(cmd["direction"], -1, 1)
        ensure(i != j and 0 <= j < len(s["items"]))
        s["items"][i], s["items"][j] = s["items"][j], s["items"][i]
        return
    ensure(not author and s["phase"] == "review")
    if action == "seal":
        ensure(s["items"] and all(v["checked"] for v in s["items"]))
        s["phase"] = "sealed"
        return
    item = _selected(s, cmd["id"])
    ensure(item)
    if action == "fix":
        ensure(cmd["reason"] in FIXES)
        s["returned"] = {"id": item["id"], "reason": cmd["reason"]}
        s["items"].remove(item)
        s["phase"] = "draft"
        for v in s["items"]:
            v["checked"] = False
        return
    ensure(action == "check" and not item["checked"])
    _locate(c, rows, cmd["id"], cmd["token"])
    item["checked"] = True


def _can_withdraw(c, s):
    return c["actor"] in c["admins"] or (
        c["actor"] == s["_author"]["by"] and live(c, s["_author"])
    )


def _apply(c, s, rows, cmd):
    a = cmd["action"]
    serial = s.get("_serial", 0) + 1
    ensure(not c.get("readonly"))
    if s:
        ensure(s["_seal"] == _seal(s) and instant(s["_at"]) <= instant(c["now"]))
    if a == "withdraw":
        ensure(s.get("phase") and _can_withdraw(c, s) and cmd["reason"] in CANCEL)
        history = s.get("history", []) + [
            {"edition": s["edition"], "reason": cmd["reason"], "at": c["now"]}
        ]
        edition = s["edition"]
        s.clear()
        s.update(_scope=_scope(c), history=history, edition=edition)
    else:
        ensure(cmd["stamp"] == s.get("_seal", ""))
        if s.get("phase"):
            ensure(_participant(c, s) and _valid(c, s, rows))
        if a == "pick":
            _bind(c, s, rows, cmd)
        else:
            _edit(c, s, rows, cmd)
    s["_serial"] = serial
    s["_at"] = c["now"]
    s["_seal"] = _seal(s)


def bridge(c, s):
    try:
        if not s or s.get("phase") != "sealed":
            return None
        observer(c)
        # A third authorized recipient may receive the module and item key.
        # The original two controllers remain mandatory; no observation is exported.
        rows = _rows(c, handover=True)
        if (
            not _valid(c, s, rows)
            or not s["items"]
            or not all(i["checked"] for i in s["items"])
        ):
            return None
        items = [
            {k: rows[x["id"]][k] for k in ("id", "title", "module")} for x in s["items"]
        ]
        return {
            "stamp": s["_seal"],
            "items": items,
            "expires": min(
                instant(rows[x["id"]]["expires"]) for x in s["items"]
            ).isoformat(),
        }
    except INVALID:
        return None


def run(c, s, cmd):
    try:
        observer(c)
        ensure(not s or s["_scope"] == _scope(c))
        a = cmd["action"]
        fields = {"action", *FIELDS[a].split()}
        if a == "pick" and "cursor" in cmd:
            fields.add("cursor")
        ensure(set(cmd) == fields)
        rows = _rows(c)
        if a in ("ask", "page"):
            return _search(c, rows, cmd)
        if a == "locate":
            row = rows.get(cmd["id"])
            if not row or _card(c, row)["token"] != cmd["token"]:
                return _empty("changed")
            return {"card": _card(c, row)}
        if a == "manifest":
            handoff = bridge(c, s)
            ensure(handoff and handoff["stamp"] == cmd["stamp"] and _participant(c, s))
            return {"manifest": handoff}
        resume = {}
        if a == "pick" and "cursor" in cmd:
            # Restore the current page without storing the original question.
            resume = _search(c, rows, {"action": "page", "cursor": cmd["cursor"]})
            page_ids = {v["id"] for v in resume["cards"]}
            ensure(page_ids and all(v["id"] in page_ids for v in cmd["picks"]))
        work = deepcopy(s)
        _apply(c, work, rows, cmd)
        s.clear()
        s.update(work)
        return {"action": a, **resume}
    except INVALID:
        raise ValueError("invalid_trace_operation") from None


def _coverage(s, rows):
    selected = {i["id"] for i in s["items"]}
    keys = dict.fromkeys(rows[i["id"]]["item"] for i in s["items"])
    return [
        {
            "item": key,
            "stages": [
                {
                    "module": m,
                    "status": "已选"
                    if m + "." + key in selected
                    else "可补选"
                    if m + "." + key in rows
                    else "无有效依据",
                }
                for m in ("scope", "estimate", "signoff")
            ],
        }
        for key in keys
        if key != "all"
    ]


def visible(c, s):
    observer(c)
    ensure(not s or s["_scope"] == _scope(c))
    rows = _rows(c)
    view = {
        "phase": "empty",
        "stamp": s.get("_seal", ""),
        "available": {k: sum(r["module"] == k for r in rows.values()) for k in STAGES},
        "history": deepcopy(s.get("history", [])) if c["actor"] in c["admins"] else [],
        "can_pick": bool(rows and _reviewer(c) and not c.get("readonly")),
    }
    if not s.get("phase"):
        return view
    view["can_withdraw"] = _can_withdraw(c, s)
    view["can_pick"] = False
    if not _participant(c, s):
        return {**view, "phase": "restricted", "stamp": ""}
    if not _valid(c, s, rows):
        return {**view, "phase": "stale", "stamp": ""}
    author = s["_author"]["by"] == c["actor"]
    return {
        **view,
        "edition": s["edition"],
        "phase": s["phase"],
        "owner": author,
        "can_pick": bool(
            author
            and s["phase"] == "draft"
            and len(s["items"]) < MAX_LIST
            and not c.get("readonly")
        ),
        "items": [
            {**_card(c, rows[i["id"]]), "checked": i["checked"]} for i in s["items"]
        ],
        "coverage": _coverage(s, rows),
        "returned": deepcopy(s.get("returned")),
        "reviewer_admin": s["_reviewer"]["by"] in c["admins"],
    }


def examples(c, v):
    options = []
    stamp = v["stamp"]

    def add(label, action, **fields):
        if not c.get("readonly") or action in READS:
            options.append({"label": label, "cmd": {"action": action, **fields}})

    add("查证项目", "ask", question="", stage="all")
    if v["phase"] == "draft" and v["owner"] and v["items"]:
        add("提交逐项核验", "submit", stamp=stamp)
    if (
        v["phase"] == "review"
        and not v["owner"]
        and all(x["checked"] for x in v["items"])
    ):
        add("固定交接依据", "seal", stamp=stamp)
    if v["phase"] == "sealed":
        add("生成核验清单", "manifest", stamp=stamp)
    if v.get("can_withdraw"):
        add("撤回核验清单", "withdraw", reason=CANCEL[0])
    return options
