"""Synthetic purchasing scenarios. Only in-memory records, never remote readers."""

from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from xml.etree.ElementTree import tostring

import notices
import radar_quality
import radar_recheck
import regions_report
from defusedxml.ElementTree import fromstring
from forecast_io import SHANGHAI, day, ensure
from notices_review import Plan, review
from pydantic import BaseModel, ConfigDict, Field

Time = Annotated[
    str, Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}$")
]
Day = Annotated[str, Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}$")]
Buyer = Literal["甲方", "乙方"]
Category = Literal["软件", "运维", "软硬件混合", "硬件"]
Status = Literal["有公告", "空日", "失败", "停采"]
Lot = Literal["第一包", "第二包"]
Amount = Annotated[int, Field(ge=0, le=1000)]

CODE = {
    "软件": ["72200000"],
    "运维": ["72500000"],
    "硬件": ["30200000"],
    "软硬件混合": ["72200000", "30200000"],
}
BUYERS = {"甲方": "BUYER-A", "乙方": "BUYER-B"}
LOTS = {"第一包": "LOT-0001", "第二包": "LOT-0002"}
FIRMS = {"主体甲": "firm-A", "主体乙": "firm-B"}


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def when(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=SHANGHAI)


def display(value):
    if not value:
        return "待核实"
    local = datetime.fromisoformat(value).astimezone(SHANGHAI)
    return local.strftime("%m-%d %H:%M" if local.year == 2026 else "%Y-%m-%d %H:%M")


def result(headline, columns, rows, notes):
    return {"headline": headline, "columns": columns, "rows": rows, "notes": notes}


class Search(Form):
    confirmed: bool = Field(alias="确认批次")
    limit: int = Field(alias="本轮地区上限", ge=1, le=2)
    fr: Status = Field(alias="法国结果")
    de: Status = Field(alias="德国结果")
    fr_code: Category = Field(alias="法国采购代码")
    de_code: Category = Field(alias="德国采购代码")
    include_ops: bool = Field(alias="纳入运维")
    exclude_hardware: bool = Field(alias="排除硬件")


class Change(Form):
    now: Time = Field(alias="核对时刻")
    buyer: Buyer = Field(alias="原公告采购方")
    translated: Buyer = Field(alias="译文采购方")
    amended: Buyer = Field(alias="更正采购方")
    parent: Literal["可核验", "未找到", "非当前版"] = Field(alias="原公告引用")
    same_number: bool = Field(alias="采购编号一致")
    lot: Lot = Field(alias="变更标包")
    new_due: Time = Field(alias="更正后截止")
    appointment: Time = Field(alias="原复核时间")


class Procurement(Form):
    search: Search = Field(alias="地区覆盖")
    change: Change = Field(alias="更正复核")


def calendar(s):
    # Exact-code preview against a one-day simulated queue. A suspended
    # region consumes no batch slot. Failures never become empty days.
    plan = regions_report.Plan(
        countries=["FRA", "DEU"], cpv="72000000", start="2026-04-03", end="2026-04-03"
    )
    budget = s.limit if s.confirmed else 0
    cells = {}
    for n, (key, state, category) in enumerate(
        zip(plan.cell_keys(), (s.fr, s.de), (s.fr_code, s.de_code), strict=True), 1
    ):
        if state == "停采":
            status = "skipped"
        elif budget:
            budget -= 1
            status = {"有公告": "complete", "空日": "empty", "失败": "failed"}[state]
        else:
            status = "pending"
        items = []
        if status == "complete":
            items.append(
                {"number": f"{n:06}-2026", "codes": CODE[category], "match": "category"}
            )
        cells[key] = {
            "state": status,
            "total": len(items) if status in ("complete", "empty") else None,
            "pages": [{"retrieved": len(items), "invalid": 0, "duplicates": 0}]
            if status in ("complete", "empty")
            else [],
            "items": items,
        }
    observed = set(regions_report.accepted_codes(cells, plan))
    include = {"72200000"} | ({"72500000"} if s.include_ops else set())
    exclude = {"30200000"} if s.exclude_hardware else set()
    # Keep a non-empty positive selection when none of the requested codes
    # occur, since regions_report.report treats an empty list as unrestricted.
    report = regions_report.report(plan, cells, include & observed, exclude & observed)
    choices = {
        row["country"]: regions_report.classify(row, include, exclude)
        for row in report["notices"]
    }
    tips = {
        "excluded": "排除硬件",
        "candidate": "转采购原文核查",
        "verify_lots": "逐包核查混合代码",
        "outside_selection": "未纳入本轮代码",
    }
    states = {
        "pending": "待确认或下一批",
        "empty": "空日",
        "skipped": "停采",
        "failed": "失败，重新采集",
        "complete": "已采集",
    }
    summary = []
    for country, label in (("FRA", "法国"), ("DEU", "德国")):
        state = report["calendar"]["2026-04-03"][country]["status"]
        item = choices.get(country)
        summary.append(
            f"{label} · "
            + (
                f"{'、'.join(item['codes'])}，{tips[item['decision']]}"
                if item
                else states[state]
            )
        )
    return summary


