"""Shared request-local measurements and proof arithmetic for receipts and work.

Only a closed interpretation can become a Projection. An unfamiliar grammar
delegates to the existing specialist, a *known* evidence gap asks a question.
"""

import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from enterprise_balance import _number
from enterprise_business_events import OWNER, PARTS, Observation, Projection
from enterprise_event_dimensions import NUMBER
from enterprise_object_pair import ALIASES, AMOUNT


class Unsupported(Exception):
    """No decision by this solver."""


class NeedEvidence(Exception):
    """A recognized ledger would be unsafe to settle."""


def require(condition, issue="scope"):
    if not condition:
        raise NeedEvidence(issue)


@dataclass(frozen=True)
class Entry:
    part: int
    value: Fraction
    text: str
    heading: str
    owner: str
    phase: str

    def scaled(self, n):
        return replace(self, value=self.value * n)


@dataclass
class Ledger:
    unit: str
    events: list[Observation] = field(default_factory=list)
    balances: dict[str, Fraction] = field(default_factory=dict)

    @property
    def stage(self):
        return "receipt" if self.unit == "元" else "service"

    def write(self, row: Entry, side="evidence", action="add"):
        if action == "subtract":
            require(self.balances.get(side, -1) >= row.value)
        start = Fraction() if action == "set" else self.balances.get(side, Fraction())
        self.balances[side] = start + (
            -row.value if action == "subtract" else row.value
        )
        self.events.append(
            Observation(
                row.part,
                row.owner,
                side,
                self.stage,
                self.unit,
                row.value,
                action,
                installment=row.phase,
            )
        )

    def result(self, issue=""):
        domain = "income" if self.unit == "元" else "service"
        if issue:
            return Projection(domain, self.stage, (), issue=issue)
        require("baseline" in self.balances, "target")
        require("evidence" in self.balances, "bank" if self.unit == "元" else "actual")
        return Projection(
            domain,
            self.stage,
            tuple(self.events),
            self.balances["baseline"],
            self.balances["evidence"],
        )


_PHASE = re.compile(rf"(?<![共分前后合这])第?({NUMBER})期(?!各|每|合计|等额)")
_SCOPE = re.compile(
    OWNER.pattern + r"|[东西南北甲乙丙丁A-Z](?:分店|分公司|分部|片区)|企业客户|个人客户"
)


def _phase(text):
    return {str(_number(n)) for n in _PHASE.findall(text)}


def _owners(text):
    # Match the longer '东分店' before the generic '分店'.
    return set(_SCOPE.findall(text))


def _measures(clause, unit):
    for m in AMOUNT.finditer(clause):
        name = m["unit"]
        if ("元" if name == "万元" else ALIASES.get(name, name)) != unit:
            continue
        if clause[: m.start()].endswith("第"):
            continue
        if m[0] == "一单" and clause[: m.start()].endswith(
            ("这", "另", "上", "同", "下")
        ):
            continue
        if m[0] == "一次" and clause[m.end() :].startswith(("性", "方")):
            continue
        value = (
            Fraction(_number(m["num"]))
            * {None: 1, "千": 1000, "万": 10000, "亿": 10**8}[m["scale"]]
        )
        yield m, value * (10000 if name == "万元" else 1)


def read(body, unit):
    """Bind each suffix once. Keep headings local to the following list."""
    parts = PARTS.split(body)
    rows = []
    prev = ""
    for part, clause in enumerate(parts, 1):
        matches = list(_measures(clause, unit))
        start = 0
        for i, (m, value) in enumerate(matches):
            suffix = clause[m.end() :] if i + 1 == len(matches) else ""
            local = clause[start : m.start()] + "#" + suffix
            start = m.end()
            names = _owners(local) or (_owners(prev) if i == 0 else set())
            phases = _phase(local) or (_phase(prev) if i == 0 else set())
            if len(names) > 1 or len(phases) > 1:
                raise Unsupported
            rows.append(
                Entry(
                    part,
                    value,
                    local,
                    prev if i == 0 else "",
                    next(iter(names), ""),
                    next(iter(phases), ""),
                )
            )
        prev = "" if matches else clause
    if not rows:
        raise Unsupported
    return rows, "".join(parts[rows[-1].part :])


def select(rows, question, goal):
    """Only select distinct owners/periods on explicit evidence.

    A named share within a single joint credit/completion has to reconcile
    with its parent. Never assign an unlabelled credit to one of several goals.
    """
    for name, requested in (("owner", _owners(question)), ("phase", _phase(question))):
        labels = {getattr(r, name) for r in rows} - {""}
        if not labels:
            continue
        if len(requested) > 1:
            raise Unsupported
        goals = {getattr(r, name) for r in rows if goal.search(r.text)} - {""}
        if len(labels) == 1:
            if requested and labels != requested:
                raise Unsupported
            continue
        if not requested:
            if len(goals) != 1 or name == "owner":
                raise Unsupported
            requested = goals
        key = next(iter(requested))
        if key not in goals:
            raise Unsupported
        if (
            len(rows) >= 3
            and re.search("合计|一共|总计|共计|全市|全省|全国", rows[1].text)
            and "其中" in rows[2].text
        ):
            top, total, *parts = rows
            if not re.search("到账|入账|实收|完成|办结", total.text) or getattr(
                total, name
            ):
                raise Unsupported
            names = [getattr(r, name) for r in parts]
            require(
                key in names and all(names) and len(set(names)) == len(names),
                "allocation",
            )
            if name == "owner":
                require(all(n[-1] == key[-1] for n in names), "allocation")
            require(sum(r.value for r in parts) == total.value, "allocation")
            if any(
                re.search("未|待|取消|拟|退|计划|预计|重叠|重复|预约", r.text)
                for r in parts
            ):
                raise NeedEvidence("allocation")
            source = parts[names.index(key)]
            rows = [
                top,
                replace(
                    source,
                    text=source.text.replace("其中", "") + total.text,
                    heading="",
                ),
            ]
        else:
            if any(not getattr(r, name) for r in rows):
                # Legacy parser handles omitted subject after a project heading.
                if len(goals) > 1:
                    raise NeedEvidence("allocation")
                raise Unsupported
            rows = [r for r in rows if getattr(r, name) == key]
    return rows
