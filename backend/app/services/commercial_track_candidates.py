"""Classify public discovery hits before a person imports one into a team space.

A verified detail flag means the caller retrieved the original notice body. It is
never inferred from a domain name, a search snippet, or a provider's relevance score.
"""

import json
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import date, datetime, time
from hashlib import sha256
from unicodedata import normalize
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from app.services.commercial_notice_fields import quotation_clocks
from app.services.source_url_privacy import canonicalize_persisted_url

BEIJING = ZoneInfo("Asia/Shanghai")
STAGES = (
    (
        "termination",
        r"终止公告|废标公告|流标公告|撤销公告|取消公告|项目终止|采购终止|招标终止|(?:暂停|中止|终止|取消|撤销)(?:本次)?(?:公开)?(?:采购|招标)(?:活动|公告)",
    ),
    ("correction", r"更正公告|变更公告|延期公告|延期开标|推迟开标|澄清公告|补充公告|更正通知"),
    (
        "result",
        r"中标(?:候选人|结果|供应商|公示|公告)|成交(?:结果|公示|公告)|定标(?:结果|公示)|中标通知书|采购结果|评标结果|遴选结果|结果公示|合同公告",
    ),
    ("intention", r"采购意向|招标计划|招标预告|采购需求公示|需求调查"),
    (
        "invitation",
        r"招标公告|采购公告|招标邀请|投标邀请|磋商公告|谈判公告|询价公告|比选公告|遴选公告|征集公告",
    ),
    (
        "policy",
        r"政策解读|指导意见|实施意见|行动计划|实施方案|若干措施|管理办法|发展规划|实施细则|印发.{0,45}(?:通知|规划)|政策通知",
    ),
)
STAMP = (
    r"\d{4}(?:[-/.年])\s*\d{1,2}(?:[-/.月])\s*\d{1,2}日?"
    r"(?:(?:T|\s*?)\d{1,2}[:：时点]\s*\d{1,2}(?::\d{2})?分?(?:Z|[+-]\d{2}:?\d{2})?)?"
)
DUE = re.compile(
    r"(?:提交投标文件|递交投标文件|投标文件递交|投标|提交响应文件|响应文件提交|响应文件递交|响应|提交报价文件|报价文件提交|报价)"
    r"截止(?:日期|时间|日)?(?:[、，]\s*开标时间和地点)?\s*[:：为]?\s*(" + STAMP + ")"
)
SUBMISSION_WINDOW = re.compile(
    r"(?:提交响应文件|递交响应文件|递交投标文件)时间\s*[:：]?\s*"
    r"(?P<start_year>20\d{2})年(?P<start_month>\d{1,2})月(?P<start_day>\d{1,2})日"
    r"\s*(?:至|到)\s*(?:(?P<end_year>20\d{2})年)?(?P<end_month>\d{1,2})月(?P<end_day>\d{1,2})日"
)


def _submission_window(match):
    first = _moment(
        f"{match['start_year']}-{match['start_month']}-{match['start_day']}"
    )
    year = match["end_year"] or match["start_year"]
    end = _moment(f"{year}-{match['end_month']}-{match['end_day']}")
    # Do not guess a year rollover, a midnight deadline or daily opening hours.
    return end if first and end and end[0] >= first[0] else None


PUBLISHED = re.compile(r"(?:发布时间|发布日期|公告日期)\s*[:：]\s*(" + STAMP + ")")
IDENTIFIERS = {
    "project_id": re.compile(
        r"(?:采购项目编号|招标项目编号|项目编号|采购编号|招标编号)\s*[:：]\s*([A-Za-z0-9][\w.()（）/-]{1,100})"
    ),
    "package_id": re.compile(
        r"(?:标包编号|分包编号|标段编号|标包号|标段号|包号)\s*[:：]\s*([A-Za-z0-9][\w.-]{0,40})"
    ),
    "purchaser": re.compile(
        r"(?:采购人(?:名称)?|招标人(?:名称)?)\s*[:：]\s*([^\n\r,，;；。]{2,100})"
    ),
}
PACK_IN_TITLE = re.compile(r"第\s*([\d一二三四五六七八九十]+)\s*(?:标包|标段|包)")
RANK = {
    k: i
    for i, k in enumerate(
        (
            "priority_review",
            "review_change",
            "track_intention",
            "verify_deadline",
            "verify_source",
            "manual_review",
            "policy_watch",
            "market_intelligence",
            "archived",
        )
    )
}


