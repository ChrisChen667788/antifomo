"""Meeting questions derived only from source spans visible to the current participant."""

import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException

from app.models.commercial_business import CommercialOpportunity
from app.services import commercial_bid as bids
from app.services import commercial_clause_coaching as clause_coaching
from app.services import commercial_business as business
from app.services import commercial_work_record as records

GENERIC = {
    "sales": {
        "people": ["业务发起人", "预算负责人", "采购经办人"],
        "questions": [
            "目前最想改善哪一步业务流程？",
            "谁发起这项需求，预算和立项由谁确认？",
            "下一次会面要请谁参加，会前先核实哪一项？",
        ],
        "materials": ["客户同意讨论的需求记录", "可公开介绍的相似案例"],
        "completion": ["记录已确认角色及信息来源", "约定下一位联系人与跟进时间"],
    },
    "sa": {
        "people": ["业务流程负责人", "数据与接口负责人", "验收人"],
        "questions": [
            "哪些样本已获准用于验证？",
            "哪些接口、网络和部署条件尚待确认？",
            "用什么基线判断有效，由谁确认结果？",
        ],
        "materials": ["空白数据与接口清单", "验证与验收记录模板"],
        "completion": ["列清已授权和待授权的输入", "约定一项可复测指标及确认人"],
    },
}


def short(text, length=72):
    clean = " ".join(str(text or "").split())
    return clean if len(clean) <= length else clean[: length - 1] + "…"


def visible_fact(signal, key, refs):
    fact = signal.get("facts", {}).get(key) or {}
    if fact.get("status") != "supported" or not fact.get("value"):
        return ""
    ids = set(fact.get("span_ids", []))
    values = fact["value"].splitlines()
    for span in signal.get("spans", []):
        if span["id"] not in ids:
            continue
        value = next((v for v in values if v and v in span["text"]), "")
        if value:
            quote = value[:120]
            refs[key] = {
                "signal_id": signal["id"],
                "revision_id": signal["revision_id"],
                "span_id": span["id"],
                "quote": quote,
            }
            return short(quote)
    return ""


def relevant_excerpt(signal, refs, *, labels=(), key="source_excerpt"):
    lookup = {
        "procurement": ("采购需求", "技术要求", "服务内容", "建设内容", "交付内容"),
        "policy": ("适用范围", "支持对象", "申报条件", "申报材料", "申报期限", "申报时间", "通知事项"),
    }
    phrases = labels or lookup.get(signal["kind"], ("需求", "现状", "问题", "拟", "建设", "计划", "希望"))
    for term in phrases:
        for span in signal.get("spans", []):
            if term in span["text"]:
                quote = span["text"][:140]
                refs[key] = {
                    "signal_id": signal["id"],
                    "revision_id": signal["revision_id"],
                    "span_id": span["id"],
                    "quote": quote,
                }
                return short(quote)
    return ""


def package_key(value):
    key = value.strip().casefold()
    simple = re.fullmatch(r"(?:第\s*)?([a-z0-9_-]+)\s*(?:包|标包|标段)", key)
    return simple.group(1) if simple else key


def match_package(db, actor, opp, lot, *, require_readable=False):
    packages = records.documents(db, actor, opp.space_id, bids.KIND, opp.id)
    if lot:
        packages = [item for item in packages if package_key(lot) == package_key(item["data"]["package_key"])]
    if len(packages) != 1:
        return None
    try:
        return bids.safe(db, actor, opp, packages[0])
    except HTTPException as exc:
        if require_readable or exc.status_code not in (403, 404, 409):
            raise
        return None


def authorize_package_pin(db, actor, opp, pin):
    for revision in (None, pin["revision"]):
        record, version = bids.record(db, actor, opp, UUID(pin["id"]), version=revision)
        item = bids.safe(db, actor, opp, records.output(record, version))
        if pin.get("row_id") and not any(
            row["id"] == pin["row_id"] and row["status"] != "restricted" for row in item["data"]["rows"]
        ):
            raise HTTPException(403, "Referenced requirement is restricted")


