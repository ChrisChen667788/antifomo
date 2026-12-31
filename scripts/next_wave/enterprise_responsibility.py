"""Request-local handover reducer. Only label/part updates leave this module."""

import re
from dataclasses import dataclass, field
from enum import Enum, auto

import enterprise_chain_state as chain
import enterprise_lifecycle as life
from enterprise_frames import parse


class Owner(Enum):
    SALES = "销售"
    PRESALES = "售前"
    DELIVERY = "交付"
    SERVICE = "服务"
    EXTERNAL = "外部"


class Action(Enum):
    START = auto()
    CLOSE = auto()
    RESUME = auto()
    TRANSFER = auto()


@dataclass(frozen=True)
class Condition:
    supplier: str
    item: str


@dataclass(frozen=True)
class Event:
    part: int
    label: str
    action: Action
    owner: Owner | None = None
    condition: Condition | None = None


@dataclass
class Duty:
    part: int
    owner: Owner | None
    active: bool
    condition: Condition | None


@dataclass
class Register:
    duties: dict[str, list[Duty]] = field(default_factory=dict)
    changed: set[str] = field(default_factory=set)
    recent: set[str] = field(default_factory=set)

    def accept(self, event: Event):
        bucket = self.duties.setdefault(event.label, [])
        matches = [d for d in bucket if d.condition == event.condition]
        # Two teams can have independent estimates or fixes. Only a transfer
        # may replace an existing named team with a different one.
        if event.owner and event.action != Action.TRANSFER:
            matches = [d for d in matches if d.owner in (None, event.owner)]
        if len(matches) > 1:
            return
        if not matches:
            if event.action == Action.TRANSFER:
                return
            bucket.append(
                Duty(
                    event.part,
                    event.owner,
                    event.action != Action.CLOSE,
                    event.condition,
                )
            )
        else:
            duty = matches[0]
            if event.action == Action.START and not duty.active:
                return  # mentioning a previously closed task is not a new assignment
            duty.owner = event.owner or duty.owner
            if event.action != Action.TRANSFER:
                duty.active = event.action != Action.CLOSE
            duty.part = event.part
        if event.action != Action.START:
            self.changed.add(event.label)

    def project(self, routes, focus):
        updates = {}
        for label, duties in self.duties.items():
            known = any(d.owner is not None for d in duties)
            if label not in self.changed and not (focus and known):
                continue
            active = [d for d in duties if d.active and d.owner != Owner.EXTERNAL]
            if focus:
                active = [d for d in active if d.owner in focus]
            parts = tuple(sorted({d.part for d in active}))
            if not parts and label not in routes:
                continue
            if focus:
                reason = (
                    "按当前指定岗位的分工保留。"
                    if parts
                    else "不属于该岗位的当前待办。"
                )
            elif label == "dependency":
                reason = (
                    "仍有对应的前置条件未满足。"
                    if parts
                    else "对应的前置条件现已解除。"
                )
            else:
                reason = (
                    "按最新确认的安排继续跟进。"
                    if parts
                    else "已结束、暂停或转由外部负责。"
                )
            updates[label] = life.Update(parts, reason)
        return updates


