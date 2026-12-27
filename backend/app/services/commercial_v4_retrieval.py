"""Permission-first retrieval over current project attachments and approved, scoped aliases.

An optional static table or pinned BGE checkpoint is read only from operator configuration.
No HTTP request or user-controlled model path. No answers or automatic approvals.
"""

import json
import math
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from time import perf_counter
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.services import commercial_v4_bge as bge
from app.services.commercial_bidroom import ensure, valid
from app.services.commercial_runtime import digest

ACTIONS = {
    "case",
    "alias",
    "approve_alias",
    "retire_alias",
    "build",
    "activate",
    "rollback",
    "purge",
}
MANAGER = {"approve_alias", "retire_alias", "build", "activate", "rollback", "purge"}
CODE = re.compile(
    r"(?<![A-Za-z0-9_./-])(?=[A-Za-z0-9_./-]*\d)[A-Za-z][A-Za-z0-9]*(?:[-./_][A-Za-z0-9]+)*(?![A-Za-z0-9_./-])"
)
WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
NEGATIVE = re.compile(
    r"未通过|未满足|不符合|不能|拒收|除非|不支持|未验收|不满足|失败|\b(?:not|failed|unless|rejected|except)\b",
    re.IGNORECASE,
)
STOP = {
    "the",
    "of",
    "is",
    "to",
    "please",
    "for",
    "show",
    "and",
    "or",
    "a",
    "in",
    "an",
    "does",
    "i",
    "can",
}
SPLIT = re.compile(r"\s+and\s+|并且|以及|同时满足|且|[；;]", re.IGNORECASE)
AMOUNT = re.compile(
    r"(?P<currency>USD|CNY|GBP|SGD|人民币|美元|元)?\s*(?P<number>\d{1,14}(?:\.\d{1,6})?)\s*(?P<scale>万)?\s*(?P<unit>人民币|美元|元|USD|CNY|GBP|SGD)?",
    re.IGNORECASE,
)
LESS = re.compile(
    r"(?:少于|小于|低于|less than|under|<)\s*" + AMOUNT.pattern, re.IGNORECASE
)
DATE = re.compile(r"(?<!\d)(\d{4}-\d\d-\d\d)(?!\d)")
CURRENCIES = {"美元": "USD", "人民币": "CNY", "元": "CNY"}
TOKENIZER = "ascii-han-2-v1"
MAX_INDEX = 1200


def tokens(value):
    terms = set()
    for word in WORDS.findall(value.casefold()):
        if word in STOP:
            continue
        if not word.isascii() and len(word) > 1:
            terms.update(word[i : i + 2] for i in range(len(word) - 1))
        else:
            terms.add(word)
    return terms


def number(match):
    currency = (match["currency"] or match["unit"] or "").upper()
    return CURRENCIES.get(currency, currency), Decimal(match["number"]) * (
        10000 if match["scale"] else 1
    )


def conditions(query, now, zone):
    result = {}
    less = LESS.search(query)
    if less:
        currency, amount = number(less)
        result.update(currency=currency or "CNY", below=str(amount))
        query = query.replace(less[0], " ")
    if "下月前" in query:
        today = now.astimezone(ZoneInfo(zone)).date()
        result["before"] = (
            (today.replace(day=28) + timedelta(days=4)).replace(day=1).isoformat()
        )
        query = query.replace("下月前", " ")
    return result, query.strip(" ,，、")


def allowed(text, limits):
    if "below" in limits:
        amounts = [
            number(m) for m in AMOUNT.finditer(text) if m["unit"] or m["currency"]
        ]
        if (
            len(amounts) != 1
            or amounts[0][0] != limits["currency"]
            or amounts[0][1] >= Decimal(limits["below"])
        ):
            return False
    if "before" in limits:
        dates = DATE.findall(text)
        try:
            if len(dates) != 1 or date.fromisoformat(dates[0]) >= date.fromisoformat(
                limits["before"]
            ):
                return False
        except ValueError:
            return False
    return True


