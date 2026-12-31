"""Request-local handover reducer. Only label/part updates leave this module."""

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from itertools import pairwise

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
    recipient: Owner | None = None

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
            # A viewpoint restricts an explicit assignment. A missing actor
            # is not evidence that the resumed work belongs to someone else.
            if focus and known:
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
    "客户经理|销售|商务|售前|(?<![没未须已需能要])交付(?!的(?!待办|任务|工作|职责|事|分工)|物|件|后|前|给|过|了|量|完)|实施组|售后|服务(?!商|器|费|合同|期|项|台账)|客服|运维组"
)
_TRANSFER = re.compile(
    r"转(?:交|给|由|至|到|归|回|派)|移交|交[给由回]|改[由让派归给]|另交|转(?=销售|售前|交付|服务)|换[成由给]|划归|退回给|分配给|指派给|重新派给"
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
    + "|撤单|暂停|中止|终止|否决|搁下|先别做|先不做|先停|先算了|先放一放|不必再|不需要再|不用再|不用修|不用估|拿掉了|免掉|免了|豁免|弃用|停用"
)
_RESUME = re.compile(
    r"恢复(?!前|后再|原合同|原约定)|重启|重开|重提|重新(?:发|修|提|开|启动|下单|要求|安排|确认|申请|委托|加|启用|批准|授权)|"
    r"要补上|加回|改回|再度|再次|反悔|改口|又.{0,8}(?:要|提|让|请|同意|确认|定下|批准|决定|启用|安排|做|加)|"
    r"(?:还是|仍然|依然|照旧|照常|接着|继续|依旧|仍|还)(?:得|需|要|想|决定|明确|按原计划)*[加提做用算估修查改推]|"
    r"(?:批准|同意|明确|确认|要求|决定).{0,4}(?:照旧|继续|照做|照办|重新|再做|启用)|仍有效|仍在|仍需|没变|照常$|继续$"
)
_DEFECT = re.compile(
    r"故障|缺陷|纠错|误[填标写录发]|错[字列行别账位发]|[写标印填算弄接装贴录画]错|错误|有误|乱码|返修|返工|要修|得修|还没改|没改完|未修|没修|复发|漏[行发项印]"
)
_FINISHED = re.compile(
    r"(?:已(?:经)?|刚|确认|全部|都|现已).{0,6}(?:修好|修完|改好|改完|更正|修复|验收|关单|闭环|结案|办完|完成|处理完|修正|解决)"
    r"|(?:修好|修完|改好|修复|改完|更正|整改完)了|无需(?:再)?(?:返工|复验|修)"
)
_HANDOVER = re.compile(
    "交接|交班|接班|下一班|接手|待办|待跟进|职责|当前任务|分工|还要跟|还负责|还得做|哪些(?:事|工作|任务|安排|需求|问题|职责|情况)|还剩什么|还要做什么|[两三几]件事|[两三几]项任务"
)


