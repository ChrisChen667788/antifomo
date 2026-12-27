"""A comparison against a bound FTS snapshot. No URL from a release is fetched."""

from datetime import UTC, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError

from app.services import commercial_channels_uk as uk

_guard = Lock()
_retry = None


def wait_until(raw, now):
    try:
        if raw and raw.isascii() and raw.isdigit():
            target = now + timedelta(seconds=int(raw))
        else:
            target = parsedate_to_datetime(raw or "").astimezone(UTC)
        return max(now + timedelta(minutes=1), target)
    except (TypeError, ValueError, OverflowError, AttributeError):
        return now + timedelta(minutes=15)


def inspect(process, now):
    """Serialize a single check per worker. A rate limit pauses this worker, even for another project."""
    global _retry
    with _guard:
        if _retry and _retry > now:
            return {"state": "limited", "retry": _retry.isoformat()}
        try:
            key = process["ocid"]
            body = uk.capture_process(key)
            observed = uk.projection(body, key)
            latest = observed["notices"][-1]["notice"]
            release = next(x for x in uk._json(body)["releases"] if x["id"] == latest)
            attachments = release["tender"].get("documents", [])
            if not isinstance(attachments, list):
                raise TypeError
            before = {x["notice"] for x in process["notices"]}
            after = {x["notice"] for x in observed["notices"]}
            return {
                "state": "incomplete"
                if before - after
                else "match"
                if observed["fingerprint"] == process["fingerprint"]
                else "changed",
                "fingerprint": observed["fingerprint"],
                "latest": latest,
                "documents": len(attachments),
                "new": sorted(after - before),
                "missing": sorted(before - after),
                "retry": (now + timedelta(minutes=1)).isoformat(),
            }
        except HTTPError as err:
            if err.code in (429, 503):
                _retry = wait_until((err.headers or {}).get("Retry-After"), now)
                return {"state": "limited", "retry": _retry.isoformat()}
        except (
            HTTPException,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            OverflowError,
        ):
            pass
    return {"state": "unavailable", "retry": (now + timedelta(minutes=5)).isoformat()}