def _model():
    checkpoint = os.getenv("AF_DOCUMENT_BGE_DIR", "")
    if checkpoint:
        return bge.manifest(checkpoint)
    path = os.getenv("AF_DOCUMENT_EMBEDDINGS", "")
    if not os.path.isabs(path) or not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as file:
            raw = file.read(8_000_001)
        if len(raw) > 8_000_000:
            return None
        table = json.loads(raw)
        dim = table["dimension"]
        if type(dim) is not int or not 2 <= dim <= 256 or not table["vectors"]:
            return None
        for key, vec in table["vectors"].items():
            if (
                len(key) > 64
                or len(vec) != dim
                or not all(
                    type(n) in {float, int} and math.isfinite(n) and abs(n) <= 1e6
                    for n in vec
                )
            ):
                return None
        return {**table, "id": sha256(raw).hexdigest(), "tokenizer": TOKENIZER}
    except (
        OSError,
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
    ):
        return None


def vector(text, model, *, query=False):
    if model["id"] == bge.IDENTITY:
        values = bge.encode(model, [text], query=query)
        return values[0] if values else None
    features = [
        model["vectors"][word]
        for word in sorted(tokens(text))
        if word in model["vectors"]
    ]
    if not features:
        return None
    values = [sum(nums) for nums in zip(*features, strict=True)]
    norm = math.sqrt(sum(x * x for x in values))
    return [round(x / norm, 6) for x in values] if norm else None


def corpus(snapshot, as_of=None):
    rows = {}
    for document in snapshot["documents"]:
        if as_of and (
            not document.get("indexed_at")
            or datetime.fromisoformat(document["indexed_at"]) > as_of
        ):
            continue
        previous = None
        for ordinal, row in enumerate(document["rows"]):
            # A historical date can undo a later supersession, never a
            # missing authorization, unreadable page or unreviewed OCR.
            if row.get("issue") or row["mode"] not in {"text", "inserted", "ocr"}:
                continue
            if row["mode"] == "ocr":
                review = (row.get("correction") or {}).get("review") or {}
                if (
                    not row.get("verified")
                    or not review.get("at")
                    or (as_of and datetime.fromisoformat(review["at"]) > as_of)
                ):
                    continue
            edge = row.get("edge")
            old = bool(
                as_of
                and edge
                and edge["action"] == "supersede"
                and datetime.fromisoformat(edge["published"]) > as_of
            )
            if not row["usable"] and not old:
                continue
            if (
                as_of
                and row["mode"] == "ocr"
                and datetime.fromisoformat(row["correction"]["at"]) > as_of
            ):
                continue
            rows[row["ref"]] = {
                "text": row["effective"],
                "ref": row["ref"],
                "volume": document["volume"],
                "page": row["page"],
                "document": document["id"],
                "_ordinal": ordinal,
                "_run": ordinal,
                "_mode": row["mode"],
                "_sheet": row.get("sheet"),
                "location": row["location"],
                "negative": bool(NEGATIVE.search(row["effective"])),
            }
            current = rows[row["ref"]]
            if (
                previous
                and previous["_ordinal"] + 1 == ordinal
                and previous["page"] == current["page"]
                and previous["text"] == current["text"]
                and _overlap(previous, current)
            ):
                current["_run"] = previous["_run"]
            previous = current
    return rows


def mark(rows):
    return digest([(key, digest(item["text"])) for key, item in sorted(rows.items())])


def compatible(index, model, rows):
    if not index or not model:
        return False
    vectors = index.get("vectors")
    dimension = model["dimension"]
    if (
        index.get("id") != model["id"]
        or index.get("mark") != mark(rows)
        or index.get("tokenizer") != model.get("tokenizer", TOKENIZER)
        or index.get("dimension") != dimension
        or not isinstance(vectors, dict)
        or vectors.keys() != rows.keys()
    ):
        return False
    if model["id"] == bge.IDENTITY:
        return dimension == bge.DIMENSION and all(
            bge.unpack(v) is not None for v in vectors.values()
        )
    return all(
        isinstance(vector, list)
        and len(vector) == dimension
        and all(type(n) in (int, float) and -1 <= n <= 1 for n in vector)
        and math.isclose(sum(n * n for n in vector), 1, abs_tol=0.00005)
        for vector in vectors.values()
    )