def _focus(raw, frames, role):
    last = frames[-1]
    q = last.text
    # A team can be identified in the perspective clause before the
    # actual question. "我们" alone still denotes the entire company.
    context = "，".join(f.text for f in frames[-3:])
    viewpoint = re.search(
        r"(?:我是|我在|我代表|作为|站在|我属于|我目前在)(?:我们|本公司)?("
        + _TEAM.pattern
        + r")(?:组|团队|部|岗)?(?:的|成员|问|角度|这边|，|$)",
        context,
    )
    group = re.search(
        r"本组|我组|我们组|本部门|我方团队|我们团队|本岗位|我们部门|我所在的组", context
    )
    exclusive = life._focus_part(raw) == last.part or re.search(
        r"(?:只|仅|专门)(?:想|需|需要|要)?(?:看|问|查|列|留|保留|关注|考虑|说|讨论|给|算|跟进|说说|列出|关心|处理)",
        q,
    )
    question = re.search("哪些|哪件|什么|哪几|哪项|还有啥|还要干嘛|还有没有", q)
    if not (
        exclusive
        or question
        or (group and re.search("只看|单看|只列|只问|仅看|仅列", context))
    ):
        return set()
    if re.search("全部|所有人|团队整体|全组|各岗位|大家|各自|分别", q):
        return set()
    if viewpoint and (group or question) and not _TEAM.search(q):
        return {_ALIASES[viewpoint[1]]}
    if group and role in _ALIASES and not _TEAM.search(q):
        return {_ALIASES[role]}
    if (
        question
        and not exclusive
        and not re.search(
            "还要|还需|还得|还有|负责|跟进|接手|待办|处理|要做|该做|任务|职责|手里|这边|名下|该留|要管|要接|要盯|要办|还剩|接下|没办",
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


_STAFFING = re.compile(
    r"(?:报出|报一下|上报|给出|还须报|估算|测算|核算|预估|评估|要算|算出|报个|需要|所需).{0,9}(?:人数|几人|人手|人力|人员数量)"
)
_EFFORT_REQUEST = re.compile(
    r"(?:要|需|须|还得|负责|请|帮忙|安排).{0,6}(?:算出|估出|核算|估算|测算|报出|估一估).{0,18}(?:工时|人天|人日|工作量|人时)"
)
_EFFORT_DONE = re.compile(
    r"(?:已(?:经)?|刚|确认)(?:完成|做完|结束|交完|提交)了?.{0,10}(?:测算|估算|估工|人力评估)|"
    r"(?:测算|估算|估工|人力评估)(?:任务|结果|工作)?(?:已(?:经)?|刚|确认)(?:完成|出炉|交付|提交|结束|做完)"
)
_MISSED_EFFORT = re.compile(
    r"(?:工时|人天|工作量|估算|测算).{0,6}(?:漏|少算|没算)|漏估|漏算"
)
_REFORECAST = re.compile(r"重估|重新(?:核算|测算|估|算)|补估|再估|再算一遍")
_REPAIR_DONE = re.compile(
    r"(?:已(?:经)?|刚|确认)(?:修复|修好|修完|改完|更正|修正|解决)(?!方案|计划|时间|费用|安排)"
)
_PAST_GAP = re.compile(
    r"(?:已(?:经)?|刚)?(?:拿到|收到|收齐|拿齐|取得|拿回)了?(?:原先|此前|之前|先前|原来|上次|一直|前几天).{0,6}(?:缺|欠|未到|没到|没给|没发)"
)
_REUSE_PRIOR = re.compile(
    r"(?:直接|仍|还|指定|照旧|继续|须|要|要求|拿|使用|决定|确认|就|可以|来)(?:使)?用(?:了|的)?(?:第?[一二三]期|上(?:一)?(?:期|轮|回|次|批|季|届|年|版|个项目)|原来|以往|以前|去年|老项目|旧版|原有)"
)


def _labels(q):
    labels = set()
    if re.search(
        "合同(?:以|之)?外|范围外|免费加|加做|增项|加项|扩项|扩围|追加|新增|变更|另加|超范围|合同(?:没|未)[写含包]|额外加|提议|另做|加回|重新下单",
        q,
    ):
        labels.add("scope")
    if _STAFFING.search(q) or re.search(
        "估算|测算|重估|估工|估一|人天|人力|人日|人时|工时|工作量|排人|用工|估时|多少人|几个人|报工|别估|不用估",
        q,
    ):
        labels.add("estimate")
    if _REUSE_PRIOR.search(q) or re.search(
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
        and not re.search("没|未|还缺|要等|在等|得等|必须等|还等|先等|等客户|等甲方", q)
    ):
        return False
    wait = bool(
        chain._WAIT.search(q)
        or re.search(
            "还缺|未通|没来|未到|没到|不全|未齐|仍缺|未提供|还在等|没寄|未发|等(?:待)?(?:客户|供应商|厂家|甲方|原厂|园区|物业|第三方|外协|对方)",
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
    if moved and team:
        book.recipient = team
    elif not team and re.match(r"并|同时|还要|要求|指定|需|还须|且|另外还", q):
        team = book.recipient
    elif team or not re.search("还要|还得|并|要求", q):
        book.recipient = None
    has_condition = _conditions(book, q, part, team, moved)
    labels = _labels(q)
    if _BLANK.search(q) and "reuse" in book.duties:
        book.accept(Event(part, "reuse", Action.CLOSE))
    if _FIXED_TASK.search(q) and re.search("修|改完", q):
        labels.add("rework")
    if _COPY.search(q) and not re.search("不用|不再|不要|不能|不必", q):
        labels.add("reuse")
        book.changed.add("reuse")
        if "变更说明" in q:
            labels.discard("scope")
    # A completed repair still has an open verification task while the
    # retest is explicitly blocked. A later successful retest can close it.
    if (
        "rework" in book.duties
        and re.search("复[验测].{0,5}(?:等|排队|没做|做不了|被卡)|等待复[验测]", q)
        and not re.search("不[必用]|无需|通过", q)
    ):
        book.accept(Event(part, "rework", Action.RESUME, team))
    if "rework" in book.duties and re.search("修[图表]|改错|更正|补正|修订", q):
        labels.add("rework")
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
        and not re.search("两项|两件|两份|修.{0,5}(?:并|和|以及|再|同时).{0,5}估", q)
    ):
        labels.discard("rework")
    # Returning to the original contract cancels the change request, even
    # if the same sentence uses a resumption verb for the original work.
    if (
        re.search("改回|回到|恢复|改为|还是按", q)
        and re.search("合同(?:范围)?内|原合同|原约定|原协议|原范围", q)
        and "scope" in book.duties
        and "scope" not in explicit
    ):
        book.accept(Event(part, "scope", Action.CLOSE))
        if not labels:
            return
    paused = bool(_PAUSE.search(q))
    resume = bool(_RESUME.search(q))
    if (
        "rework" in book.duties
        and re.search(
            "复发|(?:又|仍然|再次|还是|依旧|仍).{0,5}(?:报错|出错|失败|没过|未通过|出现问题|掉线|被退回|不合格)|必须返工",
            q,
        )
        and not re.search("没有|并未|未再|不再|未曾", q)
    ):
        labels.add("rework")
        resume = True
    # Restarting the project does not in itself reinstate every cancelled
    # subtask. A later directive can explicitly resume a particular one.
    if not labels and re.search(
        "(?:重新启动|恢复|重启)(?:项目|实施|施工|演示|试点|联调|生产|业务|部署|运营)|"
        "(?:项目|业务|计划|试点|演示|施工|运营)(?:已经|刚刚|又)?(?:重新启动|恢复|重启)",
        q,
    ):
        resume = False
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
    # An explicit, different object starts its own transfer. Only an
    # elliptical transfer can inherit the immediately preceding duty.
    if (
        not labels
        and moved
        and re.search("把|将", q)
        and not re.search("这项|该项|此项|这件|此事|这两|上述|该任务|全部|整体|整项", q)
    ):
        book.recent.clear()
        return
    if not labels and not has_condition:
        if paused and _EXTERNAL.search(q) and "scope" in book.duties:
            labels = {"scope"}
        elif (
            resume
            or moved
            or (
                paused
                and re.search(
                    "这项|这个|它|该项|刚刚|决定|通知|说|原先|要求|客户|这件|任务|估算|工时|需求|工单|免了|豁免",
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
            and (life.DONE_EFFORT.search(q) or _EFFORT_DONE.search(q))
            and not re.search("未|没|还要|还需|仍要|怎么|如何|之前|以前|待确认", q)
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
        if (
            label == "estimate"
            and (_STAFFING.search(q) or _EFFORT_REQUEST.search(q))
            and not re.search("无需|不用|不需要|不必|不要|不再|不想|不用再", q)
        ) or team == Owner.EXTERNAL:
            book.changed.add(label)
    book.recent = labels


_TEST_IF = re.compile(
    r"(?:通过(?:了)?(?:验收|复验|复测|测试|评审)|(?:验收|复验|复测|测试|评审)(?:通过|合格))(?:后)?(?:就|则|才)(.+)"
)
_TEST_RESULT = re.compile(
    r"(?:验收|复验|复测|测试|评审)(?:结果|最终|已经|已|还是|再次|仍然|仍|也)*(?P<result>通过|合格|没通过|未通过|不通过|失败|不合格|没过)"
)


def _alternatives(frames):
    """Replace a conditional pair with the chosen branch at decision time."""
    skip = set()
    decisions = {}
    pending = set()
    for index, (first, other) in enumerate(pairwise(frames)):
        rule = _TEST_IF.search(first.text)
        if not rule or not other.text.startswith(("否则", "不然")):
            continue
        on_fail, on_pass = other.text[2:], rule[1]
        stage = re.search("验收|复验|复测|测试|评审", first.text)[0]
        pending.update(_labels(on_fail) | _labels(on_pass))
        skip.update((first.part, other.part))
        # If the outcome is unknown, neither alternative is an instruction.
        for later in frames[index + 2 :]:
            if _TEST_IF.search(later.text) or re.search(
                "另一个|另一项|别的项目", later.text
            ):
                break
            confirmed = _TEST_RESULT.search(later.text)
            if (
                confirmed
                and confirmed[0].startswith(stage)
                and not _UNCONFIRMED.search(later.text)
            ):
                passed = confirmed["result"] in ("通过", "合格")
                decisions[later.part] = on_pass if passed else on_fail
                break
    return skip, decisions, pending


_REPORT = re.compile(
    r"(?:已(?:经)?|刚(?:刚)?)(?:报了数|报完|给了数|报出结果|提交了结果|给出结果)"
)
_BLANK = re.compile(
    r"从(?:空白?表|空白页|空白文档|白纸|零).{0,5}(?:重[新填写]|开始|另写)"
)
_RECUR = re.compile(
    r"(?:回归|复测|复验).{0,8}(?:又|仍).{0,6}(?:老问题|故障|漏|出错|异常)"
)
_NEW_WORK = re.compile(
    r"(?:粗算|估|算一下|算下).{0,12}(?:脚本|方案|工具|代码).{0,5}(?:写|开发|制作|编写)"
)
_COPY = re.compile(
    r"(?:照|按|依照|参照)(?:着)?(?:去年|上一?[期次届轮]|旧|原有|老项目).{0,14}(?:模板|底稿|范本|脚本|图纸)"
)
_FIXED_TASK = re.compile(
    r"(?:问题|故障|错误|缺陷).{0,8}(?:改完了|修完了|修好了|已修复|已经修好)|(?:工单|故障).{0,4}(?:可[以]?关|已关闭|已结案)"
)


def _named_estimates(frames, result):
    """A response from the estimator settles their forecast, not a vendor gate."""
    updates = {}
    owners = set()
    for f in frames:
        q = f.text
        if _UNCONFIRMED.search(q) or life.SKIP.search(q):
            continue
        if "estimate" in _labels(q):
            who = re.match(
                r"(?:请|让|叫|由|安排)?([一-龥]{2,3}?)(?=负责|还得|估|算|测算|预估|核算)",
                q,
            )
            if who:
                owners.add(who[1])
        elif len(owners) == 1 and q.startswith(tuple(owners)):
            if _REPORT.search(q) and not re.search("未|没|不|暂估", q):
                updates["estimate"] = life.Update((), "估算负责人已给出结果。")
            elif re.search("还没给|还未报|尚未交|仍未给", q):
                updates["estimate"] = life.Update((f.part,), "估算结果仍待提交。")
                for label in ("dependency", "reuse"):
                    if result["routes"].get(label) == "learned" and not any(
                        label in other.evidence for other in frames
                    ):
                        updates[label] = life.Update((), "待交的是本方估算结果。")
        if _REFORECAST.search(q):
            updates.pop("estimate", None)
    return updates


def _status_cue(text):
    return bool(
        _EFFORT_REQUEST.search(text)
        or _REPORT.search(text)
        or _BLANK.search(text)
        or _NEW_WORK.search(text)
        or _COPY.search(text)
        or _FIXED_TASK.search(text)
        or re.search("到我手上|拿掉了", text)
        or _EFFORT_DONE.search(text)
        or _PAST_GAP.search(text)
        or (_REFORECAST.search(text) and _MISSED_EFFORT.search(text))
        or (_REPAIR_DONE.search(text) and _RESUME.search(text))
    )


def _reconcile_evidence(result, frames, book, body):
    """Resolve conflicts between confirmed actions and inferred labels."""
    updates = {}
    routes = result["routes"]
    evidence = {
        label: [
            f
            for f, row in zip(frames, result["events"], strict=True)
            if label in row["causes"] or label in f.evidence
        ]
        for label in ("dependency", "rework", "scope")
    }
    # Mentions of a previously missing resource can be embedded in a receipt.
    # Require all dependency evidence to be settled, even if another supplier
    # never specified an item that could be bound to a Condition.
    if (
        "dependency" in routes
        and evidence["dependency"]
        and all(
            _PAST_GAP.search(f.text)
            and not _UNCONFIRMED.search(f.text)
            and not chain._CONDITIONAL.search(f.text)
            and not re.search(
                "尚未|未能|还没|没(?:有)?(?:拿到|收到)|未(?:拿到|收到)|部分|仅|还差|仍缺|不全|才[能可]|等拿到|等收到|拿到.{0,8}后|收到.{0,8}后",
                f.text,
            )
            for f in evidence["dependency"]
        )
        and not any(d.active for d in book.duties.get("dependency", []))
    ):
        updates["dependency"] = life.Update((), "此前缺少的材料已收到。")
    # An omitted line in an estimate calls for a new estimate. A separate
    # faulty deliverable or a request to repair it must survive this check.
    if (
        "rework" in routes
        and "estimate" in routes
        and _REFORECAST.search(body)
        and _MISSED_EFFORT.search(body)
        and evidence["rework"]
        and all(
            life.LABOR.search(f.text) or _REFORECAST.search(f.text)
            for f in evidence["rework"]
        )
        and not re.search(
            "报错|不合格|验收失败|错误|返工|修复|返修|错了|被退回|交付件|打回", body
        )
        and not book.duties.get("rework")
    ):
        updates["rework"] = life.Update((), "漏项属于工作量估算，未发现交付错误。")
    # A change of owner alone is not an expansion of scope. Only discard
    # model-only suggestions when independent work has direct evidence.
    if (
        routes.get("scope") == "learned"
        and not evidence["scope"]
        and any(
            label in routes and label != "scope" for f in frames for label in f.evidence
        )
        and _TRANSFER.search(body)
        and "scope" not in book.duties
        and not re.search(
            "合同|原定|约定|范围|白送|白拿|赠送|免费|无偿|额外|追加|增补|加做|变更|要求|另加",
            body,
        )
    ):
        updates["scope"] = life.Update((), "工作改派没有增加交付范围。")
    return updates


def apply_responsibility(raw, result, role, protect=()):
    """Apply confirmed changes only. A caller's role alone never narrows the query."""
    if (
        result["comparison"]["status"] != "absent"
        and not (
            _COPY.search(raw)
            and re.search("重提|重新提出|加回", raw)
            and not re.search(r"元|万|[0-9]", raw)
        )
        and (
            not _HANDOVER.search(raw)
            or re.search(r"预算|费用|款|支出|实付|实耗|成本|金额|元|额度|\d", raw)
        )
    ) or len(result.get("events", ())) < 2:
        return result
    if _RECUR.search(raw) and re.search("修掉|要修|得修|返修", raw):
        frames = parse(raw)
        if len(frames) == len(result["events"]) and not re.search(
            "如果|假如|怎么点|字段名|举例|假设|演练设定|小说|并未发现", raw
        ):
            parts = tuple(f.part for f in frames if _RECUR.search(f.text))
            tail = "，".join(f.text for f in frames[parts[-1] - 1 :]) if parts else ""
            if re.search("修掉|要修|得修|返修", tail) and not re.search(
                "修好|已解决|已修复|不必|不用|无需|没有|并未|不需要|已改完", tail
            ):
                return life.project(
                    result,
                    frames,
                    protect,
                    {"rework": life.Update(parts, "回归检查发现原问题仍待修正。")},
                )
    if not (
        _HANDOVER.search(raw)
        or _TRANSFER.search(raw)
        or _status_cue(raw)
        or _PAUSE.search(raw)
        or _TEAM.search(raw)
        or re.search("拿到|已齐|已收|寄到|到齐", raw)
    ):
        return result
    frames = parse(raw)
    if not frames:
        return result
    body = "，".join(f.text for f in frames)
    focus = _focus(raw, frames, role)
    if not life.eligible(result, frames) and not (
        focus
        and _STAFFING.search(body)
        and result["guidance"]["kind"] == "unrelated"
        and len(frames) == len(result["events"])
        and all(f.intent in {"business", "uncertain"} for f in frames)
        and re.search("合同|交接|交班|驻场|上线|工单", body)
        and life.discourse_purpose(body) != "skip"
    ):
        return result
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
            or _status_cue(body)
            or re.search("拿到|已齐|已收|寄到|到齐", body)
        )
    ):
        return result
    book = Register()
    skip, decisions, pending = _alternatives(frames)
    conditional = False
    for f in frames:
        if (
            f.part in skip
            or f.intent == "definition"
            or (f.intent == "field" and not (handover and _DEFECT.search(f.text)))
            or (focus and f is frames[-1])
        ):
            continue
        if f.part in decisions:
            selected = decisions[f.part]
            _reduce(book, selected, f.part, role)
            book.changed.update(_labels(selected) & book.duties.keys())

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
    for label in pending - book.duties.keys():
        book.accept(Event(min(skip), label, Action.CLOSE))
    if chain._EITHER.search(body):
        book.duties.pop("dependency", None)
    routes = set(result["routes"])
    # A transfer may concern just one of several departments. When asked
    # for the complete handover, retain other explicitly assigned open work.
    if (
        handover
        and not focus
        and _TRANSFER.search(body)
        and "dependency" not in routes
        and "dependency" not in result["excluded"]
        and any(d.active and d.condition for d in book.duties.get("dependency", []))
        and not re.search(
            "已解决|无需再等|不再等|不用再等|不再依赖|已经开工|改用", body
        )
    ):
        book.changed.add("dependency")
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
    updates.update(_reconcile_evidence(result, frames, book, body))
    if not focus:
        updates.update(_named_estimates(frames, result))
        if (
            "reuse" in routes
            and _NEW_WORK.search(body)
            and not any("reuse" in f.evidence for f in frames)
            and not re.search(
                "复用|套用|沿用|拿来|照搬|底稿|模板|上次|现成|旧|原有", body
            )
        ):
            updates["reuse"] = life.Update((), "新建工作的估算未提到沿用旧成果。")
        if "工单" in body and re.search("已有|原有|原本|之前", body):
            failed = tuple(
                f.part
                for f in frames
                if re.search("又停了|又坏了|又断了|再次中断", f.text)
            )
            if (
                failed
                and re.search("等.{0,4}恢复|请.{0,4}修复|要修", body)
                and not re.search("已恢复|已修好|修完|复测通过", body)
            ):
                updates["rework"] = life.Update(failed, "已有服务再次中断，仍需修复。")
    if (
        (focus or handover)
        and "scope" in routes
        and "scope" not in book.duties
        and re.search(
            "合同(?:范围)?内|仍在原合同|按原约定|原合同(?:已包含|已涵盖)|不算增项", body
        )
        and not re.search(
            "额外|另加|合同(?:以|之)?外|新增|增项|免费加|合同未含|不在合同|合同不含",
            body,
        )
    ):
        updates["scope"] = life.Update((), "恢复的工作已在原合同范围内。")
    # A still-unfixed defect may have no original route after an unrelated
    # withdrawal. Conversely, renewing an order does not imply a failed test.
    repairs = book.duties.get("rework", [])
    if (
        handover
        and not focus
        and (
            "rework" not in routes
            and "rework" not in result["excluded"]
            and any(d.active for d in repairs)
            and re.search("故障|错[字列行]|没改|未改|未修|没修|要修|得修|返修", body)
        )
    ):
        updates["rework"] = life.Update(
            tuple(d.part for d in repairs if d.active), "仍有未解决的交付问题。"
        )
    if (
        (handover or focus or _TRANSFER.search(body) or _COPY.search(body))
        and "scope" in book.changed
        and "rework" in routes
        and not repairs
        and not (
            life.DEFECT.search(body)
            or life._BAD.search(body)
            or life._REDO.search(body)
        )
    ):
        updates["rework"] = life.Update((), "重新提出要求未涉及交付错误。")
    if not focus and "rework" in routes:
        # The fix and its verification are different transitions. Closing the
        # former cannot erase a still-blocked test or a request to plan it.
        pending_retest = tuple(
            f.part
            for f in frames
            if re.search(
                r"(?:才能|方能|没法|无法|还不能|尚未|还没).{0,3}复[测验]|(?:用|拿)什么.{0,6}(?:回归|复[测验])",
                f.text,
            )
        )
        if pending_retest and not re.search(
            "复[测验].{0,3}(?:通过|合格|已完成)|回归通过|不再复[测验]", body
        ):
            updates["rework"] = life.Update(pending_retest, "修复后的复测尚未完成。")
    return life.project(result, frames, protect, updates)
