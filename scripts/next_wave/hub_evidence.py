"""Synthetic, in-memory evidence review. No uploads, document access or model calls."""

from decimal import Decimal
from hashlib import sha256
from types import SimpleNamespace
from typing import Annotated, Literal, get_args
from uuid import UUID

import find
import scan_rows
from forecast_io import ensure
from pydantic import BaseModel, ConfigDict, Field


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


def report(headline, columns, rows, notes):
    return {"headline": headline, "columns": columns, "rows": rows, "notes": notes}


Item = Literal["实施费", "许可费", "运维费", "培训费"]
Money = Annotated[float, Field(ge=0, le=1_000_000_000)]
Day = Annotated[str, Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}$")]


class Page(Form):
    page: int = Field(alias="页码", ge=1, le=50)
    item: Item = Field(alias="费用项")
    amount: Money = Field(alias="小写金额（元）")
    words: str = Field(
        alias="原件大写",
        pattern=r"^[人民币零壹贰叁肆伍陆柒捌玖拾佰仟万亿元圆角分正整]{1,64}$",
    )
    start: Day = Field(alias="开始日期")
    end: Day = Field(alias="结束日期")


class Reading(Form):
    declared: Money = Field(alias="报价单总额（元）")
    pages: list[Page] = Field(alias="报价明细", min_length=1, max_length=50)


def yuan(amount):
    value = Decimal(str(amount))
    ensure(value.as_tuple().exponent >= -2)
    return format(abs(value), ".2f")


def reading(raw):
    data = Reading.model_validate(raw)
    ordered = sorted(data.pages, key=lambda row: row.page)
    ensure([r.page for r in ordered] == list(range(1, len(ordered) + 1)))
    pages = [
        SimpleNamespace(
            file=f"第{r.page}页",
            rows=[
                SimpleNamespace(cells=scan_rows.HEAD, continuation=False),
                SimpleNamespace(
                    cells=[r.item, yuan(r.amount), r.words, r.start, r.end],
                    continuation=False,
                ),
            ],
        )
        for r in ordered
    ]
    result = scan_rows.merge(pages, yuan(data.declared))
    advice = {
        "uppercase_review": "对照原件复核大写",
        "invalid_start": "检查开始日期",
        "invalid_end": "检查结束日期",
        "reversed_interval": "起止顺序颠倒",
    }
    rows = [
        [
            r["fragments"][0]["source"],
            r["cells"][0],
            r["cells"][1],
            r["cells"][2],
            r["expected_uppercase"],
            "、".join(advice[x] for x in r["issues"]) or "未见差异",
        ]
        for r in result["rows"]
    ]
    total = Decimal(result["sum_fen"]) / 100
    gap = total - Decimal(yuan(data.declared))
    count = sum(bool(r["issues"]) for r in result["rows"])
    return report(
        f"小写合计 {total:,.2f} 元，"
        + (
            "与总额一致"
            if result["agrees"]
            else f"较总额{'多' if gap > 0 else '少'} {abs(gap):,.2f} 元"
        )
        + f" · {count} 页待核",
        ["页码", "费用项", "小写（元）", "原件大写", "按小写换算", "复核建议"],
        rows,
        [
            "已按页码重排，每页按一条明细核对。合计吻合仍需逐页确认大写和日期。"
            if result["agrees"]
            else "先查重漏项与报价单总额，再逐页核对大写和日期。",
            "仅核对手工转录的合成数据，保留原件写法。未识别图片或改写报价。",
        ],
    )


Lot = Literal["第一包", "第二包"]
Role = Literal["销售", "售前", "交付", "服务"]
Query = Literal["验收", "授权", "验收与授权"]
Mode = Literal["仅关键词", "混合检索"]
ROLES = {"销售": "sales", "售前": "presales", "交付": "delivery", "服务": "service"}


class Retrieval(Form):
    lot: Lot = Field(alias="查询标包")
    role: Role = Field(alias="经验岗位")
    query: Query = Field(alias="检索目标")
    mode: Mode = Field(alias="匹配方式")
    threshold: int = Field(alias="语义门槛（50至100）", ge=50, le=100)
    withdrawn: bool = Field(alias="撤回第一包验收单")
    indexed: bool = Field(alias="索引已核实")