def effective_submission(view):
    if view["deadline_status"] != "upcoming" or view["lot_review_required"]:
        return None
    return next(
        (
            d
            for d in reversed([*view["deadlines"], *view["notice_deadlines"]])
            if d["kind"] == "submission" and d["status"] == "upcoming" and d.get("at")
        ),
        None,
    )


def purchase_guide(signal, role, refs, title, situation, next_step, package, procurement=None):
    def fact(key):
        return visible_fact(signal, key, refs)

    data = package["data"] if package else {}
    buyer, project = fact("buyer"), fact("project_number")
    lot = fact("package_number") or data.get("package_key", "")
    scope = (f"项目 {project}" if project else f"“{title}”") + (f"（包号 {lot}）" if lot else "")
    client = f"采购人“{buyer}”" if buyer else "公告中的采购主体"
    requirement, deadline = fact("eligibility"), fact("deadline")
    gate = f"本版列出的资格要求“{requirement}”" if requirement else "尚未核到原文的资格条件"
    timing = (
        f"本版公告所列投标或响应截止为“{deadline}”，是否已有更正"
        if deadline
        else "正式投标或响应截止应以哪份原文为准，是否有更正"
    )
    corrections = {c["kind"]: c for c in data.get("corrections", [])}
    dates = []
    for date_kind in ("question", "submission"):
        correction = corrections.get(date_kind)
        if correction and date_kind in data["deadlines"]:
            refs[date_kind] = correction["evidence"]
            dates.append("“" + short(correction["raw_text"], 48) + "”")
    if dates:
        timing = f"标包已登记更正{'、'.join(dates)}，谁能确认采用哪一版"
        if "submission" not in corrections:
            timing += "，正式投标截止还要到哪份原文核对"
    rows = [row for row in data.get("rows", []) if row.get("quote") and row["status"] != "restricted"]
    row = min(
        rows,
        key=lambda r: (
            r["status"] != "needs_review",
            r["status"] == "approved",
            r["category"] != "hard_gate",
        ),
        default=None,
    )
    clause = ""
    row_status = ""
    if row:
        quote = row["quote"]
        if row.get("evidence"):
            refs["clause"] = row["evidence"]
            if len(quote) < 10 and quote in row["evidence"]["quote"]:
                quote = row["evidence"]["quote"]
        updated = next(
            (
                c
                for c in reversed(data["corrections"])
                if c["kind"] == "requirements" and row["id"] in c["rows"]
            ),
            None,
        )
        if updated:
            refs["updated_clause"] = updated["evidence"]
            quote = updated["raw_text"]
        clause = short(quote)
        row_status = {"approved": "团队已复核", "needs_review": "更正后待复核"}.get(
            row["status"], "待独立复核"
        )
    pin = (
        {"id": package["id"], "revision": package["revision"], "row_id": row["id"] if row else None}
        if package
        else None
    )
    if procurement:
        # The opportunity calendar has already resolved competing dates and current
        # ACLs. Do not turn an old notice or a manually pinned bid into a second clock.
        refs.pop("deadline", None)
        refs.pop("question", None)
        refs.pop("submission", None)
        refs.pop("source_excerpt", None)
        dates = []
        situation = "标包已有后续公告，请按现行条款核对范围"
        next_step = "安排下一步前"
        status = procurement["deadline_status"]
        if procurement["lot_review_required"] or procurement["qualification_updates"] or status == "ended":
            gate = "按最新获准材料重新核对的资格条件"
            clause, pin = "", None
            for name in ("eligibility", "clause", "updated_clause"):
                refs.pop(name, None)
        # An older technical row can include a date in its prose even if no
        # deadline_kind was assigned. Only quote rows tied to a visible update.
        clause_evidence = refs.get("updated_clause") or refs.get("clause") or {}
        if row and (
            row.get("deadline_kind", "none") != "none"
            or clause_evidence.get("revision_id") not in procurement["lot_revisions"]
        ):
            clause, pin = "", None
            refs.pop("clause", None)
            refs.pop("updated_clause", None)
        current = effective_submission(procurement)
        timing = "正式提交时点仍待复核，请向采购经办人核对现行公告"
        if current:
            local = datetime.fromisoformat(current["at"]).astimezone(timezone(timedelta(hours=8)))
            timing = f"现行公告的提交时点为{local:%Y-%m-%d %H:%M}（北京时间），由谁核对本次递交安排"
            ev = current.get("evidence")
            if not ev and all(current.get(k) for k in ("signal_id", "revision_id", "span_id")):
                ev = {k: current[k] for k in ("signal_id", "revision_id", "span_id")} | {
                    "quote": current["raw_text"]
                }
            if ev:
                refs["submission"] = ev
    ended = (
        bool(procurement and procurement["deadline_status"] == "ended")
        or signal.get("notice_kind") in {"termination", "result"}
        or data.get("terminated")
    )
    if ended:
        timing = "本次采购已发布终止或结果信息，后续工作应依据哪份新公告"
    context = f"{clause}（{row_status}）" if clause else ("、".join(dates) or gate)
    if role == "sales":
        questions = [
            f"{scope}涉及{client}，谁实际提出业务需求，谁负责采购沟通？",
            f"{timing}？",
            f"{next_step}，{gate}由谁逐条确认，哪些材料要向伙伴或客户索取？",
        ]
        materials = [f"{scope}的采购公告与更正记录", f"{gate}的核对清单"]
        completion = ["分开记录买方发起人与代理经办角色", "注明已核公告版本、待补资格及责任人"]
        if clause:
            questions[2] = (
                f"{next_step}，应答表中的“{clause}”{row_status}。哪位同事能提供材料，资格条件另由谁确认？"
            )
            materials[1] = f"“{clause}”的应答及待补材料清单"
            completion[1] = "注明补遗版本、条款补件负责人和仍待核实的资格"
    else:
        questions = [
            f"{scope}中，{situation}，客户能提供哪一份脱敏样本帮助验证实际范围？",
            f"针对{gate}，已有哪项证明，哪些接口、数据或部署条件还要验证？",
            f"{next_step}，{timing}？怎样安排验证和验收？",
        ]
        materials = [f"{scope}的技术条款及附件版本", "资格证明对照表、接口清单和验证样例"]
        completion = ["逐项记录资格依据、技术前提及缺口", "区分正式截止与内部验证日期，记录验收人"]
        if clause:
            questions[0] = f"{scope}的应答表列有“{clause}”，客户能提供哪些已获授权的输入用于验证？"
            questions[1] = f"这项要求{row_status}。哪些材料已经齐备，怎样验证结果，谁负责验收？"
            materials[1] = f"“{clause}”对应的接口说明、获准样本和复核记录"
            completion[0] = f"为“{clause}”记录输入授权、复测方法和复核人"
    # A named proof document calls for a document review even when the user enters
    # through general meeting preparation. Do not reuse a superseded clause.
    evidence_text = clause or (requirement if procurement is None else "")
    kind = clause_coaching.document_kind(evidence_text)
    if not ended and kind in {"manufacturer_authorization", "certificate"}:
        questions, materials, _ = clause_coaching.interview(kind, role)
        questions[0] = f"{scope}，{questions[0]}"
        questions[-1] = f"{next_step}前，{questions[-1]}"
        completion = ["确认本包采用的材料范围", "记录证明版本、复核人和待补事项"]
    if ended:
        context = "当前项目的终止或结果公告"
        questions[-1] = f"{next_step}前，谁来确认是否还有新一轮采购，以及哪些已做的工作可留作记录？"
    if ended and procurement:
        terminal_notice = any(
            s["notice_kind"] in {"termination", "result"} for s in procurement.get("lot_sources", [])
        )
        context = "终止或结果公告" if terminal_notice else "本轮提交窗口已结束"
        questions = [
            f"{scope}的{context}由谁在项目中留档？",
            "哪些前期材料仍可在授权范围内复用？",
            "是否已有独立的新采购公告，下一次由谁核实？",
        ]
        materials = ["现行公告与变更记录", "可获准复用的既有项目资料"]
        completion = ["记录结束依据", "若有新采购，核实独立公告、资格与时间"]
    return questions, materials, completion, context, pin


