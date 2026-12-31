"""Exact, unit-checked algebra for one budget question. No NLP or model calls."""

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from math import prod


class Unresolved(ValueError):
    """A material fact is missing. Codes only, never interpolate query values."""


@dataclass(frozen=True)
class Measure:
    value: Fraction
    unit: str

    def combine(self, other, sign=1):
        if self.unit != other.unit:
            raise Unresolved("unit")
        return Measure(self.value + sign * other.value, self.unit)


@dataclass(frozen=True)
class Factor:
    quantity: Measure
    per: tuple[str, ...] = ()


def product(factors):
    """Cancel explicit denominators regardless of the order of the factors."""
    dims = Counter(f.quantity.unit for f in factors)
    dims.subtract(d for f in factors for d in f.per)
    # Person × time is effort. Calendar days are deliberately not work hours.
    if dims["staff"] == 1:
        for duration, effort in (
            ("hour", "hour"),
            ("day", "person-day"),
            ("month", "person-month"),
        ):
            if dims[duration] > 0:
                dims.subtract(("staff", duration))
                dims.update((effort,))
                break
    if sum(abs(n) for n in dims.values()) != 1 or not +dims:
        raise Unresolved("unit")
    return Measure(prod(f.quantity.value for f in factors), next(iter(+dims)))


@dataclass
class Book:
    """Journal with a single current authorization and a separate realized side."""

    plan: Measure
    actual: Measure | None = None
    rates: dict = field(default_factory=dict)
    steps: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    checkpoint: Measure | None = None

    def note(self, reason):
        if reason not in self.steps:
            self.steps.append(reason)

    def convert(self, x):
        if self.plan.unit == x.unit:
            return x
        key = (x.unit, self.plan.unit)
        if key not in self.rates:
            raise Unresolved("unit")
        self.note("按题中明确的折算关系逐项换算。")
        return Measure(x.value * self.rates[key], self.plan.unit)

    def amend(self, x, sign, *, confirmed=False):
        if self.actual is not None and not confirmed:
            raise Unresolved("plan")
        if x.unit == "ratio":
            x = Measure(self.plan.value * x.value, self.plan.unit)
        self.plan = (
            self.convert(x) if sign == 0 else self.plan.combine(self.convert(x), sign)
        )
        if self.plan.value < 0:
            raise Unresolved("plan")
        self.note("先更新已生效的额度，再核对支出。")

    def post(self, x, mode="add"):
        x = self.convert(x)
        if mode == "part":
            if not self.actual or x.value > self.actual.value:
                raise Unresolved("sum")
            self.checkpoint = self.checkpoint or self.actual
            self.parts.append(x.value)
            if sum(self.parts) > self.checkpoint.value:
                raise Unresolved("sum")
            self.note("已包含的明细不再重复入账。")
            return
        if mode == "total" and self.actual and self.actual != x:
            raise Unresolved("sum")
        if mode == "cumulative":
            if self.actual and self.actual.value > x.value:
                raise Unresolved("sum")
            self.note("以最新累计数替代此前各笔，保留后续增量。")
            self.actual = x
        elif mode == "subtract":
            if self.actual is None:
                raise Unresolved("sum")
            self.actual = self.actual.combine(x, -1)
            self.note("从已发生总量扣除已确认的冲减项。")
        else:
            if self.actual and mode != "total":
                self.note("逐项合并同一口径的实耗。")
                self.actual = self.actual.combine(x)
            else:
                self.actual = x

    def close(self, complete_parts=False):
        if not self.actual or self.actual.value < 0:
            raise Unresolved("partial")
        if complete_parts and self.parts and sum(self.parts) != self.checkpoint.value:
            raise Unresolved("sum")
        self.note("计划和实耗以同一单位精确比较，不作四舍五入。")
        return "equal" if self.actual == self.plan else "different"
