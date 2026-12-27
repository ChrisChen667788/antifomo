"""Review explicit table continuations from a visible /bidroom/volumes response."""

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256

from forecast_io import Parser, ensure, identifier, instant, load, run

# These markers are intentionally narrow. Inferred adjacency is not evidence.
HEAD = re.compile(
    r"^(?:接上页|承上页|continued from previous page)(?:\s+|[：:]\s*)", re.IGNORECASE
)
TAIL = re.compile(
    r"(?:\s+|[，,；;]\s*)(?:续下页|下页续|continued on next page)$", re.IGNORECASE
)
CONFLICT = re.compile(
    r"不|严禁|禁止|无需|免予|除外|变更|取消|或由|改为|如果|若|无须|非必须|但|除非|仅限|须另|例外|变为|[<>≤≥=]|\b(?:no|not|never|except|unless|instead|optional|prohibited|if|replaced|without|waived|forbidden|excluding|but|cancelled)\b",
    re.IGNORECASE,
)
FINGERPRINT = re.compile("[a-f0-9]{64}")


def digest(value):
    return sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def fingerprint(value):
    ensure(isinstance(value, str) and FINGERPRINT.fullmatch(value))
    return value


def check(ok, code):
    if not ok:
        raise Blocked(code)


class Blocked(ValueError):
    """Only public, fixed reason codes may be emitted."""


def load_scope(view, plan, now):
    ensure(fingerprint(plan["basis"]) == view["basis"])
    ensure(
        type(plan["revision"]) is int
        and type(view["revision"]) is int
        and plan["revision"] == view["revision"] > 0
    )
    ensure(instant(view["as_of"]) <= now)
    policy = view["lot_access"]
    ensure(
        type(policy["restricted"]) is bool
        and isinstance(view["roles"], list)
        and set(view["roles"]).intersection(
            {"sales", "sa", "manager", "delivery", "legal", "finance"}
        )
    )
    if policy["restricted"] and "manager" not in view["roles"]:
        ensure(instant(policy["expires"]) > now)
    volumes = view["volumes"]
    ensure(isinstance(volumes, list) and len(volumes) <= 24)
    allowed = {}
    lots = set()
    for v in volumes:
        key = identifier(v["id"])
        ensure(
            key not in allowed
            and v["basis"] == view["basis"]
            and isinstance(v["lot"], str)
            and v["lot"]
            and v["lot"] not in lots
        )
        lots.add(v["lot"])
        allowed[key] = v
    return allowed


def index_volume(vol):
    check(not vol["block"] and not vol["invalid_prior"], "blocked_volume")
    check(vol["missing"] == [] and vol["manifest_missing"] == [], "missing_pages")
    total = vol["total"]
    ensure(
        type(total) is int
        and 1 <= total <= 3000
        and 1 <= len(vol["parts"]) <= 24
        and len(vol["rows"]) <= 4800
    )
    expected = 1
    parts = {}
    for n, p in enumerate(vol["parts"], 1):
        check(p["readable"] is True and p["status"] == "done", "unreadable")
        ensure(all(type(p[k]) is int for k in ("part", "start", "end", "count")))
        check(
            p["part"] == n and p["start"] == expected <= p["end"] <= total,
            "missing_pages",
        )
        ensure(isinstance(p["version"], str) and p["version"].startswith("volume-1/"))
        fingerprint(p["digest"])
        parts[n] = p
        expected = p["end"] + 1
    check(expected == total + 1, "missing_pages")
    by_ref = {}
    pages = defaultdict(list)
    lines = defaultdict(int)
    last = 0
    for row in vol["rows"]:
        ensure(all(type(row[k]) is int for k in ("page", "part", "line")))
        page, part = row["page"], row["part"]
        p = parts[part]
        lines[part] += 1
        check(
            row["line"] == lines[part]
            and page >= last
            and p["start"] <= page <= p["end"],
            "order",
        )
        last = page
        expected = digest(
            [vol["basis"], vol["id"], p["digest"], p["version"], row["line"]]
        )
        check(expected == row["ref"] and expected not in by_ref, "reference")
        ensure(isinstance(row["text"], str) and 0 < len(row["text"]) <= 10000)
        by_ref[expected] = row
        pages[page].append(row)
    check(
        len(pages) == total and all(lines[n] == p["count"] for n, p in parts.items()),
        "missing_rows",
    )
    return by_ref, pages, parts


def table_cells(text):
    ensure(isinstance(text, str))
    check(not re.search(r"[\r\n\x00-\x1f\ufffd]", text), "uncertain_text")
    sep = "｜" if "｜" in text else "|"
    check(not ("｜" in text and "|" in text), "mixed_separator")
    stripped = text.strip()
    if stripped.startswith(sep) and stripped.endswith(sep):
        stripped = stripped[1:-1]
    cells = [s.strip() for s in stripped.split(sep)]
    check(3 <= len(cells) <= 40 and all(cells), "missing_anchor")
    return cells


