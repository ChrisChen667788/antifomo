"""Inspect bilingual handover data and optionally write a scoped DOCX proof."""

import json
import re
import unicodedata
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from forecast_io import Parser, load, run
from lingua_days import amount, catalog, resolve, validate_pack, visible_text, windows
from lingua_doc import make_doc
from pydantic import BaseModel, ConfigDict, Field

Code = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,63}$")]
Text = Annotated[str, Field(min_length=1, max_length=1000)]
Region = Literal["CN", "GB", "SG", "US"]
Lang = Literal["zh", "en", "de"]


class Row(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Calendar(Row):
    region: Region
    week: list[Annotated[int, Field(ge=1, le=7)]] = Field(min_length=1, max_length=7)
    holidays: list[str] = Field(max_length=366)
    extra: list[str] = Field(max_length=366)


class Approved(Row):
    approved_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    def digest(self):
        obj = self.model_dump(exclude={"approved_digest"})
        return sha256(
            json.dumps(
                obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()

    def current(self):
        return self.digest() == self.approved_digest


class Term(Approved):
    id: Code
    original: Text
    translation: Text
    language: Lang
    aliases: list[Text] = Field(max_length=25)
    source_class: Code
    scope: Code
    region: Region


class PartnerLine(Approved):
    id: Code
    project: Code
    region: Region
    recipient: Code
    language: Lang
    audience: Literal["internal", "partner"]
    content: Text


class Query(Row):
    id: Code
    expected: Code | None
    versions: dict[Lang, Text]


class Packet(Row):
    schema_version: Literal["lingua/1"]
    project: Code
    recipient: Code
    language: Lang
    source: dict[str, Text] = Field(min_length=1, max_length=2000)
    translations: dict[str, Text] = Field(max_length=2000)
    terms: list[Term] = Field(min_length=1, max_length=200)
    proposed_terms: dict[Code, Text] = Field(default_factory=dict, max_length=200)
    questions: list[Query] = Field(min_length=1, max_length=100)
    customer: Calendar
    delivery: Calendar
    deadline: Text
    lead_days: int = Field(ge=1, le=90)
    money: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    date_text: Text
    confirmed_region: Region | None = None
    lines: list[PartnerLine] = Field(min_length=1, max_length=100)


def normalized(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value).strip().casefold())


def benchmark(terms, questions):
    labels = set(questions[0].versions)
    if len(labels) < 2 or any(
        set(q.versions) != labels or q.expected is not None and q.expected not in terms
        for q in questions
    ):
        raise ValueError("invalid_benchmark")
    index = {}
    for key, t in terms.items():
        for raw in (t.original, t.translation, *t.aliases):
            word = normalized(raw)
            if not visible_text(word):
                raise ValueError("empty_alias")
            index.setdefault(word, set()).add(key)
    results = {}
    for lang in sorted(labels):
        runs = []
        for q in questions:
            query = normalized(q.versions[lang])
            if not visible_text(query):
                raise ValueError("empty_query")
            keys = set()
            for word, ids in index.items():
                if word not in query:
                    continue
                if word.isascii() and word[0].isalnum() and word[-1].isalnum():
                    hit = re.search(
                        r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", query
                    )
                else:
                    hit = word in query
                if hit:
                    keys.update(ids)
            top = next(iter(keys)) if len(keys) == 1 else None
            runs.append(
                {
                    "question": q.id,
                    "expected": q.expected,
                    "result": top,
                    "ambiguous": len(keys) > 1,
                    "wrong": top != q.expected,
                }
            )
        targets = [r for r in runs if r["expected"] is not None]
        results[lang] = {
            "runs": runs,
            "targets": len(targets),
            "recall_at_1": sum(not r["wrong"] for r in targets) / len(targets)
            if targets
            else None,
            "error_rate": sum(r["wrong"] for r in runs) / len(runs),
        }
    return results


def review(data, out=None):
    language = data.language
    region = data.customer.region
    pack = validate_pack(data.source, data.translations)
    date_info = resolve(data.date_text, data.confirmed_region)
    for group in (data.lines, data.questions, data.terms):
        if len(group) != len({r.id for r in group}):
            raise ValueError("duplicate")
    terms = [t for t in data.terms if t.language == language and t.region == region]
    if set(data.proposed_terms) - {t.id for t in terms}:
        raise ValueError("unknown_proposal")
    valid = {t.id: t for t in terms if t.current() and t.id not in data.proposed_terms}
    glossary = [
        {
            **t.model_dump(),
            "digest": t.digest(),
            "proposed": data.proposed_terms.get(t.id),
            "review_needed": t.id not in valid,
        }
        for t in terms
    ]
    selected = [
        row
        for row in data.lines
        if row.project == data.project
        and row.recipient == data.recipient
        and row.language == language
        and row.region == region
        and row.audience == "partner"
    ]
    blockers = []
    if not pack["ready"]:
        blockers.append("language_pack")
    if not terms or len(terms) != len(valid):
        blockers.append("terminology")
    if date_info["confirmation_needed"]:
        blockers.append("date")
    if any(re.search(r"[{}]|%[sd]", line.content) for line in selected):
        blockers.append("unresolved_placeholder")
    if not selected or not all(
        r.current() and visible_text(r.content) for r in selected
    ):
        blockers.append("recipient_review")
    report = {
        "pack": pack,
        "date": date_info,
        "amount": amount(data.money, data.currency, data.language),
        "schedule": windows(data),
        "terms": glossary,
        "term_test": benchmark(valid, data.questions)
        if "terminology" not in blockers
        else None,
        "scope": {
            "project": data.project,
            "region": region,
            "recipient": data.recipient,
            "language": language,
        },
        "line_checks": [
            {"id": r.id, "digest": r.digest(), "review_needed": not r.current()}
            for r in selected
        ],
        "blocked": blockers,
        "sent": False,
        "written": False,
    }
    if not blockers:
        if any(
            any(
                unicodedata.category(c) in {"Cc", "Cs", "Cf", "Cn"} for c in row.content
            )
            for row in selected
        ):
            raise ValueError("unsafe_document_text")
        blob, proof = make_doc(region, language, [r.content for r in selected])
        report["proof"] = proof
        if out is not None:
            out.mkdir(mode=0o700)
            with (out / "partner-proof.docx").open("xb") as stream:
                stream.write(blob)
            report["written"] = True
    return report


def sample():
    def approve(row):
        return {**row.model_dump(), "approved_digest": row.digest()}

    def term(key, original, translation, aliases):
        return approve(
            Term(
                id=key,
                original=original,
                translation=translation,
                aliases=aliases,
                language="en",
                source_class="demo-notice",
                region="SG",
                scope="procurement",
            )
        )

    def line(key, partner, text):
        return approve(
            PartnerLine(
                id=key,
                project="p1",
                recipient=partner,
                region="SG",
                language="en",
                audience="partner",
                content=text,
            )
        )

    return {
        "schema_version": "lingua/1",
        "project": "p1",
        "recipient": "partner-a",
        "language": "en",
        "source": {"due": "请于 {due} 前提交。"},
        "translations": {"due": "Submit by {due}."},
        "terms": [
            term("t1", "投标邀请", "Invitation to Tender", ["ITT", "招标邀请"]),
            term("t2", "报价请求", "Request for Quotation", ["RFQ", "询价"]),
        ],
        "questions": [
            {
                "id": "a",
                "expected": "t1",
                "versions": {"zh": "招标邀请", "en": "See the ITT."},
            },
            {
                "id": "b",
                "expected": "t2",
                "versions": {"zh": "询价", "en": "Price request"},
            },
            {
                "id": "c",
                "expected": None,
                "versions": {"zh": "等待核实", "en": "sitting"},
            },
        ],
        "customer": {
            "region": "SG",
            "week": [1, 2, 3, 4, 5],
            "holidays": ["2030-05-09"],
            "extra": [],
        },
        "delivery": {
            "region": "CN",
            "week": [1, 2, 3, 4, 5],
            "holidays": ["2030-05-08"],
            "extra": ["2030-05-11"],
        },
        "deadline": "2030-05-10T08:00:00Z",
        "lead_days": 2,
        "money": "1050.0300",
        "currency": "SGD",
        "date_text": "05/06/2030",
        "confirmed_region": "SG",
        "lines": [
            line("1", "partner-a", "Review the delivery scope & evidence."),
            line("2", "partner-b", "Excluded recipient"),
            line("3", "partner-a", "Please confirm the assigned lot."),
        ],
    }


def main():
    parser = Parser(description=__doc__)
    actions = parser.add_subparsers(dest="cmd", required=True)
    actions.add_parser("catalog")
    actions.add_parser("example")
    check = actions.add_parser("review")
    check.add_argument("snapshot")
    check.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.cmd == "example":
        return sample()
    if args.cmd == "catalog":
        return catalog()
    report = review(Packet.model_validate(load(args.snapshot)), args.out)
    if report["blocked"]:
        print(json.dumps(report, indent=2))
        raise SystemExit(3)
    return report


if __name__ == "__main__":
    run(main)