def index_summary(index, watermark):
    if not index:
        return None
    coverage = len(index["vectors"])
    return {
        "current": index["mark"] == watermark,
        "count": coverage if index["mark"] == watermark else None,
        "missing": sum(v is None for v in index["vectors"].values())
        if index["mark"] == watermark
        else None,
        "model": index["id"],
        "dimension": index["dimension"],
        "tokenizer": index["tokenizer"],
    }


def aliases(state, auth):
    return [
        dict(item, live=valid(auth, item.get("review")))
        for item in state.get("aliases", [])
        if valid(auth, item["author"])
    ]


def _group(oid):
    return "holdout" if int(digest(str(oid))[:8], 16) % 5 == 0 else "tuning"


def summary(state, snapshot, auth, oid):
    rows = corpus(snapshot)
    watermark = mark(rows)
    return {
        "partition": _group(oid),
        "available": len(rows),
        "aliases": aliases(state, auth),
        "cases": len(_cases(state, auth, rows)),
        "indices": {
            k: index_summary(state.get(k), watermark)
            for k in ("active", "shadow", "previous")
        },
    }


def _cases(state, auth, rows):
    return [
        sample
        for sample in state.get("cases", [])
        if valid(auth, sample["author"])
        and (not sample["expected"] or sample["expected"] in rows)
    ]


def change(cmd, state, snapshot, stamp, auth, now):
    if cmd.action == "alias":
        items = state.setdefault("aliases", [])
        ensure(
            len(items) < 100
            and not re.search(
                r"\d|USD|GBP|CNY|SGD|[$¥£€]", cmd.term + cmd.translation, re.IGNORECASE
            ),
            "inspection_alias",
            422,
        )
        items.append(
            {
                "id": str(uuid4()),
                "author": stamp,
                "term": cmd.term,
                "translation": cmd.translation,
                "domain": cmd.domain,
                "reason": cmd.reason,
            }
        )
        return
    if cmd.action in {"approve_alias", "retire_alias"}:
        item = next(
            (e for e in state.get("aliases", []) if e["id"] == str(cmd.entry)), None
        )
        ensure(item and valid(auth, item["author"]), "inspection_alias")
        if cmd.action == "retire_alias":
            state["aliases"].remove(item)
        else:
            ensure(item["author"]["actor"] != stamp["actor"], "separate", 403)
            item["review"] = stamp
        return
    rows = corpus(snapshot)
    watermark = mark(rows)
    if cmd.action == "case":
        samples = state.setdefault("cases", [])
        ensure(
            len(samples) < 80 and (not cmd.expected or cmd.expected in rows),
            "inspection_sample",
            422,
        )
        samples.append(
            {
                "author": stamp,
                "query": cmd.query,
                "domain": cmd.domain,
                "expected": cmd.expected,
                "mark": watermark,
                "id": str(uuid4()),
            }
        )
        return
    if cmd.action == "purge":
        for key in ("active", "shadow", "previous"):
            state.pop(key, None)
        return
    if cmd.action == "build":
        model = _model()
        ensure(model, "inspection_model", 503)
        ensure(0 < len(rows) <= MAX_INDEX, "volume_limit", 413)
        shadow = state.get("shadow")
        if not shadow or shadow["mark"] != watermark or model["id"] != shadow["id"]:
            shadow = {
                "mark": watermark,
                "id": model["id"],
                "tokenizer": model["tokenizer"],
                "dimension": model["dimension"],
                "vectors": {},
            }
        pending = [k for k in sorted(rows) if k not in shadow["vectors"]]
        if pending and model["id"] == bge.IDENTITY:
            keys = pending[:8]
            values = bge.encode(model, [rows[key]["text"] for key in keys])
            ensure(values, "inspection_model", 503)
            shadow["vectors"].update(zip(keys, map(bge.pack, values), strict=True))
        else:
            for key in pending[:64]:
                shadow["vectors"][key] = vector(rows[key]["text"], model)
        state["shadow"] = shadow
        return
    index = state.get("shadow" if cmd.action == "activate" else "previous")
    ensure(
        index
        and index["mark"] == watermark
        and set(index["vectors"]) == set(rows)
        and all(index["vectors"].values()),
        "inspection_watermark",
    )
    model = _model()
    ensure(compatible(index, model, rows), "inspection_model", 503)
    if cmd.action == "activate":
        if state.get("active"):
            state["previous"] = {
                **state["active"],
                "until": (now + timedelta(days=7)).isoformat(),
            }
        del state["shadow"]
    else:
        ensure(index["until"] > now.isoformat(), "inspection_expired")
        del state["previous"]
    state["active"] = index


