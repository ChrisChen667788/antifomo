"""Read-only, single-lot evidence search over an authorized ledger export."""

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from forecast_io import Parser, ensure, load, run
from pydantic import Field, FiniteFloat
from references import Address, Hex, Legacy, Record, Scope, catalogue, propose

Role = Literal["sales", "presales", "delivery", "service"]
Term = Annotated[str, Field(min_length=1, max_length=96)]
Vector = Annotated[list[FiniteFloat], Field(min_length=2, max_length=4096)]
CHANNELS = ("keyword", "semantic", "experience")


def digest(value):
    return sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def term(value):
    ensure(
        isinstance(value, str)
        and 1 <= len(value) <= 96
        and value.isprintable()
        and value.strip() == value
    )
    return normalize(value)


class Snapshot(Scope):
    revision: Hex


class Lexicon(Record):
    role: Role
    version: int = Field(ge=1)
    aliases: dict[Term, list[Term]] = Field(max_length=300)


class Feature(Record):
    address: Address
    vector: Vector | None = None
    # The local reviewer exports approved lesson cues per role. Never infer a grant.
    cues: dict[Role, list[Term]] = Field(default_factory=dict)


class Corpus(Record):
    projects: list[dict] = Field(min_length=1, max_length=100)
    scope: Snapshot
    role: Role
    dictionary: Lexicon | None = None
    model: Term | None = None
    features: list[Feature] = Field(default_factory=list, max_length=5000)
    embeddings: dict[Term, Vector] = Field(default_factory=dict, max_length=128)
    threshold: FiniteFloat = Field(default=0.8, ge=0.5, le=1)


def lexicon(book):
    table = {}
    for name, synonyms in book.aliases.items():
        ensure(len(synonyms) <= 32)
        family = {term(t) for t in (name, *synonyms)}
        if any(t in table for t in family):
            return None
        for t in family:
            table[t] = family
    return table


def parse_tree(node, depth=0):
    ensure(depth <= 6)
    if isinstance(node, str):
        return [term(node)]
    ensure(isinstance(node, dict) and len(node) == 1)
    op, children = next(iter(node.items()))
    ensure(op in ("all", "any") and type(children) is list and 2 <= len(children) <= 16)
    leaves = [t for child in children for t in parse_tree(child, depth + 1)]
    ensure(len(leaves) <= 32)
    return leaves


def satisfies(node, found):
    if isinstance(node, str):
        return term(node) in found
    op, children = next(iter(node.items()))
    return (all if op == "all" else any)(satisfies(c, found) for c in children)


def unit(vector):
    ensure(all(abs(x) < 1e10 for x in vector))
    scale = math.hypot(*vector)
    ensure(scale > 1e-12)
    return [x / scale for x in vector]


def key(scope):
    return (scope.space_id, scope.project_id, scope.lot)


