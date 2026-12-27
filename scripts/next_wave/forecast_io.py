"""Strict local JSON and point-in-time identifiers. No database or network."""

import argparse
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def ensure(ok):
    if not ok:
        raise ValueError("invalid_or_out_of_scope")


def instant(raw):
    ensure(
        isinstance(raw, str)
        and re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:[0-5]\d)", raw
        )
    )
    result = datetime.fromisoformat(raw)
    ensure(result.tzinfo is not None)
    return result.astimezone(UTC)


def day(raw):
    parsed = date.fromisoformat(raw)
    ensure(raw == parsed.isoformat())
    return parsed


def identifier(raw):
    ensure(isinstance(raw, str) and str(UUID(raw)) == raw)
    return raw


def fields(pairs):
    result = {}
    for key, value in pairs:
        ensure(key not in result)
        result[key] = value
    return result


def invalid(_):
    raise ValueError("invalid_json")


def load(path):
    path = Path(path)
    limit = 12 * 1024 * 1024
    ensure(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit)
    with path.open("rb") as src:
        raw = src.read(limit + 1)
    ensure(len(raw) <= limit)
    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=fields, parse_constant=invalid
    )
    ensure(type(data) is dict)
    return data


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("arguments")


def run(fn):
    try:
        print(json.dumps(fn(), allow_nan=False, indent=2))
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        AttributeError,
        OSError,
        RecursionError,
    ):
        print('{"error":"invalid_or_out_of_scope"}')
        raise SystemExit(2) from None
