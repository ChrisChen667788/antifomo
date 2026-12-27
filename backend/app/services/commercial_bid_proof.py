"""Check only explicit lot and expiry statements in authorized supplier material."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.commercial_r10_packages import LOT, lot_key

BEIJING = ZoneInfo("Asia/Shanghai")
SCOPE = re.compile(r"^(?:适用(?:标包|包号)|限用标包)[：:]\s*(.+)$")
DATE = re.compile(
    r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?"
    r"(?:[ T]*(\d{1,2}):(\d{2})(?::(\d{2}))?)?(?:（北京时间）)?[。.]?$"
)
LABEL = re.compile(r"^(?:证书|报告|证明|授权|资质)?(?:有效期至|有效截止日|有效至|到期日|失效日期|有效期[：:]\s*(?:自.+?至)?)[：:]?\s*(.+)$")


def validity(package_key, lines, now, *, expires_at=None):
    ends = [datetime.fromisoformat(expires_at)] if expires_at else []
    lots, scope_error, date_error = set(), False, False
    for line in lines:
        line = line.strip()
        heading = LOT.match(line)
        explicit = SCOPE.match(line)
        if heading:
            lots.add(lot_key(heading[1] or heading[2]))
        elif explicit:
            lot = explicit[1].strip(" 。")
            if not re.fullmatch(r"[\w.-]+", lot):
                scope_error = True
            lots.add(lot_key(lot))
        text = LABEL.match(line)
        if not text:
            continue
        stamp = DATE.fullmatch(text[1].strip())
        if not stamp:
            date_error = True
            continue
        try:
            value = datetime(*(int(n or 0) for n in stamp.groups()), tzinfo=BEIJING)
            # A date alone is inclusive. An explicitly timed expiry is exclusive.
            ends.append(value if stamp[4] is not None else value + timedelta(days=1))
        except (OverflowError, ValueError):
            date_error = True
    earliest = min(ends) if ends else None
    reason = (
        "lot_conflict" if scope_error or (lots and lots != {lot_key(package_key)}) else
        "date_uncertain" if date_error else
        "expired" if earliest and now >= earliest else None
    )
    return {
        "reason": reason, "expires_at": earliest.isoformat() if earliest else None,
        "explicit_lot": bool(lots), "valid": not reason,
    }
