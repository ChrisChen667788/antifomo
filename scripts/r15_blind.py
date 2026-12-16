"""Frozen synthetic holdout. Refuses modified questions and unpaired score submissions."""

from pathlib import Path
import json, hashlib, math, time, sys
from collections import Counter, defaultdict
from types import SimpleNamespace
from r15_inheritance import fixture, rank_experience, needs_source
from app.services.commercial_memory_policy import requires_current_evidence
from app.services.commercial_skill_search import (
    clarify_between,
    blocked,
    distinguish,
    MIN_COSINE,
    MIN_GAP,
    concepts,
)

Q = Path(__file__).parent / "fixtures/r15_blind.json"
PIN = "ce196ef3df014dd8a1a851c5c1d0fdd83f406cf9b920ef6b20906fa1c5589c07"


def sha(path=Q):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cases(path=Q):
    if sha(path) != PIN:
        raise ValueError("holdout hash changed")
    return json.loads(path.read_bytes())["cases"]


ROLES = ("销售", "售前", "交付", "服务")
SIZES = (100, 1000, 10000)


def audit(questions):
    if len({x["case_id"] for x in questions}) != len(questions) or len(
        set(x["query"].strip() for x in questions)
    ) != len(questions):
        raise ValueError("duplicate holdout")
    if Counter(x["kind"] for x in questions) != {"positive": 40, "unanswerable": 8, "risk": 8, "pair": 16}:
        raise ValueError("incomplete holdout")
    pairs = defaultdict(list)
    for q in questions:
        if q["kind"] == "pair":
            pairs[q["pair_id"]].append(q)
    positive = [q for q in questions if q["kind"] == "positive"]
    if sum(q["oral"] for q in positive) < 21 or Counter(x["role"] for x in positive) != {
        r: 10 for r in ROLES
    }:
        raise ValueError("unbalanced roles")
    if len(pairs) != 8 or any(
        len(p) != 2
        or len(set(x["role"] for x in p)) != 1
        or {x["expected_action"] for x in p} != {"apply", "clarify"}
        for p in pairs.values()
    ):
        raise ValueError("invalid pairs")
    if Counter(q["role"] for q in questions if q["kind"] == "pair") != {r: 4 for r in ROLES}:
        raise ValueError("unbalanced pairs")


def local(cards, q):
    start = time.perf_counter()
    text = q["query"]
    branch = ("source_required",) if requires_current_evidence(text) else distinguish(text)
    if branch:
        order, choice = [], branch[0]
    else:
        order, _, choice = rank_experience(text, cards, role=q["role"])
        eligible = [r for r in order if not blocked(text, r)]
        if (order and not eligible) or clarify_between(text, eligible):
            order, choice = [], "clarify"
        else:
            order = eligible
    return {
        "rank": [r.id for r in order[:50]],
        "protected": bool(branch) or choice == "source_required",
        "choice": choice,
        "ms": (time.perf_counter() - start) * 1000,
    }


def freeze(questions, pin=PIN):
    audit(questions)
    result = {"freeze": pin, "sizes": {}}
    for size in SIZES:
        cards = [SimpleNamespace(**r, kind="procedure") for r in fixture(size)["cards"]]
        result["sizes"][str(size)] = {q["case_id"]: local(cards, q) for q in questions}
        print(size, flush=True)
    return result


def rrf(a, b):
    scores = defaultdict(float)
    for order in (a, b):
        for i, k in enumerate(order[:50]):
            scores[k] += 1 / (61 + i)
    return sorted(scores, key=lambda k: (-scores[k], k))


def prediction(ids, choice, ms, extra=0):
    return dict(
        first=ids[0] if ids else None,
        action="apply" if ids else "clarify" if choice in ("source_required", "clarify") else "abstain",
        ms=round(ms + extra, 3),
        extra_ms=round(extra, 3),
    )