# Keep the original text and offsets for evidence. A bidding tool or meeting
# location alone is not what the purchaser is buying.
_OPENING_VENUE = re.compile(
    r"^\s*(?:[一二三四五六七八九十\d]+[.、．]\s*)?(?:开标地点|开标场所|开标方式|地点)\s*[：:]"
    r"(?=[^\n]{0,100}(?:开标|投标大厅|交易大厅))[^。；;\n]{0,160}[。；;]?\s*$"
)


_BIDDING_PORTAL = re.compile(r"(?:采购与)?招投?标管理系统(?=\s*(?:https?://|[（(]以下简称|[，,]网址))")


# Strip the venue name only when the following verb describes an administrative
# use of the procurement system. A purchase, new module or upgrade remains visible.
_PORTAL_ACTION = re.compile(
    r"(?:(?:政府|集中)?采购|招投?标)(?:评审|交易)?管理系统"
    r"(?=[，,\s]*(?:进行|完成|办理|在线)?(?:网上|电子|在线)?(?:招投标|开标|投标|报名|注册|下载采购文件))"
)


def _business_line(line):
    if re.search(r"采购标的|采购需求|采购内容|项目名称|系统(?:改造|开发|建设|升级)", line):
        return line
    if _OPENING_VENUE.fullmatch(line):
        return ""
    return _PORTAL_ACTION.sub("", _BIDDING_PORTAL.sub("", line))


def _key(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def _matches(term, text):
    needle = _key(term)
    if needle.isascii() and needle[0].isalnum() and needle[-1].isalnum():
        return (
            re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", text)
            is not None
        )
    return needle in text


def _digest(values):
    return sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def canonical_notice_url(raw):
    if not isinstance(raw, str) or any(ch.isspace() for ch in raw):
        return None
    normalized = canonicalize_persisted_url(raw)
    if not normalized:
        return None
    original = urlsplit(raw)
    if original.username is not None or original.password is not None:
        return None
    parts = urlsplit(normalized)
    pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"}
    ]
    # Some government portals keep the actual notice or lot in the fragment route.
    fragment = original.fragment if original.fragment.startswith(("/", "!/")) else ""
    return urlunsplit(parts._replace(query=urlencode(pairs), fragment=fragment))


def _moment(value):
    """Return (local instant, has clock). Missing times stay imprecise."""
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=BEIJING)
            if value.tzinfo is None
            else value.astimezone(BEIJING),
            True,
        )
    if isinstance(value, date):
        return datetime.combine(value, time.min, BEIJING), False
    if not isinstance(value, str):
        return None
    raw = normalize("NFKC", value).strip()
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", raw):
            return _moment(datetime.fromisoformat(raw.replace("Z", "+00:00")))
    except ValueError:
        return None
    raw = raw.replace("：", ":").replace("年", "-").replace("月", "-").replace("日", " ")
    raw = (
        raw.replace("时", ":")
        .replace("点", ":")
        .replace("分", "")
        .replace("/", "-")
        .replace(".", "-")
        .strip()
    )
    m = re.fullmatch(
        r"(\d{4})-\s*(\d{1,2})-\s*(\d{1,2})(?:[T\s]+(\d{1,2}):\s*(\d{1,2})(?::(\d{2}))?\s*(Z|[+-]\d{2}:?\d{2})?)?",
        raw,
    )
    if not m:
        return None
    year, month, day, hour, minute, second, zone = m.groups()
    try:
        if hour is None:
            return _moment(date(int(year), int(month), int(day)))
        base = f"{year}-{int(month):02}-{int(day):02}T{int(hour):02}:{int(minute):02}:{int(second or 0):02}"
        return _moment(
            datetime.fromisoformat(base + (zone or "").replace("Z", "+00:00"))
        )
    except ValueError:
        return None


