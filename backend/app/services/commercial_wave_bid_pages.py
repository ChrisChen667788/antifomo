"""Projection of existing authorised V3 rows, with physical page evidence."""

import re
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

from app.services.commercial_runtime import digest
from app.services.commercial_v3_volumes_proofs import POINTS, coverage

HEAD = re.compile(
    r"^(?:接上页|承上页|continued from previous page)(?:\s+|[：:]\s*)", re.IGNORECASE
)
TAIL = re.compile(
    r"(?:\s+|[，,；;]\s*)(?:续下页|下页续|continued on next page)$", re.IGNORECASE
)
CONDITION = re.compile(
    r"不|严禁|禁止|无需|免予|除外|变更|取消|或由|改为|如果|若|无须|非必须|但|除非|仅限|须另|例外|变为|[<>≤≥=]|\b(?:no|not|never|except|unless|instead|optional|prohibited|if|replaced|without|waived|forbidden|excluding|but|cancelled)\b",
    re.IGNORECASE,
)
EXCLUDED = {"scope", "mapping", "shared", "exclude"}


def location(row, vol):
    return {
        **{k: row[k] for k in ("part", "page", "line", "ref")},
        "document": vol["parts"][row["part"] - 1]["digest"],
        "text_sha256": sha256(row["text"].encode()).hexdigest(),
    }


def readable(vol):
    return (
        bool(vol["rows"])
        and not any(
            vol[key]
            for key in ("block", "invalid_prior", "missing", "manifest_missing")
        )
        and all(p["readable"] and p["status"] == "done" for p in vol["parts"])
    )


def cells(line):
    text = line["text"].strip()
    delimiter = "｜" if "｜" in text else "|"
    if delimiter == "｜" and "|" in text or re.search(r"[\x00-\x1f\ufffd]", text):
        return ()
    if text.startswith(delimiter) and text.endswith(delimiter):
        text = text[1:-1]
    parts = tuple(item.strip() for item in text.split(delimiter))
    return parts if 3 <= len(parts) <= 40 and all(parts) else ()


def continuations(vol):
    """Only propose automatic joins on explicit two-way continuation marks."""
    pages = defaultdict(list)
    for row in vol["rows"]:
        pages[row["page"]].append(row)
    taken = set()
    for page, rows in pages.items():
        first = rows[-1]
        fields = cells(first)
        tails = [
            col for col, cell in enumerate(fields) if col >= 2 and TAIL.search(cell)
        ]
        if first["ref"] in taken or not tails:
            continue
        candidate = [first]
        col = tails[0]
        header = cells(rows[0]) if len(rows) > 1 else ()
        current = page
        complete = False
        while len(candidate) < 100:
            other = pages.get(current + 1)
            if not other:
                break
            pos = (
                1
                if header
                and len(other) > 1
                and cells(other[0]) == header
                and header[:2] != fields[:2]
                else 0
            )
            nxt = other[pos]
            check = cells(nxt)
            if (
                len(check) != len(fields)
                or check[:col] + check[col + 1 :] != fields[:col] + fields[col + 1 :]
                or ("｜" in nxt["text"]) != ("｜" in first["text"])
                or not HEAD.search(check[col])
            ):
                break
            taken.add(nxt["ref"])
            candidate.append(nxt)
            if not TAIL.search(check[col]):
                complete = True
                break
            if other[-1] is not nxt:
                break
            current += 1
        parts = [HEAD.sub("", TAIL.sub("", cells(r)[col])).strip() for r in candidate]
        usable = (
            complete
            and len(tails) == 1
            and not HEAD.search(fields[col])
            and all(r["status"] not in EXCLUDED for r in candidate)
            and all(
                p
                and not HEAD.search(p)
                and not TAIL.search(p)
                and not CONDITION.search(p)
                for p in parts
            )
            and sum(bool(re.search(r"\d", p)) for p in parts) <= 1
        )
        yield {
            "column": col + 1,
            "trace": [location(r, vol) for r in candidate],
            "status": "candidate" if usable else "manual",
            "joined": " ".join(parts) if usable else None,
        }


def issue(row):
    """A proof approved on a different lot is never authority for this line."""
    if row["status"] in {"scope", "mapping"}:
        return "scope"
    if not row["owner"]:
        return "assign"
    reply = row.get("response")
    if not reply or reply["actor"] != row["owner"] or not reply.get("proofs"):
        return "attach"
    check = row.get("check")
    if not check or not check["usable"] or not check["match"]:
        return "repair"
    review = row.get("review")
    if (
        row["status"] != "approved"
        or not review
        or not review["approve"]
        or review["actor"] == reply["actor"]
    ):
        return "confirm"
    return None


def audit(vol):
    if not readable(vol):
        return {"state": "incomplete", "gaps": [], "continuations": [], "verified": 0}
    findings = []
    passed = 0
    for row in vol["rows"]:
        if row["status"] in {"shared", "exclude"} or not (
            row["needs_proof"] or row.get("check")
        ):
            continue
        reason = issue(row)
        if reason:
            findings.append(
                {
                    "position": location(row, vol),
                    "owner": row["owner"],
                    "reason": reason,
                }
            )
        else:
            passed += 1
    return {
        "state": "inspect",
        "gaps": findings,
        "verified": passed,
        "continuations": list(continuations(vol)),
    }


def delay(vol, proofs, dates):
    if not readable(vol):
        raise ValueError("volume")
    original = {k: date.fromisoformat(vol[k][:10]) for k in POINTS}
    new = {k: date.fromisoformat(dates.get(k, original[k].isoformat())) for k in POINTS}
    if (
        any(new[k] < original[k] for k in POINTS)
        or new["deadline"] <= original["deadline"]
        or not new["deadline"] <= new["opening"] <= new["performance"]
    ):
        raise ValueError("dates")
    future = {k: v.isoformat() for k, v in new.items()}
    docs = {p["id"]: p for p in proofs}
    tasks = []
    for row in vol["rows"]:
        if row["status"] in {"shared", "exclude"} or not (
            row["needs_proof"] or row.get("check")
        ):
            continue
        prior = issue(row)
        affected = set()
        if prior is None:
            for chain in row["check"]["match"]:
                affected.update(coverage([docs[key] for key in chain], future))
        if prior or affected:
            tasks.append(
                {
                    "position": location(row, vol),
                    "owner": row["owner"],
                    "reason": prior or "renew",
                    "missing": sorted(affected),
                }
            )
    return {"dates": future, "tasks": tasks, "notified": False}


def track(vol, text, targets):
    """Trace whole row IDs; do not confuse a shorter row with its neighbouring ID."""
    if not readable(vol) or len(set(targets)) != len(targets):
        raise ValueError("targets")
    rows = defaultdict(list)
    pattern = re.compile(
        r"(?<![a-zA-Z0-9_./-])(?:"
        + "|".join(map(re.escape, targets))
        + r")(?![a-zA-Z0-9_./-])"
    )
    hits = Counter(pattern.findall(text))
    counts = Counter()
    for row in vol["rows"]:
        if row["status"] not in EXCLUDED:
            local = Counter(pattern.findall(row["text"]))
            counts.update(local)
            for name in local:
                rows[name].append(location(row, vol))
    return [
        {
            "label": key,
            "positions": rows[key],
            "status": "candidate" if counts[key] == 1 and hits[key] == 1 else "manual",
            "in_reply": hits[key],
            "reply_digest": digest(text),
        }
        for key in targets
    ]