def contextual(opp, signal, role, package=None, procurement=None):
    refs = {}

    def fact(key):
        return visible_fact(signal, key, refs)

    title, action = short(signal.get("title") or opp.title, 58), short(opp.next_action)
    next_step = f"团队下一步准备“{action}”" if action else "准备下次会面时"
    excerpt = relevant_excerpt(signal, refs)
    situation = f"原文提到“{excerpt}”" if excerpt else f"围绕“{title}”"
    kind = signal["kind"]
    people = GENERIC[role]["people"]
    pin = None
    if kind == "procurement":
        questions, materials, completion, context, pin = purchase_guide(
            signal, role, refs, title, situation, next_step, package, procurement
        )
    elif kind == "policy":
        notice, effective, eligibility = fact("notice_number"), fact("effective_date"), fact("eligibility")
        policy = f"“{title}”" + (f"（{notice}）" if notice else "")
        qualifying = f"原文所列“{eligibility}”" if eligibility else "原文未明确的申报资格"
        timing = f"文件注明施行日期“{effective}”" if effective else "施行日期尚待核实"
        window_excerpt = relevant_excerpt(
            signal, refs, labels=("申报时间", "申报期限", "受理时间", "受理期限"), key="application_window"
        )
        window = (
            f"原文另提到“{window_excerpt}”，本轮受理是否以此为准"
            if window_excerpt
            else "本轮受理窗口要向哪个部门查证"
        )
        if role == "sales":
            people = ["实际申报主体", "主管部门经办人", "客户预算负责人"]
            questions = [
                f"{policy}准备由哪一主体申报？{qualifying}由谁核对适用地区、行业和对象？",
                f"{timing}，{window}？客户自己的立项和预算到了哪一步？",
                f"{next_step}，需要谁提供哪份申报材料？若条件不适用，谁确认停止跟进？",
            ]
            materials = [f"{policy}的政策原文与当期申报通知", "主体与地域资格清单、预算待核记录"]
            completion = ["区分政策支持方向与已确认客户预算", "记录申报窗口来源、材料缺口及补证人"]
        else:
            people = ["申报材料负责人", "数据授权人", "验收指标负责人"]
            questions = [
                f"针对{policy}，{situation}，哪项要求需要业务数据或实施记录证明？",
                f"怎样验证{qualifying}，数据使用由谁授权，申报需要哪些证明？",
                f"{next_step}，{timing}，{window}？怎样让技术指标可以复核？",
            ]
            materials = [f"{policy}的条文与实施细则", "证明材料目录、数据授权记录与指标口径"]
            completion = ["逐条列出适用条件、反例与证据缺口", "记录验证数据与申报时间的独立依据"]
        context = qualifying
    else:
        if role == "sales":
            questions = [
                f"{situation}，由哪个部门先提出来，当前实际耗时或损失怎样记录？",
                f"围绕“{title}”，目前哪些人参与评估，预算由谁批准，哪些仍待确认？",
                f"{next_step}，下次能否请业务发起人一起核实需求，并约定可带回的材料？",
            ]
            materials = [f"“{title}”的线索原文", "现状访谈提纲、利益相关人记录"]
            completion = ["区分线索所述与客户当面确认的事实", "约定下一次验证动作、联系人及期限"]
        else:
            questions = [
                f"{situation}，哪个业务环节最适合先抽取一组获准样本？",
                f"验证“{title}”需要接入哪些现有系统，接口、权限与网络条件由谁提供？",
                f"{next_step}，先选哪项可重复测量的基线，与哪位验收人核对结果？",
            ]
            materials = [f"“{title}”的原文及当前业务流程说明", "脱敏样本申请、接口和测试基线表"]
            completion = ["区分已授权样本、待核接口与拟测指标", "确定复测方法、验收人及下一步输入"]
        context = excerpt or title
    return {
        "role": role,
        "opportunity_title": opp.title,
        "current_next_action": "核对现行公告并确认下一步" if procurement else opp.next_action,
        "people": people,
        "questions": questions,
        "materials": materials,
        "completion": completion,
        "source_refs": list({(entry["span_id"], entry["quote"]): entry for entry in refs.values()}.values()),
        "source_revision_id": signal["revision_id"],
        "source_signal_id": signal["id"],
        "bid_context_ref": pin,
        "guide_mode": "source_linked",
        "objection_context": context,
    }