_ALIASES = {
    "销售": Owner.SALES,
    "商务": Owner.SALES,
    "客户经理": Owner.SALES,
    "售前": Owner.PRESALES,
    "交付": Owner.DELIVERY,
    "实施组": Owner.DELIVERY,
    "售后": Owner.SERVICE,
    "服务": Owner.SERVICE,
    "客服": Owner.SERVICE,
    "运维组": Owner.SERVICE,
}
_TEAM = re.compile(
    "客户经理|销售|商务|售前|交付(?!的(?!待办|任务|工作|职责|事|分工)|物|件|后|前|给|过|了|量|完)|实施组|售后|服务(?!商|器|费|合同|期|项|台账)|客服|运维组"
)
_TRANSFER = re.compile(
    r"转(?:交|给|由|至|到|归|回|派)|移交|交[给由回]|改[由让派归给]|换[成由给]|划归|退回给|分配给|指派给|重新派给"
)
_TAKE = re.compile("接手|接管|接回|接办|接下|接过|负责|承接|接替")
_EXTERNAL = re.compile("甲方|客户(?!经理)|业主|对方|买方|第三方|外包商")
_UNCONFIRMED = re.compile(
    "如果|假如|假设|倘若|一旦|万一|要是|只在|只有|除非|若|有可能|可能会|预计|打算转|考虑|拟由|拟转|承诺|答应|计划改|准备转|待确认|是否|能否|会不会|要不要|了吗|了没|才会"
)
_NEGATED = re.compile(
    r"(?:没(?:有)?|并未|尚未|还未|并非|不是|不曾|没有再|未曾|未|不再|不要|拒绝)(?:被|再|重新|正式|决定|同意|批准|要求|明确|确认|说){0,3}"
    r"(?:撤|取消|暂停|叫停|恢复|重启|重开|重提|转|改由|移交|交给|接手|放弃|重新|再提|要求|批准|同意|继续)"
)
_PAUSE = re.compile(
    life.WITHDRAW.pattern
    + "|撤单|暂停|中止|终止|否决|搁下|先别做|先不做|先停|先算了|先放一放|不必再|不需要再|不用再|不用修|不用估|免掉|弃用|停用"
)
_RESUME = re.compile(
    r"恢复(?!前|后再|原合同|原约定)|重启|重开|重提|重新(?:发|修|提|开|启动|下单|要求|安排|确认|申请|委托|加|启用|批准|授权)|"
    r"要补上|加回|改回|再度|再次|反悔|改口|又.{0,8}(?:要|提|让|请|同意|确认|定下|批准|决定|启用|安排|做|加)|"
    r"(?:还是|仍然|依然|照旧|照常|接着|继续|依旧|仍|还)(?:得|需|要|想|决定|明确|按原计划)*[加提做用算估修查改推]|"
    r"(?:批准|同意|明确|确认|要求|决定).{0,4}(?:照旧|继续|照做|照办|重新|再做|启用)|仍有效|仍在|仍需|没变|照常$|继续$"
)
_DEFECT = re.compile(
    r"故障|缺陷|错[字列行别账位]|[写标印填算弄接装贴录画]错|错误|有误|乱码|返修|返工|要修|得修|还没改|没改完|未修|没修|复发|漏[行发项印]"
)
_FINISHED = re.compile(
    r"(?:已(?:经)?|刚|确认|全部|都|现已).{0,6}(?:修好|修完|改好|改完|更正|修复|验收|关单|闭环|结案|办完|完成|处理完|修正|解决)"
    r"|(?:修好|修完|改好|修复|改完|更正|整改完)了|无需(?:再)?(?:返工|复验|修)"
)
_HANDOVER = re.compile(
    "交接|交班|接班|下一班|接手|待办|待跟进|职责|当前任务|分工|还要跟|还负责|还得做|哪些(?:事|工作|任务|安排|需求|问题|职责|情况)|还剩什么|还要做什么"
)


def _focus(raw, frames, role):
    last = frames[-1]
    q = last.text
    exclusive = life._focus_part(raw) == last.part or re.search(
        r"(?:只|仅|专门)(?:想|需|需要|要)?(?:看|问|查|列|留|保留|关注|考虑|说|讨论|给|算|跟进|说说|列出|关心|处理)",
        q,
    )
    question = re.search("哪些|哪件|什么|哪几|哪项|还有啥|还要干嘛|还有没有", q)
    if not (exclusive or question):
        return set()
    if re.search("全部|所有人|团队整体|全组|各岗位|大家|各自|分别", q):
        return set()
    if (
        question
        and not exclusive
        and not re.search(
            "还要|还需|还得|还有|负责|跟进|接手|待办|处理|要做|该做|任务|职责|手里|这边|名下|该留|要管|要接|要盯",
            q,
        )
    ):
        return set()
    selected = {_ALIASES[t[0]] for t in _TEAM.finditer(q)}
    if (
        not selected
        and role in _ALIASES
        and re.search(
            r"(?<!咱)我(?!们)(?:的|这边|手里|负责|名下|自己|还|需要|该|要|当前|现在|这个岗位)",
            q,
        )
    ):
        selected.add(_ALIASES[role])
    return selected


def _owner(q, role):
    moved = _TRANSFER.search(q)
    target = q[moved.end() :] if moved else q
    team = _TEAM.search(target)
    if team:
        return _ALIASES[team[0]], bool(moved or _TAKE.search(target))
    if moved and _EXTERNAL.match(target.lstrip("了给")):
        return Owner.EXTERNAL, True
    if re.search(
        r"(?:客户|甲方|业主|对方)(?:来|自行|自己|独自)(?:负责|做|算|估|测算|核算|处理|修)",
        q,
    ):
        return Owner.EXTERNAL, True
    if re.match(r"了?我(?!们)(?:来|负责|接手|自己|处理|$)", target):
        return _ALIASES.get(role), True
    return None, False


