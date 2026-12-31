"""Request-local entity resolution and prerequisite propagation for handovers."""

import re
from dataclasses import dataclass, field

import enterprise_lifecycle as life
from enterprise_frames import parse

# Only resolve ordinal references against a stable pair, never a model rank.
_ORDINAL = re.compile(
    r"(?:前者|后者|[前后]一?[件个条项种家份]|第[一二12][件个条项种家份])(?!月|周|季度|工作日|班)"
)
_BOTH = re.compile(r"都|全部|两[家方个份项边]|一并|全数|均|一起")
_EITHER = re.compile(
    r"任选|任[一意]|二选一|其中一个|其中之一|随便哪|哪[家个]先|有一个就|或.{1,8}即可"
)
_INTERNAL = re.compile(
    r"等(?:待|着)?(?:我们|我方|我司|咱们)|(?:我们|我方|我司|咱们|内部|项目组|团队|研发).{0,6}"
    r"(?:负责|漏发|没(?:有)?[提交给发开批]|未[提交给发开批]|尚未[提交给发开批])"
)
_SUPPLIER = re.compile(
    life.OWNER.pattern
    + r"|合作方|伙伴|供应方|另一家公司|承建方|平台方|信息部|外协方|运营方|主管部门"
)
_ITEM = re.compile(
    "口令|凭据|沙箱|批文|域名|专线|测试码|字段表|样品|数据包|签名|脚本|手册|文档|授权书|测试环境|访问许可|入场证|"
    + life.ACCESS.pattern
)
_ANAPHORA = re.compile(
    "该[方项]|那边|对面|那[一份个项]|他[们俩]|它|这[一份个项]|此[项事]|上述|对方|这边"
)
_WAIT = re.compile(
    r"欠着|没(?:有)?(?:给|发|开|补|交|批|到|放行|提供|传|寄|办|下发|送|收到|拿到)|未(?:交|到|给|发|开|批|签|放行|提供|送达|收到)|"
    r"没消息|没动静|没下文|没着落|等不到|没拿到|拿不到|未到位|没到位|未下发|没回音|还[欠差缺]|只差|卡在|在等|要等|得等|等着|等对方|还[得要]催|还[得要]追|不肯[给交发批]"
)
_SUPPLY = re.compile(
    r"(?:已(?:经)?|刚才|刚刚|终于|后来|现已|都)(?:经|全|也|补|办|[把给了]){0,3}(?:交|到|给|发|批|开|放行|恢复|拿到|办好|解决|收到|齐)|"
    r"(?<!没)(?:收到了|也收到|发了|已收齐|已给齐|落实了|已落实|交了|给了|到了|开了|批了|来了|齐了|交完|发完|发过来|发来|给齐|补齐|补上|批完|已办妥|办好了|解除了|解决了|拿到手)"
)
_BYPASS = re.compile(
    "不用再?等|无需再?等|不再依赖|不依赖|不再受阻|绕过.{0,6}(?:限制|审批|依赖)|依赖.{0,5}(?:取消|解除)|"
    "改用.{0,8}(?:已有|自有|自己|本地|模拟|替代).{0,8}(?:即可|能|继续|解锁)|不需要再?等"
)
_CONDITIONAL = re.compile(
    r"如果|假如|假设|要是|倘若|一旦|万一|只要|等到|只有|除非|说要|答应|承诺|预计|计划|可能|有望|明天|下周|是否|才[能可会行]|方可"
)
_EFFECT = re.compile(
    r"无法|没法|做不了|停了|停摆|干不了|不能|动不了|连不上|进不去|用不了|推迟|顺延|延期|受阻|卡住|卡着|停工|只能等|停在|没法|"
    r"开不了|干等|开不起来|才[能可会]|方可|才好|启动不了|上线不了|没法继续|因此.{0,10}延后"
)
_DECIDED = re.compile(
    "解决了|处理[好完]|已解决|结束了|已关闭|已完成|已收尾|办妥|不再需要|结案|不用管|先不管|已落实|不问了|不考虑|搞定|已定|已过|已办|落定"
)
_RETAIN = re.compile(
    "还要|还得|仍需|还想|仍然|继续|仍要|没[过完好]|还没|依旧|依然|仍未|照旧|不变|重开|怎么|如何|再谈|继续|还在|又提|恢复|仍想|还缺"
)
_DISCARD = re.compile(
    "放下|先不管|放一边|不考虑|不用再|不再|别再|先不看|不需要|不用了|不用问|已经取消|不想再"
)
_BOUND = re.compile(
    "只针对|只为|仅为|专为|仅因|只是因为|仅针对|为此|专门为|因此|因为这|为了这|为这[个项]|为新增|因新增|因加项|随之|随它"
)
_ASK = re.compile("还要|还得|怎么|如何|仍要|继续|另外|另有|另一个|另外一|独立|照常")
_DEFECT = re.compile(
    "返工|返修|打回|不合格|出了错|出错|错误|配反|错位|有误|错了|被退|退回|错报|漏报|修正|缺陷|修完|修好|修复|改完|修补|重做|返场|失败|修订|做反"
)