class Engine:
    def __init__(self, corpus):
        self.scope = corpus.scope
        self.book = corpus.dictionary or Lexicon(
            role=corpus.role, version=1, aliases={}
        )
        ensure(self.book.role == corpus.role)
        self.family = lexicon(self.book)
        ensure(self.family is not None)
        self.rows = {}
        self.state = None
        self.threshold = corpus.threshold
        self.vectors = {}
        index = catalogue(corpus.projects)
        project = index.get(key(self.scope)[:2])
        if not project:
            self.state = "unavailable"
            return
        ledger = project[0]
        if (
            ledger["snapshot"] != self.scope.revision
            or ledger.get("index_verified") is not True
            or ledger.get("can_rebuild") is not True
        ):
            self.state = "index_pending"
            return
        attrs = self.scope.model_dump(exclude={"revision"})
        refs = set()
        for row in ledger["entries"]:
            if row["lot"] != self.scope.lot:
                continue
            if row["ref"] in refs:
                self.rows.clear()
                self.state = "unavailable"
                return
            refs.add(row["ref"])
            item = Legacy(
                **attrs,
                document=row["document"],
                ref=row["ref"],
                expected_text=row["text_digest"],
            )
            state, address = propose(index, item)
            if state == "held":
                continue
            if not address:
                self.rows.clear()
                self.state = "unavailable"
                return
            self.rows[address.ref] = {
                "address": address.model_dump(),
                "text": row["text"],
                "folded": normalize(row["text"]),
                "cues": set(),
                "vector": None,
            }
        for word, v in corpus.embeddings.items():
            ensure(corpus.model and term(word) not in self.vectors)
            self.vectors[term(word)] = unit(v)
        seen = set()
        dims = {len(v) for v in self.vectors.values()}
        for f in corpus.features:
            row = self.rows.get(f.address.ref)
            ensure(
                row
                and f.address.model_dump() == row["address"]
                and f.address.ref not in seen
            )
            seen.add(f.address.ref)
            row["cues"] = {term(word) for word in f.cues.get(corpus.role, [])}
            if f.vector is not None:
                ensure(corpus.model)
                row["vector"] = unit(f.vector)
                dims.add(len(f.vector))
        ensure(len(dims) <= 1)

    def matches(self, row, terms, family):
        found = {ch: {} for ch in CHANNELS}
        for word in terms:
            options = family.get(word, {word})
            if word in row["folded"]:
                found["keyword"][word] = 1
            elif any(option in row["folded"] for option in options):
                found["keyword"][word] = 0.8
            if options & row["cues"]:
                found["experience"][word] = 1
            if word in self.vectors and row["vector"]:
                score = math.fsum(
                    a * b
                    for a, b in zip(self.vectors[word], row["vector"], strict=True)
                )
                if score >= self.threshold:
                    found["semantic"][word] = min(1, round(score, 6))
        return found

    def first_anchor(self, ref, evidence):
        row = self.rows[ref]
        spans = [
            word for word, score in evidence.get("keyword", {}).items() if score == 1
        ]
        if not spans:
            spans = [
                alias
                for word in evidence.get("keyword", {})
                for alias in self.family.get(word, ())
            ]
        if not spans:
            return None
        for paragraph in re.finditer(r"[^\r\n]+", row["text"]):
            folded = normalize(paragraph.group())
            if any(word in folded for word in spans):
                return {
                    "address": dict(row["address"]),
                    "start": paragraph.start(),
                    "end": paragraph.end(),
                    "paragraph_digest": sha256(paragraph.group().encode()).hexdigest(),
                }
        return None

    def search(self, tree, family=None, channel=None, *, anchors=False):
        terms = list(dict.fromkeys(parse_tree(tree)))
        if self.state:
            return {"status": self.state, "hits": []}
        hits = {}
        ranks = defaultdict(float)
        any_match = set()
        channels = (channel,) if channel else CHANNELS
        for ref, row in self.rows.items():
            evidence = self.matches(
                row, terms, self.family if family is None else family
            )
            matched = {word for c in channels for word in evidence[c]}
            any_match.update(matched)
            if satisfies(tree, matched):
                hits[ref] = {c: evidence[c] for c in channels if evidence[c]}
        # RRF across independently ranked lanes, equal scores share rank.
        for c in channels:
            ranked = sorted(
                (-sum(h[c].values()), ref) for ref, h in hits.items() if c in h
            )
            last = None
            for pos, (score, ref) in enumerate(ranked, 1):
                if score != last:
                    rank = pos
                last = score
                ranks[ref] += 1 / (60 + rank)
        ordered = sorted(hits, key=lambda ref: (-ranks[ref], ref))
        return {
            "status": "matched"
            if hits
            else "filter_conflict"
            if satisfies(tree, any_match)
            else "no_match",
            "hits": [
                {
                    "address": dict(self.rows[r]["address"]),
                    "reasons": hits[r],
                    **({"anchor": self.first_anchor(r, hits[r])} if anchors else {}),
                    "rrf": round(ranks[r], 8),
                }
                for r in ordered
            ],
        }


def compare(engine, tree, new):
    book = Lexicon.model_validate(new)
    family = lexicon(book)
    before = engine.book.model_dump()
    if (
        family is None
        or book.role != engine.book.role
        or book.version != engine.book.version + 1
    ):
        return {"status": "conflict", "retained": before}
    previous = engine.search(tree)
    updated = engine.search(tree, family)

    def refs(items):
        return {item["address"]["ref"] for item in items["hits"]}

    return {
        "status": "preview",
        "added": sorted(refs(updated) - refs(previous)),
        "removed": sorted(refs(previous) - refs(updated)),
        "rollback": before,
    }


def edit(scope, tree, change):
    ensure(set(change) == {"path", "expect", "replace", "base"})
    parse_tree(tree)
    ensure(change["base"] == digest([scope, tree]))
    path = change["path"]
    ensure(type(path) is list and len(path) <= 6)

    def swap(node, tail):
        if not tail:
            ensure(change["expect"] == node)
            return change["replace"]
        ensure(type(node) is dict)
        op, children = next(iter(node.items()))
        i = tail[0]
        ensure(type(i) is int and 0 <= i < len(children))
        return {
            op: [
                swap(child, tail[1:]) if j == i else child
                for j, child in enumerate(children)
            ]
        }

    result = swap(tree, path)
    parse_tree(result)
    return {
        "tree": result,
        "undo": {
            "path": path,
            "expect": change["replace"],
            "replace": change["expect"],
            "base": digest([scope, result]),
        },
    }


LABELS = {
    "预算金额": "budget",
    "预算": "budget",
    "最高限价": "ceiling",
    "限价": "ceiling",
    "合同签订金额": "signed",
    "已签金额": "signed",
    "签约金额": "signed",
}
MONEY = re.compile(
    r"(?<!\w)(?:项目|采购|招标|本次|已)?(?P<label>"
    + "|".join(LABELS)
    + r")[ \t：:为]*(?:人民币|CNY|[¥￥])?[ \t]*(?P<number>(?:[0-9]{1,3}(?:,[0-9]{3}){1,5}|[0-9]{1,16})(?:\.[0-9]{1,6})?)[ \t]*(?P<unit>亿元|万元|元)(?![ \t]*(?:[/／每至到~～—-]))"
)


