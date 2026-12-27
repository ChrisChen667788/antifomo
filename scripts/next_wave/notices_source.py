"""Bounded reader for the offline ContractNotice subset, without external fetches."""

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from defusedxml import ElementTree as xml
from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Invalid(ValueError):
    """Use constant codes only, never echo the document or private paths."""


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Code = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,79}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Number = Annotated[str, Field(pattern=r"^[0-9]{1,9}-[0-9]{4}$")]
Language = Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]


class Source(Record):
    xml_sha256: Digest
    position: int = Field(strict=True, ge=1, le=20)


class Publication(Record):
    number: Number
    published: date
    language: Language
    original: str = Field(max_length=120)
    source: Source
    primary: StrictBool
    stage: Literal["invitation", "correction", "withdrawn", "closed"]


def clock(value):
    # An offset is compulsory. Never assume UTC for a date or an unzoned time.
    if (
        not isinstance(value, str)
        or value.endswith("-00:00")
        or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)",
            value,
        )
    ):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@dataclass(frozen=True)
class Lot:
    deadlines: tuple
    criteria: tuple
    cpv: tuple
    amounts: tuple
    documents: tuple

    def due(self):
        return clock(self.deadlines[0]) if len(self.deadlines) == 1 else None


@dataclass
class Edition:
    source: Publication
    id: str
    version: str
    issued: date
    buyer: str
    procedure: str
    title: str
    lots: dict
    changed: str | None
    section_ids: set
    reason: str | None
    document_change: bool

    @property
    def key(self):
        return self.id + "-" + self.version


def name(node):
    return node.tag.rsplit("}", 1)[-1]


def children(node, key):
    return [x for x in node if name(x) == key]


def value(node, key, required=False):
    matches = children(node, key)
    if len(matches) > 1:
        raise Invalid("duplicate_field")
    result = (matches[0].text or "").strip() if matches else ""
    if required and not result:
        raise Invalid("missing_field")
    return result


def code(raw):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}", raw):
        raise Invalid("ambiguous_identifier")
    return raw


def lot_row(node):
    dates, criteria, cpv, amounts, documents = set(), [], set(), set(), set()
    for item in node.iter():
        tag = name(item)
        text = (item.text or "").strip()
        if tag in {"TenderSubmissionDeadlinePeriod", "TenderSubmissionDeadline"}:
            d = value(item, "EndDate")
            t = value(item, "EndTime")
            dates.add(f"{d}T{t}")
        if tag == "TenderingCriterion":
            criteria.append(code(value(item, "ID", True)))
        if (
            tag == "ItemClassificationCode"
            and item.get("listName", "cpv").lower() == "cpv"
        ):
            cpv.add(text)
        if tag == "EstimatedOverallContractAmount":
            amounts.add((text, item.get("currencyID")))
        if tag == "CallForTendersDocumentReference":
            documents.add(value(item, "ID", True))
    if len(set(criteria)) != len(criteria) or len(criteria) > 100:
        raise Invalid("ambiguous_criterion")
    return Lot(
        tuple(sorted(dates)),
        tuple(sorted(criteria)),
        tuple(sorted(cpv)),
        tuple(sorted(amounts, key=repr)),
        tuple(sorted(documents)),
    )


def buyer_id(node):
    # ORG-xxxx is a local reference, never a cross-document buyer identifier.
    buyers = [
        code(value(p, "ID", True))
        for party in children(node, "ContractingParty")
        for detail in children(party, "Party")
        for p in children(detail, "PartyIdentification")
    ]
    if len(buyers) != 1 or buyers[0].upper().startswith("ORG-"):
        raise Invalid("stable_buyer_required")
    return buyers[0]