def meeting_guide(db, actor, oid, role):
    # Preserve the normal tenant check even for a generic worksheet. No project facts survive a denied upstream ACL.
    business._get(db, actor, CommercialOpportunity, oid)
    try:
        opp = business._opportunity(db, actor, oid)
        signal = business._signal(db, actor, opp.signal_id, opp.space_id)
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
        return {
            "role": role,
            "opportunity_title": "",
            "current_next_action": "",
            **GENERIC[role],
            "source_refs": [],
            "source_revision_id": None,
            "source_signal_id": None,
            "guide_mode": "generic",
            "objection_context": "",
        }
    package = None
    if (
        signal["kind"] == "procurement"
        and signal.get("facts", {}).get("package_number", {}).get("status") != "conflict"
    ):
        package = match_package(db, actor, opp, visible_fact(signal, "package_number", {}))
    from app.api.commercial_citations import citations
    from app.services import commercial_field_checks

    lot = None
    if signal["kind"] == "procurement":
        view = business.procurement(db, actor, oid)
        if view["lot_review_required"] or view["lot_revisions"]:
            lot = view
    guide = contextual(opp, signal, role, package, procurement=lot)
    verified, pending = [], []
    source_cache = {}

    def locators(claim):
        result = []
        for ref in claim["sources"]:
            if not ref.get("span_id"):
                continue
            sid = ref["signal_id"]
            if sid not in source_cache:
                source_cache[sid] = business._signal(db, actor, UUID(sid), opp.space_id)
            notice = source_cache[sid]
            result.append({**ref, "title": notice["title"], "url": notice["url"]})
        return result

    for citation in citations(oid, db, actor)["items"]:
        data = citation["data"]
        source = citation.get("source")
        if not source:
            if data["disposition"] == "missing":
                pending.append({"topic": data["field"], "question": data["reason"]})
            continue
        claim = source["data"]
        if data["disposition"] == "not_applicable":
            continue
        if (
            data["disposition"] != "adopted"
            or not source["usable"]
            or claim.get("claim_type") in {"candidate", "unknown"}
        ):
            pending.append(
                {
                    "topic": data["field"],
                    "question": claim.get("verification_step") or "复核依据的有效期与适用范围",
                    "reason": {
                        "expired": "资料已过期",
                        "source_changed": "来源已修订",
                        "scheduled": "尚未生效",
                    }.get(source["review_state"], "尚待证实"),
                }
            )
            continue
        verified.append(
            {
                "topic": data["field"],
                "title": claim["title"],
                "subject": claim.get("subject_name") or "",
                "category": claim.get("subject_type"),
                "statement": claim["body"],
                "limit": claim.get("limitations", ""),
                "valid_until": claim["expires_at"],
                "revision": source["revision"],
                "claim_type": claim.get("claim_type"),
                "product_version": claim.get("product_version", ""),
                "partner_responsibility": claim.get("partner_responsibility", ""),
                "source_refs": locators(claim),
                "citation_id": citation["id"],
                "evidence": [r.get("quote", "") for r in claim["sources"] if r.get("quote")],
            }
        )
    lot_status = None
    if lot:
        current = effective_submission(lot)
        lot_status = {
            "status": lot["deadline_status"],
            "review_required": lot["lot_review_required"],
            "submission_at": current["at"] if current else None,
            "sources": lot.get("lot_sources", []),
            "qualification_changed": bool(lot["qualification_updates"]),
        }
    guide["preparation"] = {
        "verified": verified,
        "pending": pending,
        "lot": lot_status,
        "field_checks": commercial_field_checks.summary(db, actor, oid),
    }
    return guide