def procurement(raw):
    config = Procurement.model_validate(raw)
    c = config.change
    at, deadline, appointment = map(when, (c.now, c.new_due, c.appointment))
    original, plan = notices.example()
    root = fromstring(original)
    # All XML originates in the bundled fixture. Inputs are typed enums or
    # verified instants, never an XML/path parameter.
    for node, buyer in zip(root, (c.buyer, c.translated, c.amended), strict=True):
        node.find(".//PartyIdentification/ID").text = BUYERS[buyer]
    amended = root[2]
    amended.find(".//ChangedNoticeIdentifier").text = {
        "可核验": "DEMO-01",
        "未找到": "MISSING",
        "非当前版": "DEMO-02",
    }[c.parent]
    if not c.same_number:
        amended.find("ContractFolderID").text = "EXAMPLE-2"
    amended.find(".//ChangedSectionIdentifier").text = LOTS[c.lot]
    for origin, change, lot in zip(
        root[0].findall("ProcurementProjectLot"),
        amended.findall("ProcurementProjectLot"),
        plan["lots"],
        strict=True,
    ):
        selected = lot["lot"] == LOTS[c.lot]
        for field, value in (
            ("EndDate", deadline.date().isoformat()),
            ("EndTime", deadline.isoformat()[11:]),
        ):
            change.find(".//" + field).text = (
                value if selected else origin.find(".//" + field).text
            )
        lot["checks"][0]["appointment"] = appointment.isoformat()
        lot["reviewed_notice"] = plan["publications"][-1 if selected else 0]["number"]
    updated = tostring(root, encoding="utf-8")
    for pub in plan["publications"]:
        pub["source"]["xml_sha256"] = sha256(updated).hexdigest()
    audit = review(Plan.model_validate(plan), [updated], at)
    warnings = []
    for issue in audit["corrections"][0]["issues"]:
        warnings.append(
            {
                "buyer": "更正采购方不同",
                "procedure": "采购编号不符",
                "unresolved_reference": "未找到原公告",
                "branched_or_stale_reference": "引用非当前版本",
            }.get(issue, "更正关系待核实")
        )
    if "translation_conflict" in audit["blockers"]:
        warnings.append("译文采购方与原文不一致")
    if "future_publication" in audit["blockers"]:
        warnings.append("核对时点早于公告发布")
    rows = []
    for name, lot in zip(LOTS, audit["lots"], strict=True):
        check = lot["checks"][0]
        status = {
            "review_change": "确认后重排",
            "unchanged": "保留原预约",
            "past_proposal": "建议已过期，人工排期",
            "submission_closed": "已截止，停止提交",
            "original_after_deadline": "原预约过晚，立即复核",
            "deadline_unresolved": "暂停改期",
        }[check["state"]]
        if "milestones_unresolved" in lot["issues"] and lot["candidate_deadline"]:
            status = "截止晚于开标，重核时间"
        rows.append(
            [
                name,
                display(lot["previous_deadline"]),
                display(lot["candidate_deadline"]),
                display(check["appointment"]),
                display(check["proposed"])
                if check["proposed"] and status == "确认后重排"
                else "—",
                status,
            ]
        )
    return result(
        "暂停关联 · " + "、".join(warnings)
        if warnings
        else f"{c.lot}更正引用可核验，仍需人工复核",
        ["标包", "原截止", "候选截止", "原复核", "建议复核", "下一步"],
        rows,
        [
            f"原公告 {c.buyer}，译文 {c.translated}，更正 {c.amended}。均为北京时间，开标参考 2026-05-20 16:00，未修改日程。",
            "独立的 4 月 3 日双地区合成批次，只预演采购代码筛选，不请求网络。",
            *calendar(config.search),
        ],
    )