def edition(ref, node):
    if ref.original != "https://ted.europa.eu/en/notice/-/detail/" + ref.number:
        raise Invalid("official_reference")
    issued = date.fromisoformat(value(node, "IssueDate", True))
    if (
        issued > ref.published
        or ref.language != value(node, "NoticeLanguageCode", True).lower()
    ):
        raise Invalid("edition_mismatch")
    number = value(node, "PublicationNumber")
    if number and number != ref.number:
        raise Invalid("publication_mismatch")
    changes = [part for part in node.iter() if name(part) == "Changes"]
    if len(changes) > 1:
        raise Invalid("ambiguous_amendment")
    changed = None
    sections = set()
    reason = None
    doc_change = False
    if changes:
        change = changes[0]
        changed = value(change, "ChangedNoticeIdentifier")
        reasons = children(change, "ChangeReason")
        if len(reasons) == 1:
            reason = code(value(reasons[0], "ReasonCode", True))
        for part in children(change, "Change"):
            for entry in children(part, "ChangedSection"):
                sections.add(code(value(entry, "ChangedSectionIdentifier", True)))
            doc_change |= value(
                part, "ProcurementDocumentsChangeIndicator"
            ).lower() not in ("false", "0")
    lots = {}
    for item in children(node, "ProcurementProjectLot"):
        key = code(value(item, "ID", True))
        if key in lots:
            raise Invalid("duplicate_lot")
        lots[key] = lot_row(item)
    if not 1 <= len(lots) <= 20:
        raise Invalid("lot_limit")
    titles = [
        (x.text or "").strip()
        for project in children(node, "ProcurementProject")
        for x in children(project, "Name")
        if x.get("languageID", ref.language).lower() == ref.language
    ]
    if len(set(titles)) > 1:
        raise Invalid("title_conflict")
    title = " ".join((titles[0] if titles else "").split())[:420]
    if re.search(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", title):
        raise Invalid("unsafe_title")
    return Edition(
        ref,
        code(value(node, "ID", True)),
        code(value(node, "VersionID", True)),
        issued,
        buyer_id(node),
        code(value(node, "ContractFolderID", True)),
        title,
        lots,
        changed,
        sections,
        reason,
        doc_change,
    )


def load(editions, files):
    documents = {}
    for raw in files:
        digest = hashlib.sha256(raw).hexdigest()
        if len(raw) > 180000 or digest in documents:
            raise Invalid("xml_limit_or_duplicate")
        root = xml.fromstring(
            raw, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
        if len(list(root.iter())) > 4500:
            raise Invalid("node_limit")
        nodes = (
            [root]
            if name(root) == "ContractNotice"
            else children(root, "ContractNotice")
        )
        if not 1 <= len(nodes) <= 20:
            raise Invalid("notice_limit")
        documents[digest] = nodes
    seen = set()
    groups = defaultdict(list)
    for pub in editions:
        pointer = pub.source.xml_sha256, pub.source.position
        nodes = documents.get(pointer[0], [])
        if pointer in seen or pointer[1] > len(nodes):
            raise Invalid("source_pointer")
        seen.add(pointer)
        groups[pub.number].append(edition(pub, nodes[pointer[1] - 1]))
    if len(seen) != sum(map(len, documents.values())):
        raise Invalid("unindexed_source")
    primaries = {}
    translations = []
    for number, variants in groups.items():
        originals = [x for x in variants if x.source.primary]
        if len(originals) != 1 or len({x.source.language for x in variants}) != len(
            variants
        ):
            raise Invalid("ambiguous_language")
        original = originals[0]
        primaries[number] = original
        for variant in variants:
            if variant is original:
                continue
            mismatch = [
                k
                for k in (
                    "id",
                    "version",
                    "issued",
                    "buyer",
                    "procedure",
                    "changed",
                    "section_ids",
                    "reason",
                    "document_change",
                )
                if getattr(variant, k) != getattr(original, k)
            ]
            for k in ("stage", "published"):
                if getattr(variant.source, k) != getattr(original.source, k):
                    mismatch.append(k)
            if variant.lots.keys() != original.lots.keys():
                mismatch.append("lots")
            elif variant.lots != original.lots:
                mismatch.append("lot_fields")
            translations.append(
                {
                    **citation(variant),
                    "fields": mismatch,
                    "alignment": "conflict" if mismatch else "candidate",
                }
            )
    return primaries, translations


def citation(item):
    return {
        "number": item.source.number,
        "version": item.version,
        "language": item.source.language,
        "published": item.source.published.isoformat(),
        "title": item.title,
        "original": item.source.original,
        "source": item.source.source.model_dump(),
    }


def corrections(notices, base_number):
    if base_number not in notices:
        raise Invalid("original_missing")
    root = notices[base_number]
    if root.source.stage != "invitation" or root.changed is not None:
        raise Invalid("original_not_invitation")
    aliases = defaultdict(list)
    for number, n in notices.items():
        aliases[number].append(n)
        aliases[n.key].append(n)
    previous = root
    timeline = []
    for n in sorted(
        (n for n in notices.values() if n is not root),
        key=lambda x: (x.source.published, x.source.number),
    ):
        issues = []
        parents = aliases.get(n.changed, [])
        if n.source.stage != "correction" or n.reason in ("cancel", "cancel-intent"):
            issues.append("not_active_correction")
        if not n.reason:
            issues.append("change_reason")
        if not n.changed or len(parents) != 1:
            issues.append("unresolved_reference")
        elif parents[0] is not previous:
            issues.append("branched_or_stale_reference")
        if (
            n.source.published <= previous.source.published
            or n.issued < previous.issued
        ):
            issues.append("publication_order")
        if len(aliases[n.key]) != 1:
            issues.append("ambiguous_edition")
        if n.buyer != root.buyer:
            issues.append("buyer")
        if n.procedure != root.procedure:
            issues.append("procedure")
        if (
            not n.section_ids
            or not n.section_ids <= n.lots.keys() & previous.lots.keys()
        ):
            issues.append("lot_scope")
        if any(
            n.lots[lot] != previous.lots[lot]
            for lot in n.lots.keys() & previous.lots.keys()
            if lot not in n.section_ids
        ):
            issues.append("unlisted_change")
        if n.lots.keys() != previous.lots.keys():
            issues.append("lot_set_changed")
        timeline.append(
            {
                "notice": n.source.number,
                "parent": previous.source.number if not issues else None,
                "sections": sorted(n.section_ids),
                "issues": issues,
                "documents_need_review": n.document_change,
            }
        )
        if not issues:
            previous = n
    return timeline