def amounts(engine):
    entries = []
    totals = defaultdict(set)
    for row in engine.rows.values():
        for m in MONEY.finditer(row["text"]):
            kind = LABELS[m["label"]]
            value = (
                Decimal(m["number"].replace(",", ""))
                * {"元": 1, "万元": 10000, "亿元": 100000000}[m["unit"]]
            )
            ensure(value * 100 == int(value * 100))
            totals[kind].add(value)
            entries.append(
                {
                    "address": row["address"],
                    "start": m.start(),
                    "end": m.end(),
                    "kind": kind,
                    "cny": f"{value:.2f}",
                }
            )
    return {
        "values": entries,
        "conflicts": sorted(k for k, v in totals.items() if len(v) > 1),
        "requires_review": True,
    }


def locate(engine, anchor):
    ensure(set(anchor) == {"address", "start", "end", "paragraph_digest"})
    old = Address.model_validate(anchor["address"])
    start, end = anchor["start"], anchor["end"]
    ensure(
        key(old) == key(engine.scope)
        and type(start) is int
        and type(end) is int
        and 0 <= start < end
    )
    row = engine.rows.get(old.ref)
    if not row or row["address"]["document"] != old.document:
        return {"status": "unavailable"}
    current = row["address"]
    if current["revision"] == old.revision:
        ensure(current == old.model_dump())
    matches = [
        (p.start(), p.end())
        for p in re.finditer(r"[^\r\n]+", row["text"])
        if sha256(p.group().encode()).hexdigest() == anchor["paragraph_digest"]
    ]
    if current == old.model_dump() or current["expected_text"] == old.expected_text:
        matches = [p for p in matches if p == (start, end)]
    if len(matches) != 1:
        return {"status": "ambiguous" if matches else "missing_anchor"}
    a, b = matches[0]
    return {
        "status": "exact" if current == old.model_dump() else "review_rebase",
        "address": current,
        "start": a,
        "end": b,
    }


def score(engine, holdout):
    ensure(type(holdout) is list and 1 <= len(holdout) <= 100)
    seen = set()
    metrics = Counter()
    records = []
    for case in holdout:
        ensure(set(case) == {"tree", "relevant"})
        tree, refs = case["tree"], case["relevant"]
        ensure(type(refs) is list and refs and set(refs) <= engine.rows.keys())
        qid = digest(tree)
        ensure(qid not in seen)
        seen.add(qid)
        result = {}
        for lane in (*CHANNELS, "fusion"):
            found = engine.search(tree, channel=None if lane == "fusion" else lane)
            top = [hit["address"]["ref"] for hit in found["hits"][:5]]
            result[lane] = {"refs": top, "hit": bool(set(refs) & set(top))}
            metrics[lane] += int(result[lane]["hit"])
        records.append(result)
    return {
        "n": len(records),
        "hit_at_5": {k: v / len(records) for k, v in metrics.items()},
        "cases": records,
    }


def execute(mode, data):
    payload = dict(data)
    engine = Engine(Corpus.model_validate(payload.pop("corpus")))
    scope = engine.scope.model_dump()
    base = {"scope": scope, "access_granted": False}
    if engine.state:
        return {**base, "status": engine.state, "hits": []}
    if mode in ("query", "compare", "edit", "relax"):
        tree = payload.pop("tree")
        parse_tree(tree)
        base["base"] = digest([scope, tree])
    if mode == "query":
        result = engine.search(tree, anchors=True)
    elif mode == "compare":
        result = compare(engine, tree, payload.pop("candidate"))
    elif mode == "edit":
        result = edit(scope, tree, payload.pop("change"))
        base["base"] = result["undo"]["base"]
    elif mode == "amounts":
        result = amounts(engine)
    elif mode == "locate":
        result = locate(engine, payload.pop("anchor"))
    elif mode == "score":
        result = score(engine, payload.pop("holdout"))
    else:
        ensure(mode == "relax" and isinstance(tree, dict) and "all" in tree)
        ensure(len(engine.search(tree)["hits"]) < 5)
        proposed = {"any": tree["all"]}
        confirmation = digest([data["corpus"], tree, proposed])
        if "confirm" in payload:
            ensure(payload.pop("confirm") == confirmation)
            result = engine.search(proposed, anchors=True)
            result["applied_tree"] = proposed
            base["base"] = digest([scope, proposed])
        else:
            result = {
                "status": "confirm_required",
                "proposed": proposed,
                "confirmation": confirmation,
            }
    ensure(not payload)
    return {**base, **result}


def main():
    parser = Parser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=["query", "compare", "edit", "amounts", "locate", "score", "relax"],
    )
    parser.add_argument("input")
    args = parser.parse_args()
    return execute(args.mode, load(args.input))


if __name__ == "__main__":
    run(main)
