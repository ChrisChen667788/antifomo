"""Versioned commercial-track rules with source offsets and lot-local evidence."""
from collections import defaultdict
import re

from app.services.commercial_track_scope import sections
from app.services.commercial_notice_fields import qualification_clause
from app.services.commercial_track_candidates import (
    EQUIPMENT, IDENTIFIERS, NEGATED_EQUIPMENT, SUBJECT, canonical_notice_url, classify_candidates,
)

RULE_FIELDS = ("synonym_groups", "buyer_exclusions", "subject_exclusions", "implementation_exclusions")
IMPLEMENT = re.compile(r"实施要求|实施范围|交付要求|服务内容|技术要求|部署要求|项目实施|系统集成|软件实施")
SOFTWARE = re.compile(r"软件|知识库|知识图谱|平台建设|数字化改造|模型部署|系统集成|智能问答|应用开发")


def groups(values):
    result = {}
    for text in values or ():
        head, sep, tail = text.partition("=")
        words = [head.strip(), *(word.strip() for word in tail.split("|"))]
        if not sep or not all(words) or any("=" in word or len(word) > 100 for word in words):
            raise ValueError("同义词组应为 主词=同义词一|同义词二")
        for word in words:
            if word in result and result[word] != words[0]:
                raise ValueError("同义词不能重复归入多个词组")
            result[word] = words[0]
    return result


def terms(config):
    return list(dict.fromkeys([*config["terms"], *config.get("aliases", []), *groups(config.get("synonym_groups"))]))


def split_lots(hit):
    spans = hit.get("source_spans") or []
    partition = defaultdict(list)
    for line in sections(spans, hit.get("revision_id")):
        span = line.span
        # Keep headings in their input spans. A multi-line span is sliced at
        # the actual offset, so citations still point into the original.
        if "\n" in span["text"] or "\r" in span["text"]:
            if not line.text:
                continue
            span = {**span, "char_start": span["char_start"] + line.offset, "text": line.text}
        partition[line.lot].append({**span, "_subject": line.subject_start is not None})
    lots = [key for key in partition if key]
    if not lots:
        yield {**hit, "source_spans": partition[None]} if partition else hit
        return
    common = [s for s in partition[None] if not s["_subject"] and not IMPLEMENT.search(s["text"])]
    for key in lots:
        chosen = (common if len(lots) > 1 else partition[None]) + partition[key]
        yield {**hit, "source_text": "\n".join(s["text"] for s in chosen), "source_spans": chosen,
               "_bound_lot": key}


def _field(text):
    if IDENTIFIERS["purchaser"].search(text):
        return "buyer"
    if SUBJECT.search(text):
        return "subject"
    if IMPLEMENT.search(text):
        return "implementation"
    return "body"