def _which(q):
    ref = _ORDINAL.search(q)
    if ref:
        return 0 if re.search("前|一|1", ref[0]) and not ref[0].startswith("后") else 1
    return None


def _mentions(f):
    """Order distinct, explicitly named business predicates within a clause."""
    q = f.text
    found = {}
    for key, rx in life.TOPIC.items():
        match = rx.search(q)
        if match and key not in f.denied:
            found[key] = match.start()
    for key in f.evidence:
        found.setdefault(key, len(q))
    if "dependency" in found and not (
        _ITEM.search(q) or re.search("卡|等|催|依赖|阻塞", q)
    ):
        found.pop("dependency")
    if _ITEM.search(q) and _WAIT.search(q) and not _INTERNAL.search(q):
        found.setdefault("dependency", _ITEM.search(q).start())
    return sorted(found, key=found.get)


def _ordinal_changes(raw, frames, routes):
    """Resolve status and focus independently for two different subject types."""
    pair = {}
    updates = {}
    focus = life._focus_part(raw)
    for f in frames:
        q = f.text
        which = _which(q)
        if which is None:
            for k in _mentions(f):
                if (
                    k in routes
                    or k in f.evidence
                    or (k == "estimate" and life.LABOR.search(q) and "估" in q)
                ):
                    pair.setdefault(k, f.part)
            continue
        if len(pair) != 2:
            continue
        k = tuple(pair)[which]
        only = life.FOCUS.search(q) or focus == f.part
        was_settled = bool(
            _DECIDED.search(q) or _DISCARD.search(q) or life.SKIP.search(q)
        )
        if k == "scope":
            was_settled |= bool(life.WITHDRAW.search(q) or life.COVERED.search(q))
        elif k == "estimate":
            was_settled |= bool(
                life.DONE_EFFORT.search(q) or re.search("不估|估好了", q)
            )
        elif k == "reuse":
            was_settled |= bool(life.REPLACE.search(q) or life.WITHDRAW.search(q))
        elif k == "rework":
            was_settled |= bool(life.ACCEPTED.search(q))
        elif k == "dependency":
            was_settled |= bool(
                life.SUPPLIED.search(q) or _SUPPLY.search(q) or _BYPASS.search(q)
            )
        if was_settled and not life.HYPOTHETICAL.search(q):
            updates[k] = life.Update((), "按指代关系移除已解决或排除的事项。")
        elif only or _RETAIN.search(q):
            updates[k] = life.Update((pair[k], f.part), "按指代关系保留指定事项。")
        if only:
            for other in pair.keys() - {k}:
                updates[other] = life.Update((), "不在本次指定的事项内。")
    if not updates and len(pair) == 1 and "reuse" in pair:
        # Two assets of the same kind can have independent dispositions.
        assets = list(
            dict.fromkeys(
                x
                for f in frames
                if _which(f.text) is None and "reuse" in _mentions(f)
                for x in _names(f.text, life.ASSETS)
                if x not in {"这套", "那套", "一套", "旧版"}
            )
        )
        if len(assets) == 2:
            active = {0, 1}
            positions = []
            for f in frames:
                which = _which(f.text)
                if which is None or life.HYPOTHETICAL.search(f.text):
                    continue
                if life.REPLACE.search(f.text) or life.WITHDRAW.search(f.text):
                    active.discard(which)
                elif _RETAIN.search(f.text):
                    active.add(which)
                    positions.append(f.part)
            if not active:
                updates["reuse"] = life.Update((), "两项原成果均已放弃。")
            elif positions or len(active) == 1:
                updates["reuse"] = life.Update(
                    (pair["reuse"], *positions), "仍有原成果可供沿用。"
                )
    return updates