class Proof(Form):
    firm: Literal["主体甲", "主体乙"] = Field(alias="投标主体")
    scope: Literal["第一包", "第二包", "两个标包"] = Field(alias="适用标包")
    status: Literal["已复核", "待复核", "已撤回"] = Field(alias="材料状态")
    chain: Literal["主链", "独立链"] = Field(alias="授权链")
    start: Day = Field(alias="生效日期")
    end: Day = Field(alias="失效日期")
    delegation: bool = Field(alias="允许转授权")
    product: bool = Field(alias="产品匹配")
    issuer: bool = Field(alias="机构匹配")


class Qualification(Form):
    opening: Time = Field(alias="开标时间")
    performance: Time = Field(alias="履约时间")
    agent: bool = Field(alias="主体乙经代理投标")
    proofs: list[Proof] = Field(alias="资格证明", max_length=40)


ISSUES = {
    "not_reviewed": "待复核",
    "lot": "标包不符",
    "issuer": "机构不符",
    "product": "产品不符",
    "revoked": "已撤回",
    "delegate": "不可转授权",
}
MISSING = {
    "deadline": "投标截止",
    "opening": "开标",
    "performance": "履约",
    "gap": "连续有效期",
    "milestones_unresolved": "时间待核",
}


def qualification(raw):
    config = Qualification.model_validate(raw)
    xml, plan = notices.example()
    for scope in plan["lots"]:
        scope["opening"] = when(config.opening).isoformat()
        scope["performance"] = when(config.performance).isoformat()
        scope["bidders"][1]["delegated"] = config.agent
    plan["proofs"] = []
    for i, doc in enumerate(config.proofs, 1):
        plan["proofs"].append(
            {
                "serial": f"proof-{i}",
                "chain": "main" if doc.chain == "主链" else "other",
                "digest": sha256(f"local-{i}".encode()).hexdigest(),
                "kind": "service",
                "issuer": "issuer-1" if doc.issuer else "other",
                "product": "software" if doc.product else "other",
                "bidder": FIRMS[doc.firm],
                "lots": list(LOTS.values())
                if doc.scope == "两个标包"
                else [LOTS[doc.scope]],
                "start": day(doc.start).isoformat(),
                "end": day(doc.end).isoformat(),
                "delegate": doc.delegation,
                "reviewed": doc.status == "已复核",
                "revoked": doc.status == "已撤回",
            }
        )
    checked = review(Plan.model_validate(plan), [xml], when("2026-04-10 09:00"))
    rows = []
    count = 0
    for name, lot in zip(LOTS, checked["lots"], strict=True):
        for firm, party in zip(FIRMS, lot["bidders"], strict=True):
            rule = party["criteria"][0]
            windows = [w for chain in rule["chains"] for w in chain["windows"]]
            exclusions = sorted(
                {ISSUES[j] for p in rule["excluded"] for j in p["issues"]}
            )
            if "milestones_unresolved" in rule["issues"]:
                gap = "开标或履约时间冲突"
                action = "先核对里程碑"
            elif "missing_evidence" in rule["issues"]:
                gap = "、".join(exclusions) or "缺少证明"
                action = "补齐本包材料"
            elif "coverage_gap" in rule["issues"]:
                gap = " / ".join(
                    "、".join(MISSING[v] for v in chain["uncovered"])
                    for chain in rule["chains"]
                )
                action = "补续期或更换授权链"
            else:
                gap = "覆盖完整"
                action = "转人工核验原件"
                count += 1
            dates = "、".join(sorted({w["expires"] for w in windows}))
            rows.append(
                [
                    name,
                    firm,
                    display(lot["candidate_deadline"]),
                    dates or "—",
                    gap,
                    action,
                ]
            )
    return result(
        f"{len(rows)} 组主体与标包，{len(rows) - count} 组需补核",
        ["标包", "投标主体", "截止时间", "可用证明到期日", "覆盖检查", "下一步"],
        rows,
        [
            "标包截止为 2026 年 5 月 15 日及 18 日。按证明印载日期核对到履约日，首尾日均计入。",
            "仅同一授权链可衔接有效期。覆盖完整仍须复核原件及采购要求，不据此认定投标资格。",
        ],
    )