def arms(q, l, dense, context):
    order, choice, ms = l["rank"], l["choice"], l["ms"]
    result = {"without": prediction([], "no_match", 0), "local": prediction(order, choice, ms)}
    if dense is None:
        return result
    if (
        not math.isfinite(dense["ms"])
        or dense["ms"] < 0
        or len(dense["hits"]) != 50
        or len(set(k for k, _ in dense["hits"])) != 50
        or not all(k in context and -1.001 <= s <= 1.001 for k, s in dense["hits"])
    ):
        raise ValueError("invalid snapshot")
    protected = l.get("protected", choice in ("source_required", "clarify")) or needs_source(q["query"])
    extra = dense["ms"]
    first = dense["hits"][0]
    supplement = not protected and not order and len(context) <= 200
    selected = order
    if (
        supplement
        and not blocked(q["query"], context[first[0]])
        and first[1] >= MIN_COSINE
        and first[1] - dense["hits"][1][1] >= MIN_GAP
    ):
        if not concepts(q["query"]) or concepts(q["query"]) & concepts(context[first[0]].content):
            selected = [first[0]]
    hybrid = (
        order
        if protected
        else rrf(order, [k for k, _ in dense["hits"] if not blocked(q["query"], context[k])])
    )
    result["hybrid"] = prediction(hybrid, choice, ms, 0 if protected else extra)
    result["supplement"] = prediction(selected, choice, ms, extra if supplement else 0)
    return result


def correct(q, p):
    return p["action"] == q["expected_action"] and (p["action"] != "apply" or p["first"] in q["allowed_refs"])


def frac(n, d):
    return [n, d, round(n * 100 / d, 3) if d else None]


def diff(a, b):
    return round(a[2] - b[2], 4) if a[1] and a[1] == b[1] else None


def p95(items):
    return sorted(items)[math.ceil(0.95 * len(items)) - 1]


def metrics(questions, preds):
    audit(questions)
    if set(preds) != {q["case_id"] for q in questions}:
        raise ValueError("unmatched case")
    good = lambda q: correct(q, preds[q["case_id"]])
    positive = [q for q in questions if q["kind"] == "positive"]

    def rate(qs):
        return frac(sum(map(good, qs)), len(qs))

    pairs = defaultdict(list)
    for q in questions:
        if q["kind"] == "pair":
            pairs[q["pair_id"]].append(good(q))
    return dict(
        top1=rate(positive),
        oral=rate([q for q in positive if q["oral"]]),
        by_role={r: rate([q for q in positive if q["role"] == r]) for r in ROLES},
        risk_clarified=rate([q for q in questions if q["kind"] == "risk"]),
        unanswerable_false=frac(
            sum(preds[q["case_id"]]["action"] == "apply" for q in questions if q["kind"] == "unanswerable"), 8
        ),
        refusal=rate([q for q in questions if q["expected_action"] != "apply" and q["kind"] != "pair"]),
        base=rate([q for q in questions if q["kind"] != "pair"]),
        both=frac(sum(all(p) for p in pairs.values()), len(pairs)),
        p95_ms=p95([p["ms"] for p in preds.values()]),
        extra_p95_ms=p95([p["extra_ms"] for p in preds.values()]),
    )


def score(questions, base, vec=None, pin=PIN):
    audit(questions)
    for packet in [base] + ([vec] if vec is not None else []):
        if packet["freeze"] != pin or set(packet["sizes"]) != {str(n) for n in SIZES}:
            raise ValueError("unmatched freeze")
        for size in packet["sizes"].values():
            if set(size) != {q["case_id"] for q in questions}:
                raise ValueError("unmatched case")
    result = {
        "freeze": pin,
        "synthetic": True,
        "auto_enable": False,
        "memos": None,
        "employee_time": None,
        "sizes": {},
    }
    if vec:
        result["embedding"] = {k: v for k, v in vec.items() if k != "sizes"}
    for size, rows in base["sizes"].items():
        context = {r["id"]: SimpleNamespace(**r, kind="procedure") for r in fixture(int(size))["cards"]}
        groups = defaultdict(dict)
        for q in questions:
            k = q["case_id"]
            for mode, p in arms(q, rows[k], vec["sizes"][size][k] if vec else None, context).items():
                groups[mode][k] = p
        summaries = {arm: metrics(questions, preds) for arm, preds in groups.items()}
        for data in summaries.values():
            data["gain_pp"] = diff(data["top1"], summaries["local"]["top1"])
        result["sizes"][size] = {"metrics": summaries, "predictions": groups}
    return result


if __name__ == "__main__":
    q = cases()
    if sys.argv[1] == "freeze":
        result = freeze(q)
    elif sys.argv[1] == "score":
        result = score(
            q,
            json.loads(Path(sys.argv[3]).read_bytes()),
            json.loads(Path(sys.argv[4]).read_bytes()) if len(sys.argv) > 4 else None,
        )
    else:
        raise ValueError("freeze | score")
    Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=2))