@dataclass
class Gate:
    owner: str
    item: str
    start: int
    pending: bool = False
    satisfied: bool = False
    effects: list[int] = field(default_factory=list)

    def update(self, part, pending):
        if pending and not self.pending:
            self.start = part
            self.effects.clear()
        self.pending = pending
        self.satisfied = not pending


def _names(q, rx):
    return list(dict.fromkeys(m[0] for m in rx.finditer(q)))


def _items(q):
    # An access noun can qualify its head (数据库权限, 测试账号). Split
    # coordinated objects first, then select one head per noun phrase.
    items = []
    for phrase in re.split("和|与|、|以及|还有|及|或|分别|跟", q):
        names = _names(phrase, _ITEM)
        if names:
            head = re.sub(
                "^(?:测试|接口)(?=账号|密钥|权限|证书|文档|环境)", "", names[-1]
            )
            if head not in items:
                items.append(head)
    return items


def _pairs(owners, items):
    if len(owners) == len(items):
        return zip(owners, items)
    if len(owners) == 1:
        return [(owners[0], item) for item in items]
    if len(items) == 1:
        return [(o, items[0]) for o in owners]
    return []


def _gates(frames, routes):
    """Retain a pending prerequisite until the right supplier fulfils it.

    A choice group accepts one delivery. The default group requires every
    outstanding item. Effects are attached to their unsatisfied antecedent.
    """
    gates = {}
    last = []
    alternative = set()
    ordinal = any(_which(f.text) is not None for f in frames)
    mixed = any(
        set(_mentions(f)) - {"dependency"} for f in frames if _which(f.text) is None
    )
    if ordinal and mixed:
        return {}, set()
    advanced = False
    changed = False
    mentioned = False
    for f in frames:
        q = f.text
        if not q or f.intent in {"definition", "field"} or life.SKIP.search(q):
            continue
        if _INTERNAL.search(q):
            last = []
            continue
        if (
            life.FOCUS.search(q)
            and _which(q) is None
            and not life.TOPIC["dependency"].search(q)
        ):
            last = []
            continue
        which = _which(q)
        owners = _names(q, _SUPPLIER)
        items = _items(q)
        # "对方" is an anaphor when a specific supplier is already known.
        if last and owners in (["对方"], ["对面"]):
            owners = []
        conditional = bool(_CONDITIONAL.search(q))
        withdrawn = bool(
            life.REVOKED.search(q)
            and not re.search("未撤|没撤|未失效|没过期|并未|没有撤", q)
        )
        waiting = bool(_WAIT.search(q) or withdrawn) and not _BYPASS.search(q)
        done = not (
            conditional or waiting or re.search("没|未|尚待|不确定|还差", q)
        ) and bool(_SUPPLY.search(q) or life.SUPPLIED.search(q) or _BYPASS.search(q))
        if which is not None and len(gates) == 2:
            matches = [list(gates.values())[which]]
            advanced = True
        else:
            matches = [
                g
                for g in gates.values()
                if (not items or g.item in items) and (not owners or g.owner in owners)
            ]
            if (
                not items
                and not owners
                and not _BOTH.search(q)
                and len(last) == 1
                and _ANAPHORA.search(q)
            ):
                matches = last
            if (
                owners
                and items
                and (
                    waiting
                    or done
                    or re.search(
                        "分别|负责|给|交|提供|承诺|答应|发来|开通|申请|供应", q
                    )
                )
            ):
                for owner, item in _pairs(owners, items):
                    key = (owner, item)
                    if key not in gates:
                        gates[key] = Gate(owner, item, f.part)
                        matches.append(gates[key])
            if len(matches) > 1 and not (
                _BOTH.search(q) or len(owners) > 1 or len(items) > 1
            ):
                matches = []
        if _EITHER.search(q) and len(gates) >= 2:
            alternative.update(gates)
            advanced = True
        if matches and (owners or items or which is not None):
            last = matches
        if _BYPASS.search(q) and not items and not owners and not conditional:
            matches = list(gates.values())
            advanced = True
        if (
            waiting
            and "dependency" not in f.denied
            and not re.search("如果|假如|只要|万一|假设", q)
        ):
            for g in matches:
                if g.satisfied and withdrawn:
                    advanced = True
                if not items and _ANAPHORA.search(q):
                    advanced = True
                g.update(f.part, True)
                mentioned = True
        elif done:
            for g in matches:
                changed |= g.pending
                g.update(f.part, False)
        if _EFFECT.search(q):
            for g in gates.values():
                if (
                    g.pending
                    and g.start < f.part
                    and f.part - (g.effects[-1] if g.effects else g.start) <= 2
                ):
                    g.effects.append(f.part)
                    if len(g.effects) >= 2 or _ANAPHORA.search(q):
                        advanced = True
    if not mentioned or not (advanced or (len(gates) > 1 and changed)):
        return {}, set()
    fulfilled = any(gates[key].satisfied for key in alternative)
    active = [
        g
        for key, g in gates.items()
        if g.pending and not (fulfilled and key in alternative)
    ]
    effects = {i for g in active for i in g.effects}
    parts = tuple(sorted(effects | {g.start for g in active}))
    reason = (
        "至少一项必要条件仍未满足。"
        if parts
        else "替代条件已满足，解除阻塞。"
        if fulfilled
        else "关联的前置条件已解除。"
    )
    changes = {"dependency": life.Update(parts, reason)}
    body = "，".join(f.text for f in frames)
    if (
        "rework" in routes
        and not _DEFECT.search(body)
        and re.search("复验|复测|重测", body)
        and all(
            not re.search("复验|复测|重测", f.text)
            or _EFFECT.search(f.text)
            or re.fullmatch("复验|复测|重测", f.text)
            for f in frames
        )
    ):
        changes["rework"] = life.Update((), "受阻测试尚无交付错误依据。")
    return changes, effects