def _labels(q):
    labels = set()
    if re.search(
        "合同(?:以|之)?外|范围外|免费加|加做|增项|加项|扩项|扩围|追加|新增|变更|另加|超范围|合同(?:没|未)[写含包]|额外加|提议|另做|加回|重新下单",
        q,
    ):
        labels.add("scope")
    if re.search(
        "估算|测算|重估|估工|估一|人天|人力|人日|人时|工时|工作量|排人|用工|估时|多少人|几个人|报工|别估|不用估",
        q,
    ):
        labels.add("estimate")
    if re.search(
        "复用|沿用|套用|借用|继续用|照旧用|照旧使用|启用旧|用回|照搬|旧模板|旧脚本|旧课件|利旧|弃用",
        q,
    ):
        labels.add("reuse")
    if _DEFECT.search(q) or re.search(
        "修复|修正|返场|整改|打回|重做|复[测验]|验收失败|修好|改好|修完|不用修", q
    ):
        labels.add("rework")
    return labels


def _conditions(book, q, part, team, moved):
    """Bind a receipt to its supplier and object. A promise is not a receipt."""
    items = chain._items(q)
    suppliers = chain._names(q, chain._SUPPLIER)
    if not items and not re.search("发了|给了|交了|发来|送来|收到|给齐|交齐|开通", q):
        return False
    if (
        chain._INTERNAL.search(q)
        or chain._CONDITIONAL.search(q)
        and not re.search("没|未|还缺|要等|在等", q)
    ):
        return False
    wait = bool(
        chain._WAIT.search(q)
        or re.search(
            "还缺|未通|没来|未到|没到|不全|未齐|仍缺|未提供|还在等|没寄|未发|等(?:待)?(?:客户|供应商|厂家|甲方|原厂)",
            q,
        )
    )
    revoked = bool(re.search("失效|过期|收回|关停|封停|撤销授权", q))
    complete = bool(
        chain._SUPPLY.search(q)
        or life.SUPPLIED.search(q)
        or re.search(
            "拿到|到齐|已齐|收齐|到手|补全|已开|已通|已交|签收|已收|发过来|寄到|已批|已下发",
            q,
        )
    ) and not (
        wait
        or re.search(
            "没|未|待批|部分|仅|只是|只给|只收到|承诺|预计|明天|不全|等(?:待)?(?:拿到|收到|到齐)|拿到.{0,8}后|收到.{0,8}后|后才|才[能可]",
            q,
        )
    )
    known = [d.condition for d in book.duties.get("dependency", []) if d.condition]
    matches = [
        c
        for c in known
        if (not items or c.item in items) and (not suppliers or c.supplier in suppliers)
    ]
    if len(matches) > 1 and not (
        chain._BOTH.search(q) or len(items) > 1 or len(suppliers) > 1
    ):
        return False
    if wait or revoked:
        if suppliers and items:
            matches = [Condition(s, i) for s, i in chain._pairs(suppliers, items)]
        for key in matches:
            action = Action.RESUME if key in known else Action.START
            book.accept(Event(part, "dependency", action, team, key))
    elif complete or (moved and team):
        for key in matches:
            action = Action.CLOSE if complete else Action.TRANSFER
            book.accept(
                Event(part, "dependency", action, None if complete else team, key)
            )
    else:
        return False
    return bool(matches)


def _reduce(book, q, part, role):
    team, moved = _owner(q, role)
    has_condition = _conditions(book, q, part, team, moved)
    labels = _labels(q)
    explicit = set(labels)
    if (
        re.search("需求|订单|撤单|撤回|原要求|这项要求|增补", q)
        and not labels
        and "scope" in book.duties
    ):
        labels.add("scope")
    if (
        "rework" in labels
        and "estimate" in labels
        and re.search("估.{0,6}修|修.{0,5}(?:人天|工时)", q)
    ):
        labels.discard("rework")
    paused = bool(_PAUSE.search(q))
    resume = bool(_RESUME.search(q))
    if re.search("哪些|什么|哪件|哪项|哪条|怎么|如何", q) and not explicit:
        return
    if not labels and not has_condition:
        if (
            (paused or resume)
            and "reuse" in book.duties
            and life.ASSETS.search(q)
            and not _EXTERNAL.search(q)
        ):
            labels = {"reuse"}
        elif (
            (paused or resume)
            and "scope" in book.duties
            and re.search("要加|加做|额外|免费增|无偿增|免费加", q)
        ):
            labels = {"scope"}
    if not labels and not has_condition:
        if paused and _EXTERNAL.search(q) and "scope" in book.duties:
            labels = {"scope"}
        elif (
            resume
            or moved
            or (
                paused
                and re.search(
                    "这项|这个|它|该项|刚刚|决定|通知|说|原先|要求|客户|这件|任务|估算|工时|需求",
                    q,
                )
            )
        ) and len(book.recent) == 1:
            labels = book.recent - {"dependency"}
    if not labels:
        if has_condition:
            book.recent = {"dependency"}
        return
    for label in sorted(labels):
        known = bool(book.duties.get(label))
        closed = (
            paused
            or label == "reuse"
            and life.REPLACE.search(q)
            or label == "rework"
            and (life.ACCEPTED.search(q) or _FINISHED.search(q))
            and not re.search(
                "没|未|待|还要|还需|再验|要复|要求|请|需要|通知|安排|责令", q
            )
            or label == "estimate"
            and life.DONE_EFFORT.search(q)
            and not re.search("未|没|还要|还需", q)
        )
        if (
            closed
            and resume
            and _PAUSE.search(q)
            and _RESUME.search(q).start() > _PAUSE.search(q).start()
        ):
            closed = False
        if closed and not (label == "rework" and re.search("没修|未修|没改|未改", q)):
            book.accept(Event(part, label, Action.CLOSE, team))
        elif resume and (known or paused):
            book.accept(Event(part, label, Action.RESUME, team))
        elif known and moved and team:
            book.accept(Event(part, label, Action.TRANSFER, team))
        elif label in explicit and not re.search(
            "不再|不用|无需|并非|不必|不需|没要求|没有要求", q
        ):
            book.accept(Event(part, label, Action.START, team))
        if team == Owner.EXTERNAL:
            book.changed.add(label)
    book.recent = labels