def _show(moment):
    if not moment:
        return None
    stamp, timed = moment
    return stamp.isoformat() if timed else stamp.date().isoformat()


def _stage(text):
    for stage, pattern in STAGES:
        if re.search(pattern, text):
            return stage
    return "unknown"


def _match_locations(matched, title, text, purchaser):
    """Classify the occurrence, not just the word; a buyer can also buy a matching product."""
    locations = []
    normalized = _key(text)
    buyer = _key(purchaser) if purchaser else ""
    heading = _key(title)
    subjects = [_key(m[1]) for line in text.splitlines() if (m := SUBJECT.search(line))]
    for term in matched:
        fields = []
        if buyer and _matches(term, buyer):
            fields.append("purchaser")
        if any(_matches(term, subject.replace(buyer, " ") if buyer else subject) for subject in subjects):
            fields.append("subject")
        outside_buyer = heading.replace(buyer, " ") if buyer else heading
        if _matches(term, outside_buyer):
            fields.append("title")
        remainder = normalized.replace(buyer, " ") if buyer else normalized
        if _matches(term, remainder) and "subject" not in fields:
            fields.append("body")
        locations.append({"term": term, "fields": fields})
    return locations


def _disposition(stage, verified, source_stage, due, now, future_publication):
    statuses = {
        "termination": ("archived", "已终止、废标或撤销"),
        "result": ("market_intelligence", "跟踪中标客户与供应商"),
        "correction": ("review_change", "核对变更范围与原标包"),
        "policy": ("policy_watch", "政策线索，需要另找采购依据"),
        "intention": ("track_intention", "采购意向或计划，跟踪正式公告"),
    }
    if stage in statuses:
        return statuses[stage]
    if not verified:
        return "verify_source", "仅有检索摘要，先核对公告原文"
    # A generic portal heading often omits “招标公告”. A definite past
    # submission deadline in the original still closes that notice. Never
    # promote an unknown heading using a future date alone.
    if due and not future_publication:
        stamp, exact = due
        at, timed = now
        if stamp.date() < at.date() or (exact and timed and stamp <= at):
            return "archived", "已过原文列明的投标或响应期限"
    if stage != "invitation" or source_stage != "invitation" or future_publication:
        return "manual_review", "核对原文公告类型和发布时间"
    if due:
        if stamp.date() > at.date() or (timed and exact):
            return (
                "priority_review",
                "原文为招采公告且响应期限尚未到，待销售核实资格与后续更正",
            )
    return "verify_deadline", "原文截止时间待核、存在冲突或当天具体时点未知"


# Apply software-specific suitability checks only to a track that actually requests
# software/knowledge work. Equipment is a legitimate opportunity for hardware sellers.
SOFTWARE_TOPIC = re.compile(
    r"知识库|知识管理|知识检索|知识问答|知识图谱|智能问答|检索增强|应用开发|软件|(?<![a-z])rag(?![a-z])",
    re.IGNORECASE,
)
EQUIPMENT = r"(?:硬件(?:设备)?|(?:计算|网络|存储|安全|算力|专用|配套|终端)设备|服务器|交换机|计算机|显卡|一体机|设备)"
SUBJECT = re.compile(
    r"(?:采购标的|采购内容|采购范围|拟采购品目|标的名称|采购品目)\s*[:：]\s*(.+)"
)
EQUIPMENT_PURCHASE = re.compile(
    EQUIPMENT
    + r"(?:集中|公开)?(?:采购|购置|招标)|(?:采购|购置)(?:一批|配套)?"
    + EQUIPMENT
)
SOFTWARE_OBJECT = re.compile(
    r"应用软件|软件(?:系统|平台|开发|实施|许可|订阅|服务)?|知识库(?:系统|平台)|检索系统|问答系统"
)
NEGATED_EQUIPMENT = re.compile(
    r"(?:不(?:含|涉及|采购|包括)|无[需须]|不需要)(?:采购|购置|新增|另购)?" + EQUIPMENT
)