def _terms(question, domain, approved):
    output = []
    for entry in approved:
        if not entry["live"] or entry["domain"].casefold() != domain.casefold():
            continue
        for key, other in (("term", "translation"), ("translation", "term")):
            phrase = entry[key]
            pattern = re.escape(phrase)
            if phrase.isascii():
                pattern = r"(?<![a-zA-Z0-9_/-])" + pattern + r"(?![a-zA-Z0-9_/-])"
            if re.search(pattern, question, re.IGNORECASE):
                output.append({"text": entry[other], "reason": entry["reason"]})
    return output[:8]


def _branch(rows, q):
    words = tokens(q)
    hits = []
    for row in rows:
        text = row["text"].casefold()
        if "_terms" not in row:
            row["_terms"] = tokens(text)
        overlap = len(words & row["_terms"])
        score = (2 if q and q.casefold() in text else 0) + overlap / max(1, len(words))
        if score > 0:
            hits.append((score, row["ref"]))
    return [key for _, key in sorted(hits, key=lambda pair: (-pair[0], pair[1]))]


def _rrf(branches):
    scores = defaultdict(float)
    for branch in branches:
        for rank, key in enumerate(branch, 1):
            scores[key] += 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))


def _keep_counter(order, rows):
    if not order:
        return order
    for negative in (True, False):
        if not any(rows[k]["negative"] == negative for k in order[:5]):
            match = next((k for k in order if rows[k]["negative"] == negative), None)
            if match:
                order.remove(match)
                order.insert(4, match)
    return order


def _near(value):
    return re.sub(r"(?<!\d)0+(?=\d)", "", re.sub(r"[-_./]", "", value.casefold()))


QUALIFIER = re.compile(
    r"试点|正式|生产|部署|交付|验收|测试|除外|不得|禁止|不含|含税|未税|人民币|美元|英镑|分钟|小时|工作日|天|万元|元|年|月|日|[%¥£€$]|\b(?:USD|SGD|GBP|CNY|pilot|production|trial|except|before|after|days?|months?|hours?)\b",
    re.IGNORECASE,
)


def _overlap(first, second):
    # Only neighboring source lines or paragraph runs can be folded. Cells
    # and tables can repeat text independently, so keep them separate.
    if (
        first.get("_sheet")
        or second.get("_sheet")
        or any(
            "/tbl." in r["location"] or "!" in r["location"] for r in (first, second)
        )
        or first["negative"] != second["negative"]
        or first.get("_mode") != second.get("_mode")
    ):
        return False
    a, b = first["text"], second["text"]
    # A changed amount, identifier or explicit exception must remain visible.
    if (
        re.findall(r"[-+]?\d+(?:[.,/-]\d+)*%?", a)
        != re.findall(r"[-+]?\d+(?:[.,/-]\d+)*%?", b)
        or CODE.findall(a) != CODE.findall(b)
        or NEGATIVE.findall(a) != NEGATIVE.findall(b)
        or QUALIFIER.findall(a) != QUALIFIER.findall(b)
    ):
        return False
    threshold = max(20, math.ceil(0.7 * max(len(a), len(b))))
    if min(len(a), len(b)) < threshold:
        return False
    if a in b or b in a:
        return True
    # Exact suffix/prefix in source order, without trimming differences away.
    start = a.find(b[:threshold], max(0, len(a) - len(b)))
    while start != -1:
        if b.startswith(a[start:]):
            return True
        start = a.find(b[:threshold], start + 1)
    return False


