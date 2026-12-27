"""Typed web input for quote-check-1. Operates on operator-supplied decimal strings."""

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

UNITS = {"CNY": 2, "EUR": 2, "USD": 2, "SGD": 2, "GBP": 2, "JPY": 0, "KWD": 3}
ROUND = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN}
Currency = Annotated[str, Field(pattern="^[A-Z]{3}$")]
Amount = Annotated[str, Field(pattern=r"^[0-9]{1,34}(\.[0-9]{1,8})?$")]
LineId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][A-Za-z0-9_.-]{0,63}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class QuoteLine(Strict):
    id: LineId
    currency: Currency
    quantity: Amount | None = None
    unit_price: Amount | None = None
    subtotal: Amount | None = None
    tax_included: bool | None = None
    tax_rate_pct: Amount | None = None
    tax_base: Amount | None = None
    declared_tax: Amount | None = None


class Quote(Strict):
    format_id: Literal["quote-check-1"] = Field(alias="schema")
    currency: Currency
    rounding: Literal["half_up", "half_even"]
    inclusive_split: Literal["tax_first", "net_first"] | None = None
    declared_total: Amount | None = None
    rows: list[QuoteLine] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def unique_rows(self):
        if len({r.id for r in self.rows}) != len(self.rows):
            raise ValueError("ambiguous line")
        return self


def money(raw, places, digits=34):
    if raw is None:
        return None
    integer, _, fraction = raw.partition(".")
    if len(fraction) > places or len(integer) > digits:
        return None
    return Decimal(raw)


def review(sheet: Quote):
    mode = ROUND[sheet.rounding]
    result = {"currency": sheet.currency, "status": "review", "issues": [], "rows": []}
    totals = {name: Decimal(0) for name in ("gross", "net", "tax")}
    with localcontext() as ctx:
        ctx.prec = 80
        for row in sheet.rows:
            issues = []
            entry = {
                "id": row.id,
                "currency": row.currency,
                "issues": issues,
                "original": row.model_dump(
                    exclude={"id", "currency"}, exclude_none=True
                ),
            }
            result["rows"].append(entry)
            if row.currency != sheet.currency:
                issues.append("currency_mismatch")
            digits = UNITS.get(row.currency)
            if digits is None:
                issues.append("unsupported_currency")
                continue
            unit = Decimal(1).scaleb(-digits)
            entry["minor_unit"] = str(unit)
            count = money(row.quantity, 6, 12)
            price = money(row.unit_price, 8, 16)
            subtotal = money(row.subtotal, digits)
            if not count:
                issues.append("quantity")
            if price is None:
                issues.append("unit_price")
            if subtotal is None:
                issues.append("subtotal_precision_or_missing")
            if issues:
                continue
            expected = (count * price).quantize(unit, rounding=mode)
            entry.update(
                expected_subtotal=format(expected, "f"),
                subtotal_delta_minor=str(int((subtotal - expected) / unit)),
            )
            if subtotal != expected:
                issues.append("subtotal_mismatch")
            base = money(row.tax_base, digits)
            declared = money(row.declared_tax, digits)
            rate = money(row.tax_rate_pct, 6, 3)
            if row.tax_included is None:
                issues.append("tax_flag_required")
            if base is None:
                issues.append("tax_base_required")
            if rate is None or rate > 100:
                issues.append("tax_rate_required")
            if "declared_tax" in row.model_fields_set and declared is None:
                issues.append("tax_precision")
            if row.tax_included and not sheet.inclusive_split:
                issues.append("inclusive_split_required")
            if issues:
                continue
            if row.tax_included:
                gross = expected
                tax_first = (gross * rate / (100 + rate)).quantize(unit, rounding=mode)
                net_first = (gross * 100 / (100 + rate)).quantize(unit, rounding=mode)
                entry["split_difference_minor"] = str(
                    int((tax_first + net_first - gross) / unit)
                )
                net = (
                    net_first
                    if sheet.inclusive_split == "net_first"
                    else gross - tax_first
                )
                tax = gross - net
            else:
                net = expected
                tax = (net * rate / 100).quantize(unit, rounding=mode)
                gross = net + tax
            if base != net:
                issues.append("tax_base_mismatch")
                entry["base_delta_minor"] = str(int((base - net) / unit))
            if declared is not None and declared != tax:
                issues.append("tax_mismatch")
                entry["tax_delta_minor"] = str(int((declared - tax) / unit))
            if issues:
                continue
            for key, value in (("gross", gross), ("net", net), ("tax", tax)):
                totals[key] += value
                entry[key] = format(value, "f")
        if any(r["issues"] for r in result["rows"]):
            result["issues"].append("unresolved_rows")
            return result
        if "declared_total" in sheet.model_fields_set:
            gross = money(sheet.declared_total, UNITS[sheet.currency])
            if gross is None:
                result["issues"].append("declared_total_precision")
                return result
            result["total_delta_minor"] = str(int((gross - totals["gross"]) / unit))
            if gross != totals["gross"]:
                result["issues"].append("total_mismatch")
                return result
        result.update(
            status="arithmetic_match",
            totals={k: format(v, "f") for k, v in totals.items()},
        )
    return result