def _fit(terms, matched, title, text):
    if not any(SOFTWARE_TOPIC.search(t) for t in terms) or any(
        re.search(EQUIPMENT, t) and not SOFTWARE_TOPIC.search(t) for t in terms
    ):
        return "keyword_match", "按赛道词命中，标的适配性需人工确认", None
    lines = text.splitlines()
    fields = [match[1].strip() for line in lines if (match := SUBJECT.search(line))]
    # Headings show the product being tendered; arbitrary mentions deep in an
    # article (e.g. '服务器运行条件') cannot establish a hardware purchase.
    headings = [title, *(line.strip() for line in lines[:2] if line.strip())]
    purchase_lines = [
        line
        for line in headings
        if EQUIPMENT_PURCHASE.search(NEGATED_EQUIPMENT.sub("", line))
    ]
    hardware_fields = [
        line
        for line in fields
        if re.search(EQUIPMENT, NEGATED_EQUIPMENT.sub("", line))
        and not re.search(r"设备运维|设备维护|设备巡检|服务器运维", line)
    ]
    hardware = hardware_fields or purchase_lines
    if hardware:
        # A generic parent project name ending in '示范项目' is weak evidence
        # compared with an explicit delivered software product in the lot scope.
        explicit_software = any(SOFTWARE_OBJECT.search(s) for s in fields) or any(
            re.search(r"(?:软件|知识库系统|知识库平台)(?:及|与|和|、|采购)", s)
            for s in headings
        )
        if explicit_software:
            return (
                "mixed_scope_review",
                "采购范围涉及设备和软件，需核对软件是否单独成包及其份额",
                hardware[0][:240],
            )
        return (
            "hardware_scope_review",
            "标的指向设备采购，软件赛道词可能来自上层项目背景",
            hardware[0][:240],
        )
    direct = any(
        _matches(t, _key(field))
        for field in fields
        for t in matched
        if SOFTWARE_TOPIC.search(t)
    )
    if not fields:
        procurement_item_lines = [
            line.strip()
            for line in lines
            if re.match(r"^[（(][一二三四五六七八九十0-9]+[）)]", line.strip())
        ]
        named_service = any(
            re.search(
                re.escape(_key(t))
                + r"(?:与|及|和)[^。，；：:]{1,16}(?:服务|系统|平台)(?:[。；]|$)",
                _key(line),
            )
            for line in procurement_item_lines
            for t in matched
            if SOFTWARE_TOPIC.search(t)
        )
        direct = named_service or any(
            re.search(
                re.escape(_key(t))
                + r"(?:软件|系统|平台|服务|应用|建设|开发|集成|实施|项目){0,3}(?:采购|招标|购置|磋商|询价)",
                _key(line),
            )
            for line in headings
            for t in matched
            if SOFTWARE_TOPIC.search(t)
        )
    if direct:
        return (
            "software_scope_indicated",
            "标的或公告标题直接指向所跟踪的软件业务",
            None,
        )
    return "scope_unconfirmed", "行业词已命中，尚需从采购标的核实软件工作内容", None


def _identity(body, title):
    fields = {}
    for key, pattern in IDENTIFIERS.items():
        found = {v.strip() for v in pattern.findall(body)}
        fields[key] = next(iter(found)) if len(found) == 1 else None
    if not fields["package_id"]:
        lots = set(PACK_IN_TITLE.findall(title))
        if len(lots) == 1:
            fields["package_id"] = lots.pop()
    return fields