def _dependent_work(frames):
    """Withdraw only consequences explicitly tied to an invalidated premise."""
    source = None
    dependent = set()
    changes = {}
    condition = False
    linked = -1
    scope_closed = False
    tested = False
    for f in frames:
        q = f.text
        if not q or f.intent == "definition":
            continue
        mentions = set(_mentions(f))
        if re.search("假如|如果|倘若|一旦|万一|要是|假设", q):
            condition = True
            continue
        if condition and re.search("^就|^那|^则|^也|^才|^不用", q):
            condition = False
            continue
        condition = False
        if (
            "scope" in mentions
            and not life.WITHDRAW.search(q)
            and not life.SKIP.search(q)
        ):
            source = f.part
            dependent = set()
        if source and _BOUND.search(q):
            linked = f.part
        if (
            source
            and f.part - linked in (0, 1)
            and not re.search("另一个|另一项|另外|独立|另有", q)
        ):
            dependent.update(mentions - {"scope"})
        if (
            source
            and life.WITHDRAW.search(q)
            and not life.HYPOTHETICAL.search(q)
            and (
                re.search("需求|加项|变更|增项|新增|原要求|这个要求|这项|追加", q)
                or not (
                    life.ACCESS.search(q)
                    or life.ASSETS.search(q)
                    or life.LABOR.search(q)
                )
            )
        ):
            for k in dependent:
                changes[k] = life.Update((), "仅服务于已撤销的事项，取消关联请求。")
            dependent.clear()
            scope_closed = True
            source = None
        if _ASK.search(q):
            for k in mentions:
                changes.pop(k, None)
        if re.search(
            "无需再?估|不用再?估|不用重估|不必再?估|不用再算人|不需要再?估", q
        ) and not life.HYPOTHETICAL.search(q):
            changes["estimate"] = life.Update((), "当前已无需估算。")
        if life.HYPOTHETICAL.search(q) or life.SKIP.search(q):
            continue
        if "scope" in mentions and life.WITHDRAW.search(q):
            scope_closed = True
        if (
            scope_closed
            and re.search(
                "又要求.{0,5}加|(?:需求|提议|要求|加项|功能).{0,6}(?:恢复|重提|还要做|重新提出|照旧)|反悔.{0,6}要加|继续追加|又要加|重新提[出起]|坚持.{0,4}加",
                q,
            )
            and "scope" not in f.denied
            and not life.WITHDRAW.search(q)
        ):
            changes["scope"] = life.Update((f.part,), "后续明确恢复了原请求。")
            scope_closed = False
        if life.ACCEPTED.search(q):
            tested = True
        elif tested and re.search(
            "又出.{0,5}问题|再次失败|又被打回|还得返工|仍要重做|再次出错|又报错", q
        ):
            changes["rework"] = life.Update((f.part,), "原验收后出现新问题。")
    return changes