def apply_responsibility(raw, result, role, protect=()):
    """Apply confirmed changes only. A caller's role alone never narrows the query."""
    if (
        result["comparison"]["status"] != "absent"
        and (
            not _HANDOVER.search(raw)
            or re.search(r"预算|费用|款|支出|实付|实耗|成本|金额|元|额度|\d", raw)
        )
    ) or len(result.get("events", ())) < 2:
        return result
    if not (
        _HANDOVER.search(raw)
        or _TRANSFER.search(raw)
        or _PAUSE.search(raw)
        or _TEAM.search(raw)
        or re.search("拿到|已齐|已收|寄到|到齐", raw)
    ):
        return result
    frames = parse(raw)
    if not life.eligible(result, frames):
        return result
    body = "，".join(f.text for f in frames)
    focus = _focus(raw, frames, role)
    handover = bool(_HANDOVER.search(body))
    if not focus and (
        life.SKIP.search(body)
        or life._focus_part(raw)
        or life.FOCUS.search(body)
        or chain._ORDINAL.search(body)
    ):
        return result
    if (
        not focus
        and not handover
        and not (
            _PAUSE.search(body)
            and _RESUME.search(body)
            or _TRANSFER.search(body)
            or re.search("拿到|已齐|已收|寄到|到齐", body)
        )
    ):
        return result
    book = Register()
    conditional = False
    for f in frames:
        if (
            f.intent == "definition"
            or (f.intent == "field" and not (handover and _DEFECT.search(f.text)))
            or (focus and f is frames[-1])
        ):
            continue
        q = f.text
        consequence = conditional and re.match("就|才|则|那|再", q)
        conditional = bool(_UNCONFIRMED.search(q))
        if conditional or consequence or _NEGATED.search(q) or life.SKIP.search(q):
            continue
        for piece in re.split(
            r"、|(?:然后|随后|接着|但)(?=.{0,6}(?:改由|转给|恢复|取消|撤回))|(?<=取消)(?=又)|(?<=撤单)(?=后)|(?<=撤回)(?=后|又)",
            q,
        ):
            _reduce(book, piece, f.part, role)
    if chain._EITHER.search(body):
        book.duties.pop("dependency", None)
    routes = set(result["routes"])
    # A transfer may concern just one of several departments. When asked
    # for the complete handover, retain other explicitly assigned open work.
    if handover and not focus and book.changed:
        for label, duties in book.duties.items():
            if (
                label not in routes
                and label not in result["excluded"]
                and any(
                    d.active and d.owner and d.owner != Owner.EXTERNAL for d in duties
                )
            ):
                book.changed.add(label)
    updates = book.project(routes, focus)
    # A still-unfixed defect may have no original route after an unrelated
    # withdrawal. Conversely, renewing an order does not imply a failed test.
    if handover and not focus:
        repairs = book.duties.get("rework", [])
        if (
            "rework" not in routes
            and "rework" not in result["excluded"]
            and any(d.active for d in repairs)
            and re.search("故障|错[字列行]|没改|未改|未修|没修|要修|得修|返修", body)
        ):
            updates["rework"] = life.Update(
                tuple(d.part for d in repairs if d.active), "仍有未解决的交付问题。"
            )
        if (
            "scope" in book.changed
            and "rework" in routes
            and not repairs
            and not (
                life.DEFECT.search(body)
                or life._BAD.search(body)
                or life._REDO.search(body)
            )
        ):
            updates["rework"] = life.Update((), "重新提出要求未涉及交付错误。")
    return life.project(result, frames, protect, updates)