def classify_candidates(hits, *, terms, as_of):
    """Return sorted JSON-ready leads. Terms use OR; term matching excludes the query itself."""
    now = _moment(as_of)
    if not now:
        raise ValueError("as_of must be a valid ISO date or datetime")
    terms = list(
        dict.fromkeys(
            t.strip()
            for t in ([terms] if isinstance(terms, str) else terms)
            if isinstance(t, str) and t.strip()
        )
    )
    if not terms:
        raise ValueError("at least one topic or industry term is required")
    by_url = defaultdict(list)
    for hit in hits:
        if not isinstance(hit, Mapping) or not isinstance(hit.get("title"), str):
            continue
        title = hit["title"].strip()
        url = canonical_notice_url(hit.get("url"))
        if not title or not url:
            continue
        body = hit.get("source_text")
        body = (
            body.strip()
            if hit.get("verified_detail") is True and isinstance(body, str)
            else ""
        )
        text = body or (
            hit["snippet"].strip() if isinstance(hit.get("snippet"), str) else ""
        )
        source_title = (
            hit["source_title"].strip()
            if body and isinstance(hit.get("source_title"), str)
            else ""
        )
        content = "\n".join(_business_line(line) for line in text.splitlines())
        haystack = _key((source_title or title) + "\n" + content)
        matched = [term for term in terms if _matches(term, haystack)]
        first_lines = "\n".join(text.splitlines()[:4])[:600]
        source_stage = _stage(source_title) if source_title else "unknown"
        if source_stage == "unknown":
            source_stage = _stage(first_lines)
        stage_basis = source_title if _stage(source_title) != "unknown" else first_lines
        # A policy register can disambiguate a generic Opinion. Explicit tender headings
        # in mixed columns still take precedence, and snippets have no trusted source kind.
        if (source_stage == "unknown" and body and hit.get("source_kind") == "policy"
                and re.search(r"(?:意见|方案|办法|通知|规划|纲要)(?:[（(].{0,20}[)）])?$", (source_title or title).split("_", 1)[0].strip())):
            source_stage = "policy"
            stage_basis = source_title or title
        stage = _stage(title)
        if stage == "unknown":
            stage = source_stage
        # A search title alone cannot override a contradictory fetched notice heading.
        if (
            body
            and source_stage in {"termination", "correction", "result"}
            and stage == "invitation"
        ):
            stage = source_stage
        if not matched and not (
            body and stage in {"result", "termination", "correction"}
        ):
            continue
        due_fields = [(m[0], m[1]) for m in DUE.finditer(body)]
        quote_matches, unclear_quotation = quotation_clocks(body.splitlines(), source_title or title)
        due_fields.extend((clause, stamp.replace("（北京时间）","").replace("(北京时间)","")) for stamp, clause, _ in quote_matches)
        windows = list(SUBMISSION_WINDOW.finditer(body))
        deadlines = {_moment(m[1]) for m in due_fields}
        window_ends = {_submission_window(m) for m in windows}
        if not due_fields:
            deadlines = window_ends
        elif any(
            w is None or any(d is None or w[0].date() != d[0].date() for d in deadlines)
            for w in window_ends
        ):
            deadlines = set()
        due = deadlines.pop() if len(deadlines) == 1 and not unclear_quotation else None
        supplied = _moment(hit.get("deadline"))
        if (
            supplied
            and due
            and (
                due[0].date() != supplied[0].date()
                or (due[1] and supplied[1] and due[0] != supplied[0])
            )
        ):
            due = None
        publication = PUBLISHED.search(body)
        published = _moment(publication[1] if publication else hit.get("published_at"))
        state, reason = _disposition(
            stage,
            bool(body),
            source_stage,
            due,
            now,
            published and published[0].date() > now[0].date(),
        )
        fit, fit_reason, fit_quote = _fit(terms, matched, source_title or title, text)
        if state == "priority_review" and fit in {
            "hardware_scope_review",
            "mixed_scope_review",
            "scope_unconfirmed",
        }:
            state, reason = "manual_review", fit_reason
        ids = _identity(body, title)
        if body and hit.get("_bound_lot") and hit.get("revision_id"):
            ids["package_id"] = hit["_bound_lot"]
        named_buyer = ids["purchaser"] or (hit.get("verified_purchaser") if body else None)
        locations = _match_locations(matched, source_title or title, text, named_buyer)
        if state == "priority_review" and locations and all(m["fields"] == ["purchaser"] for m in locations):
            state, reason = "manual_review", "赛道词仅出现在采购人名称，须核对标的和工作范围"
        quote = next(
            (
                line.strip()
                for line in text.splitlines()
                if any(_matches(t, _key(line)) for t in matched)
            ),
            text or title,
        )
        if state == "priority_review" and not any(
            _matches(t, _key(body + " " + source_title)) for t in terms
        ):
            state, reason = (
                "manual_review",
                "赛道词仅出现在搜索标题，需在原文核实业务范围",
            )
        item = dict(
            title=title,
            url=url,
            stage=stage,
            matched_terms=matched,
            term_locations=locations,
            stage_basis=(stage_basis if source_stage == stage and body else title)[:240],
            source_kind=hit.get("source_kind") if body else None,
            fit=fit,
            fit_reason=fit_reason,
            disposition=state,
            reason=reason,
            evidence={"level": "source" if body else "snippet", "quote": quote[:480]},
            deadline=_show(due),
            published_at=_show(published),
            **{**ids, "purchaser": named_buyer},
        )
        if fit_quote:
            item["evidence"]["fit_quote"] = fit_quote
        if due:
            item["evidence"]["deadline_quote"] = (due_fields or windows)[0][0]
        # Distinct stages, lots or verified revisions at one URL remain separate.
        # A bare search hit is discarded in favour of the matching origin when one is available.
        signature = sha256(body.encode()).hexdigest() if body else None
        by_url[(url, _key(title))].append((item, signature))
    by_document = {}
    for (url, title_key), hits_at_url in by_url.items():
        verified = [(row, sig) for row, sig in hits_at_url if sig]
        for row, signature in hits_at_url:
            if not signature and any(
                (row["package_id"] is None or row["package_id"] == other["package_id"])
                and (row["stage"] == "unknown" or row["stage"] == other["stage"])
                for other, _ in verified
            ):
                continue
            # Across sites only merge identical verified documents with an explicit issuer,
            # project and lot. For weaker identities retain a canonical notice URL per result.
            if signature and all(
                (row["purchaser"], row["project_id"], row["package_id"])
            ):
                identity = [
                    "identified-notice",
                    row["purchaser"],
                    row["project_id"],
                    row["package_id"],
                    row["stage"],
                    signature,
                ]
            else:
                identity = [
                    "notice-url",
                    url,
                    title_key,
                    row["package_id"],
                    row["stage"],
                ]
            key = _digest(identity)
            source = {
                "url": url,
                "title": row["title"],
                "level": row["evidence"]["level"],
            }
            if key not in by_document:
                by_document[key] = {**row, "candidate_key": key, "sources": [source]}
            else:
                prior = by_document[key]
                if source not in prior["sources"]:
                    prior["sources"].append(source)
                # Different original revisions at the same weak URL cannot establish eligibility.
                if (
                    prior["disposition"] != row["disposition"]
                    or prior["deadline"] != row["deadline"]
                ):
                    prior.update(
                        disposition="manual_review",
                        reason="同一链接的办理状态或截止时间有差异，请核实原文",
                    )
    rows = list(by_document.values())
    for row in rows:
        row["sources"].sort(key=lambda s: (s["url"], s["title"]))
        row["url"] = row["sources"][0]["url"]
    # If a complete project/lot identity links an invitation to a terminal or changed
    # notice, surface the related primary source before treating that invitation as live.
    related = defaultdict(list)
    for item in rows:
        scope = (item["purchaser"], item["project_id"], item["package_id"])
        if (
            all(scope)
            and item["evidence"]["level"] == "source"
            and item["stage"] in {"result", "termination", "correction"}
        ):
            related[scope].append(item)
    for item in rows:
        if item["disposition"] == "priority_review":
            others = related.get(
                (item["purchaser"], item["project_id"], item["package_id"]), []
            )
            if others:
                item["disposition"], item["reason"] = (
                    "review_change",
                    "同一采购人、项目及标包另有变更或结果公告，请核对适用次序",
                )
                item["related_urls"] = sorted({r["url"] for r in others})
    return sorted(
        (r for r in rows if r["matched_terms"]),
        key=lambda row: (RANK[row["disposition"]], row["title"], row["url"]),
    )