def advance(raw, result, role, protect=()):
    """Resolve referents after lifecycle updates. Reuse the public projection."""
    original = set(result["routes"])
    result = life.advance(raw, result, role, protect)
    frames = parse(raw)
    body = "，".join(f.text for f in frames)
    if not life.eligible(result, frames) and not (
        len(frames) == len(result["events"])
        and _ORDINAL.search(body)
        and result["guidance"]["kind"] == "unrelated"
        and all(f.intent in {"business", "uncertain"} for f in frames)
        and any(f.evidence for f in frames)
        and life.discourse_purpose(body) != "skip"
    ):
        return result
    if result["comparison"]["status"] != "absent":
        return result
    routes = set(result["routes"])
    changes, effects = _gates(frames, routes)
    # A new explicit focus outranks background constraints.
    if "dependency" not in routes and (
        life.SKIP.search(body)
        or life.FOCUS.search(body)
        or life._focus_part(raw)
        or re.search("不查依赖|不问依赖|无需等待|不讨论依赖", body)
    ):
        changes.pop("dependency", None)
    changes.update(_dependent_work(frames))
    changes.update(_ordinal_changes(raw, frames, original | routes))
    if (
        (
            _ORDINAL.search(body)
            or (
                "scope" in routes
                and life.WITHDRAW.search(body)
                and re.search("反悔|改口|重提|又提", body)
            )
        )
        and "rework" in routes
        and not _DEFECT.search(body)
        and not life.TOPIC["rework"].search(body)
        and (life.WITHDRAW.search(body) or _DECIDED.search(body))
    ):
        changes["rework"] = life.Update((), "撤回请求未指明交付错误。")
    result = life.project(result, frames, protect, changes)
    if (
        "dependency" in changes
        and "dependency" not in protect
        and result["routes"].get("dependency")
        not in {"reviewed", "selected", "project"}
    ):
        for row in result["events"]:
            if row["part"] in effects and "dependency" in row["causes"]:
                row["link"] = "consequence"
                row["actor"] = frames[row["part"] - 1].subject
                row["object"] = frames[row["part"] - 1].target
    return result