def stitch(vol, index, group):
    by_ref, pages, parts = index
    refs = group["refs"]
    ensure(isinstance(refs, list) and 2 <= len(refs) <= 100)
    check(
        len(set(refs)) == len(refs) and all(ref in by_ref for ref in refs),
        "unknown_row",
    )
    rows = [by_ref[r] for r in refs]
    headers = group.get("headers")
    if headers is not None:
        ensure(isinstance(headers, list) and len(headers) == len(rows))
        check(all(fingerprint(h) in by_ref for h in headers), "unknown_header")
        check(
            len(set(headers)) == len(headers) and not set(headers).intersection(refs),
            "header",
        )
    template = None
    col = group["column"]
    ensure(type(col) is int and 3 <= col <= 40)
    col -= 1
    anchor = None
    pieces = []
    trace = []
    for i, row in enumerate(rows):
        page = row["page"]
        if headers is not None:
            heading = by_ref[headers[i]]
            check(
                len(pages[page]) >= 2
                and pages[page][0] is heading
                and pages[page][1] is row,
                "header_position",
            )
            columns = table_cells(heading["text"])
            check(template is None or columns == template, "header_changed")
            template = columns
        if i:
            check(page == rows[i - 1]["page"] + 1, "nonadjacent")
            check(
                row is pages[page][int(headers is not None)]
                and rows[i - 1] is pages[page - 1][-1],
                "not_boundary",
            )
        check(row["status"] not in ("mapping", "scope", "exclude", "shared"), "scope")
        check(("｜" in row["text"]) == ("｜" in rows[0]["text"]), "mixed_separator")
        cells = table_cells(row["text"])
        check(col < len(cells), "column")
        check(
            template is None
            or (len(template) == len(cells) and template[:2] != cells[:2]),
            "header_shape",
        )
        body = cells.pop(col)
        # Columns one and two must identify the table and the business row.
        check(anchor is None or anchor == cells, "identity_or_condition")
        anchor = cells
        check(
            bool(HEAD.search(body)) == bool(i)
            and bool(TAIL.search(body)) == (i + 1 < len(rows)),
            "continuation",
        )
        piece = HEAD.sub("", TAIL.sub("", body)).strip()
        check(
            piece and not HEAD.search(piece) and not TAIL.search(piece), "continuation"
        )
        check(not CONFLICT.search(piece), "manual_condition")
        pieces.append(piece)
        p = parts[row["part"]]
        trace.append(
            {
                "page": page,
                "part": row["part"],
                "physical_page": page - p["start"] + 1,
                "line": row["line"],
                "ref": row["ref"],
                "source_sha256": p["digest"],
                "text_sha256": sha256(row["text"].encode()).hexdigest(),
            }
        )
    # Multiple quantitative fragments may be conflicting bounds rather than a continuation.
    check(
        sum(bool(re.search(r"\d", piece)) for piece in pieces) <= 1, "manual_condition"
    )
    return {
        "status": "candidate",
        "pages": trace,
        "column": col + 1,
        "joined": " ".join(pieces),
    }


def review(view, plan, *, now):
    ensure(set(plan) == {"basis", "revision", "groups"})
    volumes = load_scope(view, plan, now)
    groups = plan["groups"]
    ensure(isinstance(groups, list) and 1 <= len(groups) <= 1200)
    indexes = {}
    taken = set()
    results = []
    for n, group in enumerate(groups, 1):
        ensure(set(group) - {"headers"} == {"volume", "lot", "column", "refs"})
        key = identifier(group["volume"])
        ensure(key in volumes and volumes[key]["lot"] == group["lot"])
        ensure(isinstance(group["refs"], list) and 2 <= len(group["refs"]) <= 100)
        for ref in group["refs"]:
            ensure(fingerprint(ref) not in taken)
            taken.add(ref)
        try:
            if key not in indexes:
                indexes[key] = index_volume(volumes[key])
            result = stitch(volumes[key], indexes[key], group)
        except Blocked as exc:
            result = {"status": "manual", "reason": str(exc)}
        results.append({"group": n, **result})
    return {
        "mode": "offline_clause_candidates",
        "items": results,
        "manual": sum(item["status"] == "manual" for item in results),
    }


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument("--volumes", required=True)
    p.add_argument("--plan", required=True)
    p.add_argument("--include-text", action="store_true")
    args = p.parse_args()
    report = review(load(args.volumes), load(args.plan), now=datetime.now(UTC))
    if not args.include_text:
        for item in report["items"]:
            item.pop("joined", None)
    return report


if __name__ == "__main__":
    run(main)