def corpus(data):
    # Each tuple is an invented document. Role cues influence rank, never scope.
    sources = [
        ("第一包", "试运行验收单", "试运行期满后组织验收。", None, {}),
        ("第一包", "项目移交表", "终验后移交结果清单。", [0.96, 0.28], {}),
        ("第一包", "签字回执", "记录由双方签署。", None, {"delivery": ["验收"]}),
        ("第一包", "厂商授权书", "核实授权期限和盖章。", None, {}),
        ("第二包", "联合验收表", "验收前核对授权文件。", None, {}),
        (
            "第二包",
            "渠道备案表",
            "查验原厂委托文件。",
            [0.28, 0.96],
            {"presales": ["授权"]},
        ),
    ]
    target = {"space_id": str(UUID(int=1)), "project_id": str(UUID(int=2))}
    ledger = {"index_verified": data.indexed, "can_rebuild": True, "entries": []}
    scope = {**target, "lot": data.lot}
    features, labels = [], {}
    for n, (lot, label, text, _, _) in enumerate(sources, 1):
        ref = f"{n:064x}"
        entry = {
            "lot": lot,
            "document": f"{n + 500:064x}",
            "ref": ref,
            "text": text,
            "text_digest": sha256(text.encode()).hexdigest(),
            "event": {"action": "withdraw"}
            if label == "试运行验收单" and data.withdrawn
            else None,
        }
        ledger["entries"].append(entry)
    ledger["snapshot"] = scope["revision"] = find.digest(ledger["entries"])
    for entry, (_, label, _, vector, cues) in zip(
        ledger["entries"], sources, strict=True
    ):
        if entry["lot"] != data.lot or entry["event"] is not None:
            continue
        labels[entry["ref"]] = label
        if vector or cues:
            features.append(
                {
                    "address": {
                        **scope,
                        "ref": entry["ref"],
                        "document": entry["document"],
                        "expected_text": entry["text_digest"],
                        "schema_version": "af.ref.2",
                    },
                    "vector": vector,
                    "cues": cues,
                }
            )
    result = {
        "projects": [{**target, "ledger": ledger}],
        "scope": scope,
        "role": ROLES[data.role],
    }
    if data.mode == "混合检索":
        result.update(
            model="synthetic-v1",
            features=features,
            embeddings={"验收": [1, 0], "授权": [0, 1]},
            threshold=data.threshold / 100,
        )
    return result, labels


def retrieval(raw):
    data = Retrieval.model_validate(raw)
    records, labels = corpus(data)
    tree = {"all": ["验收", "授权"]} if data.query == "验收与授权" else data.query
    result = find.execute("query", {"corpus": records, "tree": tree})
    actions = {
        "filter_conflict": "条件分散在不同文件，分开检索后逐份核对。",
        "index_pending": "先核对来源版本并重建索引，再重试。",
        "unavailable": "请回原业务系统核对来源范围和权限。",
        "no_match": "核查撤回记录，或调整目标后重新检索。",
    }
    lanes = {"keyword": "关键词", "semantic": "语义", "experience": "岗位经验"}
    rows, exact = [], 0
    for hit in result["hits"]:
        anchor = hit["anchor"]
        located = (
            anchor is not None
            and find.execute("locate", {"corpus": records, "anchor": anchor})["status"]
            == "exact"
        )
        exact += int(located)
        reasons = hit["reasons"]
        rows.append(
            [
                labels[hit["address"]["ref"]],
                "、".join(lanes[k] for k in reasons),
                "、".join(f"{v:.0%}" for v in reasons.get("semantic", {}).values())
                or "—",
                "已定位段落" if located else "仅供查找",
                "回原系统核对引用权限与版本" if located else "补查原文，暂不引用",
            ]
        )
    if not rows:
        rows.append([data.lot, "无可用结果", "—", "未定位", actions[result["status"]]])
    return report(
        f"{data.lot} · {len(result['hits'])} 份候选，{exact} 份可定位原文",
        ["来源", "匹配依据", "语义相似度", "原文定位", "下一步"],
        rows,
        [
            "只检索所选模拟标包内未撤回的资料。岗位仅改变经验提示，定位成功不授予引用权限。",
            "语义分值来自预设演示向量，不代表证据可信度。可切换到仅关键词比较增量。",
        ],
    )


Chapter = Literal[
    "项目验收", "付款安排", "交付节点", "服务保障", "违约责任", "供货边界", "背景综述"
]
TEMPLATES = {
    "项目验收": "验收需双方签署测试报告。",
    "付款安排": "收到发票后支付尾款。",
    "交付节点": "上线前确认里程碑。",
    "服务保障": "故障发生后两小时内响应。",
    "违约责任": "逾期承担违约责任。",
    "供货边界": "硬件由甲方自行采购，不含安装。",
    "背景综述": "项目目标为提升协作效率。",
}
TOPICS = {
    "acceptance": "验收",
    "payment": "付款",
    "liability": "违约",
    "scope": "范围",
    "schedule": "工期",
    "service": "服务",
}
State = Literal["可用", "不可用", "请求超时"]


class Section(Form):
    title: Chapter = Field(alias="章节类型")
    count: int = Field(alias="模拟字数", ge=20, le=10000)


