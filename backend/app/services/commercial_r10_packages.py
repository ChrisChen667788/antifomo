"""Cited package fields and conservative notice relations, evaluated on authorized revisions."""
import re
from collections import defaultdict
from unicodedata import normalize

from app.services.commercial_intelligence import FIELDS
from app.services.commercial_notice_obligations import obligations
from app.services.commercial_track_candidates import PACK_IN_TITLE, _stage

# A new explicit heading starts a package section. Free-text mentions never switch scope.
LOT = re.compile(r"^(?:(?:包号|标段编号|标包编号|分包编号)[：:]\s*([\w.-]+)|第\s*([\w.-]+?)\s*(?:标包|标段|包)(?:\s|[：:]|$))")
LABELS = {
    "subject": ["采购标的", "标的名称", "采购内容", "采购范围", "采购品目"],
    "purchase_month": ["预计采购时间", "预计采购月份", "预计采购月"],
    "performance_period": ["合同履行期限", "履约期限", "交付期限", "服务期限", "工期"],
    **{key: FIELDS[key] for key in ("budget", "ceiling", "eligibility", "deadline", "registration_deadline")},
}
FIELD = re.compile(r"^(" + "|".join(re.escape(x) for labels in LABELS.values() for x in labels) + r")[：:]\s*(.+)$")
STAGE_LABEL = re.compile(r"^(?:(?:采购阶段|交易阶段|公告类型)[：:]\s*)?(采购意向|招标计划|采购公告|招标公告|更正公告|变更公告|终止公告|废标公告|中标公告|成交公告|结果公告)\s*[。.]?$")
FIELD_KEY = {label: key for key, labels in LABELS.items() for label in labels}


def key(value):
    return normalize("NFKC", str(value or "")).strip().casefold()


def lot_key(value):
    normalized = key(value)
    numerals = dict(zip("一二三四五六七八九", "123456789", strict=True))
    if re.fullmatch(r"[一二三四五六七八九]?十[一二三四五六七八九]?", normalized):
        tens, ones = normalized.split("十")
        return str(int(numerals.get(tens, "1")) * 10 + int(numerals.get(ones, "0")))
    if normalized in numerals:
        return numerals[normalized]
    return str(int(normalized)) if normalized.isascii() and normalized.isdigit() and len(normalized) < 30 else normalized


def notice_stage(signal):
    if signal["kind"] == "policy":
        return "policy"
    stage = _stage(signal["title"])
    return stage if stage != "unknown" else signal["notice_kind"]


def package_rows(signal):
    groups = defaultdict(list)
    stages = {}
    declared = (signal.get("project") or {}).get("package_number")
    headings = [match for span in signal["spans"] if (match := LOT.match(span["text"]))]
    unique = {lot_key(m[1] or m[2]) for m in headings}
    if not declared and not unique:
        title_lots = set(PACK_IN_TITLE.findall(signal["title"]))
        if len(title_lots) == 1:
            declared = title_lots.pop()
    current = declared if len(unique) <= 1 else None
    for span in signal["spans"]:
        line = span["text"]
        heading = LOT.match(line)
        if heading:
            current = heading[1] or heading[2]
            groups[current]
            line = line[heading.end():].strip(" ：:")
        stage = STAGE_LABEL.fullmatch(line)
        if stage:
            stages[current] = (_stage(stage[1]), span["id"])
        field = FIELD.fullmatch(line)
        if field:
            groups[current].append(dict(field=FIELD_KEY[field[1]], value=field[2], span_id=span["id"], excerpt=span["text"]))
    # Additional parsed fields with certified original spans apply only to an unambiguous scope.
    if len(unique) <= 1:
        target = current or declared
        fields = groups[target]
        spans = {s["id"]: s["text"] for s in signal["spans"]}
        for name in LABELS.keys() & signal["facts"].keys():
            fact = signal["facts"][name]
            if fact.get("status") != "supported" or any(f["field"] == name for f in fields):
                continue
            for span_id in fact.get("span_ids", []):
                if span_id in spans:
                    fields.append(dict(field=name, value=fact["value"], span_id=span_id, excerpt=spans[span_id]))
    return [{"lot": lot, "stage": stages.get(lot, (notice_stage(signal), None))[0],
             "stage_span_id": stages.get(lot, (None, None))[1], "fields": fields,
             "evidence_id": signal["revision_id"]} for lot, fields in groups.items()]


def project_identity(signal):
    project = signal.get("project") or {}
    buyer = signal.get("buyer") or {}
    number, name = key(project.get("number")), key(buyer.get("name"))
    if signal["kind"] != "procurement" or not (number and name):
        return None
    return number, name


ALL_PACKAGES_END = re.compile(
    r"(?:本项目(?:的)?(?:所有|全部)(?:标包|采购包|包件)(?:均|全部)?(?:终止|废标|撤销)|"
    r"(?:本次|本项目)(?:终止|废标|撤销)(?:决定|公告)?(?:适用于|涉及|覆盖)(?:本项目)?(?:所有|全部)(?:标包|采购包|包件))"
)


def applies_to_all(signal):
    if notice_stage(signal) == "termination":
        return any(ALL_PACKAGES_END.fullmatch(s["text"].strip("。.")) for s in signal["spans"])
    return any(row["scope"] == "全项目所有标包" for row in obligations(signal))


def relate(origin, other, origin_lots, other_lots):
    if origin["id"] == other["id"] or not project_identity(origin) or project_identity(origin) != project_identity(other):
        return None
    a, b = origin.get("buyer") or {}, other.get("buyer") or {}
    if a.get("identifier_value") and b.get("identifier_value") and a["identifier_value"] != b["identifier_value"]:
        return None
    matched = sorted(origin_lots.keys() & other_lots.keys())
    global_scope = applies_to_all(origin) or applies_to_all(other)
    if not matched and not global_scope:
        return None
    matched_stages = {other_lots[lot] for lot in matched}
    relation = next(iter(matched_stages)) if len(matched_stages) == 1 else ("mixed" if matched_stages else notice_stage(other))
    has_change = bool(matched_stages & {"correction", "termination"}) or (global_scope and notice_stage(other) in {"correction", "termination"})
    return dict(signal_id=other["id"], title=other["title"], relation=relation, has_change=has_change,
                lots=matched, all_lots=global_scope, revision=other["version"], evidence_id=other["revision_id"])


class PackageIndex:
    def __init__(self, signals):
        self.groups = defaultdict(list)
        self.lots = {}
        self.rows = {}
        for signal in signals:
            self.groups[project_identity(signal)].append(signal)
            rows = package_rows(signal)
            self.rows[signal["id"]] = rows
            self.lots[signal["id"]] = {lot_key(p["lot"]): p["stage"] for p in rows if p["lot"]}

    def related(self, signal):
        group = project_identity(signal)
        if not group:
            return []
        return [relation for other in self.groups[group]
                if (relation := relate(signal, other, self.lots[signal["id"]], self.lots[other["id"]]))]