def _distinct(order, rows):
    # Only fold against retained hits. A chain of overlapping windows cannot
    # hide a non-overlapping end. Keep all reference IDs for manual review.
    chosen = {}
    exact_runs = {}
    folded = defaultdict(list)
    result = []
    for key in order:
        row = rows[key]
        if row.get("document") is not None and "_ordinal" in row:
            scope = (row["volume"], row["document"], row["page"])
            n = row["_ordinal"]
            run = (*scope, row.get("_run", n))
            if run in exact_runs:
                folded[exact_runs[run]].append(key)
                continue
            left = chosen.get((*scope, n - 1))
            right = chosen.get((*scope, n + 1))
            if left and _overlap(rows[left], row):
                folded[left].append(key)
                continue
            if right and _overlap(row, rows[right]):
                folded[right].append(key)
                continue
            chosen[(*scope, n)] = key
            exact_runs[run] = key
        result.append(key)
    return result, folded


def rank(rows, query, domain, approved, limits, index=None, model=None, rerank=False):
    ids = {i.casefold() for i in CODE.findall(query)}
    candidates = []
    near = []
    for row in rows.values():
        if not allowed(row["text"], limits):
            continue
        identifiers = (
            {i.casefold() for i in CODE.findall(row["text"])} if ids else set()
        )
        if ids and not ids.issubset(identifiers):
            if {_near(i) for i in ids} & {_near(i) for i in identifiers}:
                near.append(row["ref"])
            continue
        candidates.append(row)
    extra = _terms(query, domain, approved)
    literal = _branch(candidates, query) if query else [r["ref"] for r in candidates]
    branches = [literal, *[_branch(candidates, a["text"]) for a in extra]]
    vector_hits = []
    features = vector(query, model, query=True) if query and model and index else None
    if features:
        for item in candidates:
            vec = index["vectors"].get(item["ref"])
            if vec:
                score = (
                    bge.cosine(features, vec)
                    if model["id"] == bge.IDENTITY
                    else sum(a * b for a, b in zip(features, vec, strict=True))
                )
                if score is not None and score >= 0.6:
                    vector_hits.append((score, item["ref"]))
        branches.append([key for _, key in sorted(vector_hits, reverse=True)])
    order = _rrf(branches)
    reranked = 0
    # Keep the original order unless all bounded batches finish.
    if (
        rerank
        and len(order) <= 128
        and all(
            sum(len(rows[k]["text"]) for k in order[i : i + 16]) <= 8000
            for i in range(0, len(order), 16)
        )
    ):
        order.sort(key=lambda k: query.casefold() not in rows[k]["text"].casefold())
        reranked = len(order)
    candidates_count = len(order)
    order, folded = _distinct(order, rows)
    order = _keep_counter(order, rows)
    groups = {rows[key]["volume"] for key in order}
    return {
        "query": query,
        "original": _distinct(literal, rows)[0][:5],
        "raw_count": candidates_count,
        "collapsed": candidates_count - len(order),
        "overlaps": [
            {"anchor": key, "refs": folded[key]} for key in order[:5] if key in folded
        ],
        "vector_used": bool(features),
        "top": order[:5],
        "aliases": extra,
        "approximate": near[:5],
        "count": len(order),
        "reranked": reranked,
        "semantic": len(vector_hits),
        "clarify": sorted(groups) if len(groups) > 1 else [],
        "conflict": any(rows[key]["negative"] for key in order[:5]),
    }