class Context(Form):
    state: State = Field(alias="模拟模型状态")
    capacity: int = Field(alias="单批预算上限（最高4096）", ge=1, le=4096)
    limit: int = Field(alias="最多批次", ge=1, le=50)
    cost: int = Field(alias="预计每批秒数", ge=1, le=3600)
    sections: list[Section] = Field(alias="按原文顺序排列", min_length=1, max_length=30)


def context(raw):
    data = Context.model_validate(raw)
    from inference import rt, slices

    texts = [TEMPLATES[s.title].ljust(s.count, "文") for s in data.sections]
    plan = slices(
        {
            "chapters": texts,
            "capacity": data.capacity,
            "limit": data.limit,
            "seconds_per_slice": data.cost,
        }
    )
    batches = {
        n: (i, b["upper_bound"])
        for i, b in enumerate(plan["batches"], 1)
        for n in b["chapters"]
    }
    skipped = {s["chapter"]: s["reason"] for s in plan["skipped"]}
    rows = []
    fallback = 0
    for n, (section, text) in enumerate(zip(data.sections, texts, strict=True), 1):
        checks = rt.clauses.analyse(text, "rules")["matches"]
        topics = "、".join(dict.fromkeys(TOPICS[m["topic"]] for m in checks))
        fallback += int(n in skipped or data.state != "可用" or not topics)
        if skipped.get(n) == "oversize":
            action = "单章超限，按条款拆分再核"
        elif n in skipped:
            action = "批次已满，增加批次或人工复核"
        elif data.state != "可用":
            action = f"模型{data.state}，转人工复核"
        elif not topics:
            action = "规则未覆盖，转人工通读"
        else:
            action = "可排入计划，核对原文"
        slot = batches.get(n)
        rows.append(
            [
                f"{n} · {section.title}",
                section.count,
                rt.budget([text])["total"],
                f"第{slot[0]}批（{slot[1]}）" if slot else "未排入",
                topics or "无命中，需通读",
                action,
            ]
        )
    return report(
        f"预计 {len(plan['batches'])} 批，{fallback}/{len(rows)} 章需转人工 · 全部已做规则检查",
        ["章节", "字数", "单章预算", "计划批次（合计预算）", "规则提示", "下一步"],
        rows,
        [
            f"模型可用时，按每批 {data.cost} 秒估计，已排入部分约 {plan['estimated_seconds']} 秒。未实测耗时或调用模型。",
            "预算按 UTF-8 保守上界计入提示、模板和预留输出。规则只标记主题，未命中也需通读，不可据此签发。",
        ],
    )


def tasks():
    return {
        "reading": {
            "title": "报价金额与日期核对",
            "summary": "调换页码或修改大写，找出合计相符时仍需退回复核的明细。",
            "options": {"费用项": list(get_args(Item))},
            "sample": {
                "报价单总额（元）": 11000.30,
                "报价明细": [
                    {
                        "页码": 2,
                        "费用项": "运维费",
                        "小写金额（元）": 2400.05,
                        "原件大写": "贰仟肆佰元零伍分",
                        "开始日期": "2027-02-01",
                        "结束日期": "2027-12-31",
                    },
                    {
                        "页码": 1,
                        "费用项": "实施费",
                        "小写金额（元）": 8600.25,
                        "原件大写": "捌仟陆佰元贰角陆分",
                        "开始日期": "2027-01-01",
                        "结束日期": "2027-01-31",
                    },
                ],
            },
            "execute": reading,
        },
        "retrieval": {
            "title": "标包证据检索",
            "summary": "比较关键词与混合检索，区分可以回查的段落和仍需补证的线索。",
            "options": {
                "查询标包": list(get_args(Lot)),
                "经验岗位": list(get_args(Role)),
                "检索目标": list(get_args(Query)),
                "匹配方式": list(get_args(Mode)),
            },
            "sample": {
                "查询标包": "第一包",
                "检索目标": "验收",
                "经验岗位": "交付",
                "匹配方式": "混合检索",
                "语义门槛（50至100）": 85,
                "撤回第一包验收单": False,
                "索引已核实": True,
            },
            "execute": retrieval,
        },
        "context": {
            "title": "长标书分批复核",
            "summary": "调整章节字数、批次与模型可用性，检查哪些章节需要拆分或转人工。",
            "options": {
                "模拟模型状态": list(get_args(State)),
                "章节类型": list(get_args(Chapter)),
            },
            "sample": {
                "模拟模型状态": "可用",
                "单批预算上限（最高4096）": 2700,
                "最多批次": 1,
                "预计每批秒数": 12,
                "按原文顺序排列": [
                    {"章节类型": kind, "模拟字数": count}
                    for kind, count in [
                        ("项目验收", 180),
                        ("付款安排", 140),
                        ("服务保障", 850),
                        ("违约责任", 260),
                    ]
                ],
            },
            "execute": context,
        },
    }