class Channel(Form):
    channel: Literal["政府采购", "行业公告", "海外公告"] = Field(alias="渠道")
    first: Amount = Field(alias="初筛有效")
    noise: Amount = Field(alias="初筛无关")
    recovered: Amount = Field(alias="补筛有效")
    extra: Amount = Field(alias="补筛无关")
    missed: Amount = Field(alias="两轮仍漏")
    rejected: Amount = Field(alias="两轮排除无关")
    outside: Amount = Field(alias="已选待核")


class Funnel(Form):
    seconds: int = Field(alias="每条复核秒数", ge=1, le=3600)
    hourly: int = Field(alias="每小时人力元", ge=0, le=100000)
    collect: int = Field(alias="每条采集分", ge=0, le=100000)
    available: bool = Field(alias="迁移副本可读")
    same: bool = Field(alias="迁移正文一致")
    channels: list[Channel] = Field(alias="抽检样本", min_length=1, max_length=3)


def relocation(config):
    prefix = "https://www.ccgp.gov.cn/cggg/zygg/gkzb/202604/t20260403_"
    body = "合成公告"

    def read(*_, **kwargs):
        return (
            {"body": body if config.same else "更正样本"}
            if config.available
            else {"error": "offline"}
        )

    def parse(text, *_, **kwargs):
        return {"document": {"body": text}}

    item = radar_recheck.relocated(
        {"url": prefix + "100.htm", "sha256": sha256(body.encode()).hexdigest()},
        prefix + "200.htm",
        read,
        parse,
        {},
    )
    return {
        "same": "正文一致，仍需核实原链接归属",
        "changed": "正文有变，暂停引用并核对更正",
        "unavailable": "副本失联，补取授权原文",
    }[item["state"]]


def funnel(raw):
    config = Funnel.model_validate(raw)
    ensure(len({c.channel for c in config.channels}) == len(config.channels))
    observations = []
    for c in config.channels:
        categories = [
            (c.first, "valid", True, True),
            (c.noise, "invalid", True, True),
            (c.recovered, "valid", False, True),
            (c.extra, "invalid", False, True),
            (c.missed, "valid", False, False),
            (c.rejected, "invalid", False, False),
            (c.outside, "uncertain", True, True),
        ]
        ensure(sum(n for n, *_ in categories) > 0)
        for n, verdict, picked, included in categories:
            observations.extend(
                [
                    {
                        "channel": c.channel,
                        "day": "2026-04-03",
                        "verdict": verdict,
                        "first": picked,
                        "first_and_rescue": included,
                        "priority": picked,
                    }
                ]
                * n
            )
    report = radar_quality.report(
        observations, config.seconds, config.hourly * 100, config.collect, "synthetic"
    )

    def pct(v):
        return f"{v:.1%}" if v is not None else "—"

    rows = []
    notes = [f"独立国内公告迁移样例 · {relocation(config)}。"]
    for channel, scored in report["channels"].items():
        a, b = scored["first"], scored["first_and_rescue"]
        for title, stage in (("初筛", a), ("含补筛", b)):
            rows.append(
                [
                    channel,
                    title,
                    stage["tp"],
                    stage["fp"],
                    stage["fn"],
                    pct(stage["precision"]),
                    pct(stage["false_positive_rate"]),
                    pct(stage["miss_rate"]),
                    stage["review_minutes"],
                    stage["estimated_cny_per_confirmed"] or "—",
                ]
            )
        rescue = b["tp"] - a["tp"]
        cost = b["review_minutes"] - a["review_minutes"]
        action = (
            f"补回 {rescue} 条有效线索，多用 {cost:.1f} 分钟，抽查新增误报"
            if rescue
            else "补筛未找回有效线索，抽查规则"
        )
        if b["excluded"] == b["total"]:
            action = "尚无明确结论，先完成待核样本"
        notes.append(
            f"{channel} · 共 {b['total']} 条，待核 {b['excluded']} 条。{action}。"
        )
    notes.append(
        "同日合成复核标签。待核计工时，不计准确性。误报率按全部无关样本算，漏报率按全部有效样本算。成本按输入工时与全部采集量估算。"
    )
    return result(
        f"补筛后命中 {report['all']['first_and_rescue']['tp']} 条，仍漏 {report['all']['first_and_rescue']['fn']} 条",
        [
            "渠道",
            "范围",
            "有效",
            "误报",
            "漏报",
            "查准率",
            "误报率",
            "漏报率",
            "复核分钟",
            "元/有效线索",
        ],
        rows,
        notes,
    )