def query(cmd, state, snapshot, auth, now):
    latest = corpus(snapshot)
    ensure(not cmd.historical or cmd.historical <= now, "inspection_time", 422)
    rows = corpus(snapshot, cmd.historical) if cmd.historical else latest
    if cmd.volume:
        rows = {k: r for k, r in rows.items() if r["volume"] == str(cmd.volume)}
    zone = snapshot.get("timezone", "Asia/Shanghai")
    limits, text = conditions(cmd.query, now, zone) if cmd.filters else ({}, cmd.query)
    model = _model() if cmd.hybrid else None
    index = state.get("active")
    if cmd.historical or not compatible(index, model, latest):
        model = index = None
    approved = aliases(state, auth) if cmd.expand else []
    parts = [part.strip() for part in SPLIT.split(text) if part.strip()] or [text]
    ensure(len(parts) <= 6, "inspection_parts", 422)
    groups = [
        rank(rows, part, cmd.domain, approved, limits, index, model, cmd.rerank)
        for part in parts
    ]
    sources = [{rows[key]["volume"] for key in group["top"]} for group in groups]
    return {
        "groups": groups,
        "limits": limits,
        "zone": zone,
        "historical": bool(cmd.historical),
        "path": "hybrid"
        if all(g["vector_used"] for g in groups)
        else "partial"
        if any(g["vector_used"] for g in groups)
        else "fallback"
        if cmd.hybrid
        else "lexical",
        "status": "insufficient"
        if not set.intersection(*sources) or any(g["conflict"] for g in groups)
        else "review",
    }


def evaluate(state, snapshot, auth, oid):
    rows = corpus(snapshot)
    ensure(len(rows) <= MAX_INDEX, "volume_limit", 413)
    cases = _cases(state, auth, rows)
    dictionary = aliases(state, auth)
    result = {}
    index = state.get("active")
    model = _model() if index else None
    if not compatible(index, model, rows):
        model = index = None
    modes = [("lexical", [], False), ("expanded", dictionary, False)]
    if model:
        modes.append(("hybrid", dictionary, False))
    modes.append(("reranked", dictionary, True))
    for path, terms, rerank in modes:
        run = []
        start = perf_counter()
        for c in cases:
            top = rank(
                rows,
                c["query"],
                c["domain"],
                terms,
                {},
                index if path in {"hybrid", "reranked"} else None,
                model,
                rerank,
            )["top"]
            target = c["expected"]
            position = top.index(target) + 1 if target in top else None
            run.append(
                {
                    "id": c["id"],
                    "role": c["author"]["job"],
                    "first": position,
                    "refused": not top,
                    "correct": bool(position) if target else not top,
                    "top": top,
                }
            )
        elapsed = perf_counter() - start
        result[path] = {
            "n": len(run),
            "elapsed_ms": round(elapsed * 1000, 2),
            "correct": sum(c["correct"] for c in run),
            "positive": sum(bool(c["expected"]) for c in cases),
            "hits": sum(bool(c["first"]) for c in run),
            "refused": sum(c["refused"] for c in run),
            "wrong_first": sum(
                bool(item["top"]) and item["first"] != 1 for item in run
            ),
            "cases": run,
        }
    # Fail closed. This diagnostic never promotes a path to the workspace default.
    checks = {
        "holdout": _group(oid) == "holdout",
        "minimum_50": len(run) >= 50,
        "paired_hybrid": model is not None,
        "better_than_lexical": result.get("hybrid", {}).get("correct", 0)
        > result["lexical"]["correct"],
        "no_more_wrong_first": result.get("hybrid", {}).get("wrong_first", len(run) + 1)
        <= result["lexical"]["wrong_first"],
    }
    return {
        "partition": _group(oid),
        "checks": checks,
        "watermark": mark(rows),
        "runs": result,
        "default": "lexical",
    }