def explain(item, hit, config, revision, at):
    mapping = groups(config.get("synonym_groups"))
    positives = terms(config)
    reasons = []
    scope = []
    for span in hit.get("source_spans", []):
        if span["revision_id"] != hit.get("revision_id"):
            continue
        text = span["text"]
        field = _field(text)
        if span.get("_subject") and field == "body":
            field = "subject"
        if field in ("subject", "implementation"):
            scope.append(text)
        words = [(v, "include") for v in positives] + [
            (v, "exclude") for v in config.get(field + "_exclusions") or ()
        ]
        for word, polarity in words:
            match = re.search(re.escape(word), text, re.I)
            if not match:
                continue
            left = max(0, match.start() - 64)
            reasons.append({
                "field": field, "term": word, "term_group": mapping.get(word, word),
                "span_id": span["id"], "revision_id": span["revision_id"],
                "offset": span["char_start"] + match.start(), "length": len(match[0]),
                "polarity": polarity, "quote": text[left:match.end() + 64],
            })
    original = [s for s in hit.get("source_spans", []) if s.get("revision_id") == hit.get("revision_id")]
    lines = [s["text"] for s in original]
    clause = qualification_clause(lines)
    item["qualification"] = [
        {"quote": s["text"][:500], "revision_id": s["revision_id"], "span_id": s["id"]}
        for s in original if s["text"].strip() in clause or
        re.match(r"^\s*(?:申请人(?:的)?资格要求|资格条件|资格要求|投标人资质|适用条件|申报条件)[：:]\s*\S", s["text"])
    ][:8]
    item["materials"] = [
        {"quote": s["text"][:500], "revision_id": s["revision_id"], "span_id": s["id"]}
        for s in original if re.search(r"(?:须|应|需)(?:提交|提供|附)|申报材料[：:]|证明材料[：:]", s["text"])
    ][:8]
    scope_text = "\n".join(scope)
    hardware = bool(re.search(EQUIPMENT, NEGATED_EQUIPMENT.sub("", scope_text)))
    software = bool(SOFTWARE.search(scope_text))
    kind = "mixed" if hardware and software else "hardware" if hardware else (
        "implementation" if software and IMPLEMENT.search(scope_text) else "software" if software else "unknown"
    )
    excluded = any(r["polarity"] == "exclude" for r in reasons)
    item.update(
        scope_kind=kind, excluded=excluded, reasons=reasons[:64], rules_revision=revision,
        as_of=at, lot_id=item["package_id"], revision_id=hit.get("revision_id"),
    )
    if item["disposition"] in ("archived", "review_change", "market_intelligence"):
        return
    if excluded:
        item.update(disposition="archived", reason="本包命中指定字段排除词，保留原句备查")
    elif not hit.get("source_spans") or not hit.get("revision_id"):
        item.update(disposition="verify_source", reason="缺少同版正文，先补充原件")
    elif item["stage"] == "policy" or (
        hit.get("source_kind") == "policy" and item["stage"] == "unknown"
    ):
        item.update(stage="policy", disposition="policy_watch", reason="仅核对适用条件与申报窗口，尚无采购依据")
    elif kind == "mixed":
        item.update(disposition="manual_review", reason="设备及软件实施并存，请售前核实本包可交付范围")
    elif item["disposition"] == "priority_review" and (
        kind == "hardware" or not any(r["field"] in ("subject", "implementation") for r in reasons)
    ):
        item.update(disposition="manual_review", reason="本包标的及实施要求缺少可确认的软件任务")


def classify(hits, config, revision, at, *, exact=False):
    """Exact replay uses the legacy terms; enhanced replay shares the same timestamp."""
    from app.services.commercial_track_subscriptions import scope_filter

    scoped = [part for hit in hits for part in split_lots(hit) if scope_filter(part, config) is None]
    effective = {**config, **{field: [] for field in RULE_FIELDS}} if exact else config
    candidates = classify_candidates(scoped, terms=terms(effective), as_of=at)
    indexed = defaultdict(list)
    for hit in scoped:
        indexed[canonical_notice_url(hit.get("url"))].append(hit)
    for item in candidates:
        options = indexed[item["url"]]
        originals = [h for h in options if h.get("revision_id")]
        hit = next((h for h in originals if not item["package_id"] or item["package_id"] == h.get("_bound_lot") or item["package_id"] in
                    IDENTIFIERS["package_id"].findall(h.get("source_text") or "")), None)
        if not hit:
            hit = originals[0] if len(originals) == 1 else {}
        if not exact:
            explain(item, hit, effective, revision, at)
    return [c for c in candidates if not config.get("stages") or c["stage"] in config["stages"]]


def signal_hit(signal):
    return {
        "title": signal["title"], "source_title": signal["title"], "source_kind": signal["kind"],
        "url": signal["url"], "source_text": "\n".join(s["text"] for s in signal["spans"]),
        "verified_detail": True, "source_spans": signal["spans"], "revision_id": signal["revision_id"],
        "verified_purchaser": (signal["facts"].get("buyer") or {}).get("value"),
    }