def tasks():
    def card(title, summary, sample, fn):
        return {"title": title, "summary": summary, "sample": sample, "execute": fn}

    def proof(firm, lot, end, delegation):
        return {
            "投标主体": firm,
            "适用标包": lot,
            "授权链": "主链",
            "生效日期": "2026-01-01",
            "失效日期": end,
            "允许转授权": delegation,
            "材料状态": "已复核",
            "产品匹配": True,
            "机构匹配": True,
        }

    return {
        "procurement": card(
            "跨区公告与更正",
            "比较法德地区采集覆盖，核对采购方与公告引用后，再看哪一包需要改期。",
            {
                "更正复核": {
                    "原公告采购方": "甲方",
                    "译文采购方": "甲方",
                    "更正采购方": "甲方",
                    "原公告引用": "可核验",
                    "采购编号一致": True,
                    "变更标包": "第一包",
                    "核对时刻": "2026-04-10 09:00",
                    "原复核时间": "2026-05-10 18:00",
                    "更正后截止": "2026-05-15 16:00",
                },
                "地区覆盖": {
                    "确认批次": True,
                    "本轮地区上限": 2,
                    "法国结果": "有公告",
                    "法国采购代码": "软件",
                    "德国结果": "有公告",
                    "德国采购代码": "软硬件混合",
                    "纳入运维": True,
                    "排除硬件": True,
                },
            },
            procurement,
        ),
        "qualification": card(
            "逐包资格核对",
            "分别核对两家投标主体的材料、代理授权和履约前的有效期缺口。",
            {
                "开标时间": "2026-05-20 16:00",
                "履约时间": "2026-06-30 16:00",
                "主体乙经代理投标": True,
                "资格证明": [
                    proof("主体甲", "第一包", "2026-05-14", False),
                    proof("主体甲", "第二包", "2026-06-30", False),
                    proof("主体乙", "两个标包", "2026-07-01", False),
                ],
            },
            qualification,
        ),
        "funnel": card(
            "渠道质量与复核成本",
            "比较初筛和补筛的有效线索、误报、漏报与单条成本，找出应该调整的渠道。",
            {
                "每条复核秒数": 90,
                "每小时人力元": 120,
                "每条采集分": 20,
                "迁移副本可读": True,
                "迁移正文一致": False,
                "抽检样本": [
                    {
                        "渠道": "政府采购",
                        "初筛有效": 8,
                        "初筛无关": 2,
                        "补筛有效": 2,
                        "补筛无关": 1,
                        "两轮仍漏": 1,
                        "两轮排除无关": 25,
                        "已选待核": 1,
                    },
                    {
                        "渠道": "海外公告",
                        "初筛有效": 5,
                        "初筛无关": 1,
                        "补筛有效": 0,
                        "补筛无关": 3,
                        "两轮仍漏": 2,
                        "两轮排除无关": 15,
                        "已选待核": 2,
                    },
                ],
            },
            funnel,
        ),
    }
