"""Restricted offline adapters. No URL, credential or outbound transport is accepted."""

import re
from collections import defaultdict
from datetime import UTC, date, datetime
from hashlib import sha256
from json import dumps
from typing import Literal
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as SafeXML
from defusedxml.common import DefusedXmlException
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

LIMIT = 20


class TED(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["ted"]
    cpv: str = Field(pattern=r"^\d{8}$")
    country: str = Field(pattern=r"^[A-Z]{2,3}$")
    since: date
    until: date
    xml: str = Field(min_length=1, max_length=180000)
    confirmed: Literal[True]
    retain: bool = Field(default=False, strict=True)

    @model_validator(mode="wrap")
    @classmethod
    def protect_document(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            if isinstance(value, dict) and value.get("action") == "ted":
                # The route has a union body. Do not echo the complete XML
                # in validation errors from unrelated command branches.
                raise HTTPException(
                    422, "请核对 TED 分类、日期、文件与留存选择"
                ) from None
            raise


class Archive(BaseModel):
    idempotency_key: str


class SAM(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["sam"]
    noticeId: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,100}$")
    title: str = Field(min_length=1, max_length=300)
    postedDate: date
    responseDeadLine: str | None = Field(default=None, max_length=80)
    solicitationNumber: str | None = Field(default=None, max_length=100)
    idempotency_key: str = Field(min_length=1, max_length=120)
    confirmed: Literal[True]


def _name(elem):
    return elem.tag.rsplit("}", 1)[-1]


def _children(elem, name):
    return [e for e in elem if _name(e) == name]


def _text(elem, name, default=""):
    values = {(el.text or "").strip() for el in _children(elem, name)} - {""}
    if len(values) > 1:
        raise HTTPException(422, "同一层字段冲突，需核对原件")
    return next(iter(values), default)


def _lot(elem):
    label = _text(elem, "ID") or elem.get("id") or None
    cpvs = set()
    amounts = set()
    dates = set()
    docs = set()
    for item in elem.iter():
        name = _name(item)
        value = (item.text or "").strip()
        if (
            name == "ItemClassificationCode"
            and item.get("listName", "cpv").lower() == "cpv"
            and re.fullmatch(r"[0-9]{8}", value)
        ):
            cpvs.add(value)
        if name == "EstimatedOverallContractAmount":
            amounts.add(f"{value} {item.get('currencyID', '')}".strip())
        if name in {"TenderSubmissionDeadlinePeriod", "TenderSubmissionDeadline"}:
            dates.add(
                " ".join([_text(item, "EndDate"), _text(item, "EndTime")]).strip()
            )
        if name == "CallForTendersDocumentReference" and _text(item, "ID"):
            docs.add(_text(item, "ID"))
    return {
        "lot": label,
        "cpv": sorted(cpvs),
        "amount": sorted(amounts),
        "deadline": sorted(dates - {""}),
        "document": sorted(docs),
    }


def _conflicts(translations):
    conflicts = set()
    for field in ("amount", "deadline", "document", "cpv"):
        by_lot = {
            digest(sorted((lot["lot"] or "", lot[field]) for lot in t["lots"]))
            for t in translations
        }
        if len(by_lot) > 1:
            conflicts.add(field)
    if len({t["issued"] for t in translations}) > 1:
        conflicts.add("issued")
    if len(translations) > 1 and any(
        not all(ids) or len(set(ids)) != len(ids)
        for ids in ([lot["lot"] for lot in t["lots"]] for t in translations)
    ):
        conflicts.add("lot")
    return sorted(conflicts)


def _archive(db, actor, sid, country, item):
    """A per-actor edition, storing extracted terms and source references, never raw files."""
    kind = "v3_ted_edition"
    key = digest([str(actor.user_id), country, item["id"], item["version"]])
    documents = records.documents(db, actor, sid, kind, object_key=key)
    existing = documents[0]["data"]["variants"] if documents else {}
    incoming = {
        digest({k: v for k, v in variant.items() if k != "source"}): variant
        for variant in reversed(item["variants"])
    }
    if not incoming.keys() <= existing.keys():

        def build(_id, old):
            # Preserve first observation even if the XML wrapper changes later.
            variants = dict(old.get("variants", {}))
            for k, value in incoming.items():
                variants.setdefault(k, value)
            if len(variants) > LIMIT or len(dumps(variants).encode()) > 750000:
                raise HTTPException(
                    413, "此公告版本已达比对上限，本次未写入，请改用离线检索"
                )
            return {"variants": variants}

        record = records.write(
            db,
            actor,
            space_id=sid,
            opportunity_id=None,
            kind=kind,
            object_key=key,
            command=Archive(idempotency_key=digest(incoming)),
            expected=documents[0]["revision"] if documents else 0,
            create_data=build,
        )
        existing = record["data"]["variants"]
    item["variants"] = [{**v, "in_batch": k in incoming} for k, v in existing.items()]
    item["conflicts"] = _conflicts(item["variants"])


def ted(cmd):
    if not 0 <= (cmd.until - cmd.since).days <= 31:
        raise HTTPException(422, "回放范围不能超过 32 个自然日")
    try:
        root = SafeXML.fromstring(
            cmd.xml, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except (DefusedXmlException, ParseError, ValueError):
        raise HTTPException(422, "XML 不可读或含外部实体") from None
    if len(list(root.iter())) > 4500:
        raise HTTPException(413, "XML 节点数量超限")
    notices = (
        [root] if _name(root) == "ContractNotice" else _children(root, "ContractNotice")
    )
    if not notices:
        raise HTTPException(422, "只接受 ContractNotice 或包含该节点的离线样本")
    groups = defaultdict(list)
    clipped = len(notices) > LIMIT
    source = sha256(cmd.xml.encode()).hexdigest()
    for index, node in enumerate(notices[:LIMIT], 1):
        identifier = _text(node, "ID")
        version = _text(node, "VersionID")
        lang = _text(node, "NoticeLanguageCode")
        country = _text(node, "CountryCode")
        try:
            issued = date.fromisoformat(_text(node, "IssueDate"))
        except ValueError:
            raise HTTPException(422, "缺少有效发布日期") from None
        if not identifier or not version or not lang or not country:
            raise HTTPException(422, "请保留公告号、版次、语言与国家代码")
        if country != cmd.country or not cmd.since <= issued <= cmd.until:
            continue
        children = _children(node, "ProcurementProjectLot")
        clipped |= len(children) > 20
        lots = [_lot(el) for el in children[:20]]
        groups[(identifier, version)].append(
            {
                "language": lang,
                "issued": issued.isoformat(),
                "lots": lots,
                "source": {"xml_sha256": source, "position": index},
            }
        )
    items = []
    for (identifier, version), translations in groups.items():
        if not any(
            cmd.cpv in lot["cpv"]
            for translation in translations
            for lot in translation["lots"]
        ):
            continue
        items.append(
            {
                "id": identifier,
                "version": version,
                "variants": translations,
                "conflicts": _conflicts(translations),
            }
        )
    return {
        "mode": "offline",
        "count": len(items),
        "items": items,
        "truncated": clipped,
        "limit": LIMIT,
    }


def imports(db, actor, sid, cmd):
    require_role(db, sid, actor, "reviewer")
    if isinstance(cmd, TED):
        result = ted(cmd)
        if cmd.retain:
            if result["truncated"] or result["count"] != 1:
                raise HTTPException(
                    422, "跨批核对要求恰好命中一份公告版次，且回放未截断"
                )
            _archive(db, actor, sid, cmd.country, result["items"][0])
            result["retained"] = True
        return result
    kind = "v3_sam_observation"
    key = digest([str(actor.user_id), cmd.noticeId])
    body = cmd.model_dump(
        mode="json", exclude={"action", "idempotency_key", "confirmed"}
    )
    fingerprint = digest(body)
    rows = records.documents(db, actor, sid, kind, object_key=key)

    def result(item):
        return {
            "mode": "offline",
            "observation": item["data"]["body"],
            "first": item["data"]["first"],
            "observations": item["revision"],
            "history": "仅代表本账号已导入的公开版本，早期更正可能缺失。失联不代表撤回。",
        }

    if rows and rows[0]["data"]["digest"] == fingerprint:
        return result(rows[0])

    def build(_id, old):
        return {
            "first": old.get("first") or datetime.now(UTC).isoformat(),
            "digest": fingerprint,
            "body": body,
        }

    record = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=kind,
        object_key=key,
        command=cmd,
        expected=rows[0]["revision"] if rows else 0,
        create_data=build,
    )
    return result(record)
