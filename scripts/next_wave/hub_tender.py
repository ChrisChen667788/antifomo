"""Read-only tender exercises for review_hub. All evidence here is self-reported."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from amendment import fixture
from amendment_impact import ImpactPlan, evaluate, sha, stamp
from clauses import Blocked, digest, stitch
from clauses_lots import assess
from forecast_io import day
from notices_source import Invalid
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from scan import Box, intersection


class Entry(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


Name = Annotated[
    str, Field(pattern=r"^[a-zA-Z0-9_\u4e00-\u9fff][a-zA-Z0-9_.\u4e00-\u9fff-]{0,30}$")
]
Text = Annotated[
    str,
    Field(
        min_length=1,
        max_length=480,
        pattern=r"^[^|｜\x00-\x1f\u202a-\u202e\u2066-\u2069]+$",
    ),
]
Page = Annotated[int, Field(ge=1, le=3000)]
Date = Annotated[
    str,
    Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}$"),
    AfterValidator(lambda s: day(s).isoformat()),
]


class Fragment(Entry):
    page: Page = Field(alias="页码")
    table: Name = Field(alias="表名")
    key: Name = Field(alias="条款号")
    text: Text = Field(alias="第三列原文")


class Package(Entry):
    name: Name = Field(alias="标包")
    covered: bool = Field(alias="证明覆盖本包")
    owner: Name = Field(alias="责任人")
    reviewer: Name = Field(alias="复核人")
    checked: bool = Field(alias="证明内容已复核")
    state: Literal["已核实", "待核实", "已撤回"] = Field(alias="分包确认")
    end: Date = Field(alias="确认有效至")


class Clause(Entry):
    fragments: list[Fragment] = Field(alias="跨页原文", min_length=2, max_length=8)
    boundary: bool = Field(alias="已核对页尾与下页首行")
    proof: Name = Field(alias="证明编号")
    revoked: bool = Field(alias="证明已撤销")
    date: Date = Field(alias="核对日期")
    lots: list[Package] = Field(alias="逐包核对", min_length=1, max_length=24)


def _join(data):
    if not data.boundary:
        raise Blocked("not_boundary")
    pieces = {}
    pages = {}
    for i, f in enumerate(data.fragments, 1):
        if f.page in pages:
            raise Blocked("nonadjacent")
        text = f"{f.table} | {f.key} | {f.text}"
        ref = digest([f.page, text])
        pieces[ref] = {
            "page": f.page,
            "part": 1,
            "line": i,
            "text": text,
            "ref": ref,
            "status": "candidate",
        }
        pages[f.page] = [pieces[ref]]
    index = pieces, pages, {1: {"start": 1, "digest": digest(list(pieces))}}
    return stitch({}, index, {"refs": list(pieces), "column": 3})


def _issues(data, lot):
    # The exercise holds issuer/bidder/product constant. It never looks up a grant.
    proof = data.proof
    shared = {"issuer": "示例机构", "bidder": "示例投标人", "product": "示例产品"}
    volume = dict(**shared, id=lot.name, lot=lot.name, delegated=False)
    docs = {
        proof: dict(
            **shared,
            lots=[p.name for p in data.lots if p.covered],
            revoked=data.revoked,
        )
    }
    key = data.fragments[0].key
    row = {
        "owner": lot.owner,
        "ref": key,
        "status": "approved" if lot.checked else "submitted",
        "response": {"actor": lot.owner, "proofs": [proof]},
        "check": {
            "usable": lot.checked,
            "manual": False,
            "errors": [],
            "gaps": [],
            "match": [[proof]],
        },
        "review": {"actor": lot.reviewer, "approve": lot.checked},
    }
    entries = {}
    if lot.state != "待核实":
        entries[lot.name, key, proof] = {
            "decision": "confirm" if lot.state == "已核实" else "revoke",
            "expires": lot.end + "T23:59:59Z",
            "reviewer": lot.reviewer,
        }
    try:
        return assess(
            volume,
            row,
            docs,
            entries,
            datetime.fromisoformat(data.date).replace(tzinfo=UTC),
        )
    except Blocked as exc:
        return [str(exc)]


def _clauses(raw):
    data = Clause.model_validate(raw)
    columns = ["核对项", "位置或责任人", "发现", "下一步"]
    rows = []
    try:
        candidate = _join(data)
        trace = " → ".join(str(item["page"]) for item in candidate["pages"])
        rows.append(
            [
                data.fragments[0].key,
                f"原页 {trace}",
                candidate["joined"],
                "对照每页原文确认候选拼接",
            ]
        )
        joined = True
    except Blocked as exc:
        step = {
            "not_boundary": "先确认两段位于页尾和下页首行",
            "nonadjacent": "按原页顺序补齐缺页并删除重复页",
            "identity_or_condition": "核对表名和条款号，分别处理不同条款",
            "continuation": "检查原文是否明示「续下页」与「接上页」",
            "manual_condition": "分开复核数量、否定或例外条件",
        }.get(str(exc), "逐页检查原文与列位置")
        for f in data.fragments:
            rows.append([f.key, f"原页 {f.page}", f.text, step])
        joined = False
    fixes = {
        "proof_out_of_scope": "证明已撤销，换用新材料"
        if data.revoked
        else "另补覆盖本包的证明",
        "missing_lot_ack": "请复核人单独确认本包",
        "ack_revoked": "本包确认已撤回，重新申请",
        "ack_expired": "本包确认已过期，申请续期",
        "independent_review": "请责任人以外的人员复核",
        "repair_proof": "先复核证明内容",
    }
    gaps = 0
    for p in data.lots:
        reasons = [fixes[k] for k in _issues(data, p)]
        if sum(x.name == p.name for x in data.lots) > 1:
            reasons.insert(0, "标包重名，先核对分工")
        if not joined:
            reasons.append("先逐页厘清条款")
        gaps += bool(reasons)
        rows.append(
            [
                f"{p.name} 包",
                p.owner,
                f"{data.proof} · {p.state}",
                "，".join(reasons) if reasons else f"请 {p.reviewer} 对照原件复查",
            ]
        )
    return {
        "headline": ("已列出候选拼接" if joined else "暂缓拼接")
        + f" · {len(data.lots)} 条分工中 {gaps} 条待处理",
        "columns": columns,
        "rows": rows,
        "notes": [
            "每页仅填同一条款的边界行。候选内容仍需回到原页复查。",
            "仅按填报的核对日和逐包确认推演，默认同一签发方、投标方及产品。不会授权或改变证据。",
        ],
    }


class Reply(Entry):
    body: Text = Field(alias="答复摘录")
    action: Literal["复核", "替换", "撤回"] = Field(alias="处理方式")
    days: int = Field(alias="截止顺延天数", ge=-60, le=730)
    opening: int = Field(alias="开标顺延天数", ge=-60, le=730)
    delivery: int = Field(alias="履约顺延天数", ge=-60, le=730)
    proof_end: Date = Field(alias="证明有效至")
    expires: Date = Field(alias="分包确认有效至")
    finance: bool = Field(alias="报价负责人在岗")
    technical: bool = Field(alias="技术负责人在岗")


def _impact(data):
    # Rebuild a fresh two-row teaching case, without accepting exports or file paths.
    example = fixture()
    vol = example["view"]["volumes"][0]
    pin = example["plan"]["answers"][0]
    additions = []
    shifts = {
        "deadline": ("递交截止", data.days),
        "opening": ("开标时间", data.opening),
        "performance": ("履约时间", data.delivery),
    }
    for k, (label, n) in shifts.items():
        date = (stamp(vol[k]) + timedelta(days=n)).date().isoformat()
        value = date + "T00:00:00Z"
        pin["delay"][k] = value
        additions.append(f"{label}：{value}")
    body = data.body + "，" + "，".join(additions) + "。"
    pin["answer_sha256"] = sha(body)
    example["answers"]["items"][0]["spans"][0]["text"] = body
    example["view"]["proofs"][0]["end"] = data.proof_end
    example["ledger"]["entries"][0]["expires"] = data.expires + "T23:59:59Z"
    active = [data.finance, data.technical]
    for peer, enabled in zip(example["plan"]["owners"], active, strict=True):
        peer["active"] = enabled
    targets = pin["targets"]
    if re.search(
        r"不调整|保持原|无须|无需|不涉及|维持|除外|未涉及|不含|不适用", data.body
    ):
        raise Invalid("manual_date_review")
    anchors = re.findall(r"[a-zA-Z0-9_./-]*[0-9][a-zA-Z0-9_./-]*", data.body)
    if not anchors or set(anchors) - {t["anchor"] for t in targets}:
        raise Invalid("anchor")
    pin["targets"] = [t for t in targets if t["anchor"] in anchors]
    for t in pin["targets"]:
        t["action"] = {"复核": "review", "替换": "replace", "撤回": "withdraw"}[
            data.action
        ]
    example["plan"] = ImpactPlan.model_validate(example["plan"])
    return evaluate(**example, now=stamp("2026-10-05T00:00:00Z")), [
        pin["delay"][k][:10] for k in shifts
    ]


def _amendment(raw):
    data = Reply.model_validate(raw)
    columns = ["核对项", "位置", "发现", "下一步"]
    notes = [
        "合成 A 包以 2026-10-05 为核对日。原截止、开标、履约分别为 2026-12-01、2026-12-12、2027-01-15，均按 UTC 零时计算。",
        "仅推演摘录和填报日程，不核验答复真伪，不改报价、授权或发送通知。",
    ]
    try:
        impact, dates = _impact(data)
    except Invalid as exc:
        reason = {
            "explicit_lot_required": "按标包拆开摘录，确认明示「标包：A」",
            "answer_locator": "请核实摘录是否以正式答复开头",
            "manual_date_review": "存在暂定、取消或否定表述，请人工核对原答疑",
            "date_anchor": "摘录与填写的日程可能重复，逐项核对原公告",
            "anchor": "逐行核对编号，仅支持 A-1 和 TECH-09，每项限一次",
            "not_extension": "未发生截止顺延，请按普通变更处理",
            "certificate_dates": "证明截止早于生效日 2026-11-30，请核实原件",
        }.get(str(exc), "核对原始公告、日期和条款编号")
        return {
            "headline": "暂缓生成影响清单",
            "columns": columns,
            "rows": [["答复", "A 包", "待人工核对", reason]],
            "notes": notes,
        }
    ext = impact["extensions"][0]
    rows = [
        [
            "日程",
            "截止 / 开标 / 履约",
            " / ".join(dates),
            "开标或履约在前，请纠正日程"
            if ext["time_order_review"]
            else "对照正式日程",
        ]
    ]

    def owner(row):
        return {"finance": "财务", "sa": "售前"}.get(
            row["role"], "负责人不在岗，先改派"
        )

    for t in impact["targets"]:
        row = f"报价第 {t['quote_row']} 行" if t["kind"] == "quotation" else "技术条款"
        rows.append(
            [
                t["anchor"],
                f"第 {t['page']} 页 · {row}",
                f"拟{data.action}",
                owner(t) + "，复查对应原行",
            ]
        )
    labels = {
        "deadline": "截止",
        "opening": "开标",
        "performance": "履约",
        "gap": "连续覆盖",
        "reconfirm_opening_and_performance": "开标与履约待确认",
    }
    for detail in ext["rows"]:
        steps = []
        periods = detail["periods"]
        if "original_coverage" in detail["issues"]:
            steps.append("原日程已缺证明")
        if periods and periods[0]["after"]:
            steps.append("复核" + "、".join(labels[k] for k in periods[0]["after"]))
        if "renew_ack" in detail["issues"]:
            steps.append("续办分包确认")
        if "ack_expired" in detail["issues"]:
            steps.append("确认已失效，先补确认再核有效期")
        found = "，".join(steps) or (
            "人工复核证明" if detail["issues"] else "填报周期内未见缺口"
        )
        rows.append(
            [
                "证明与确认",
                f"第 {detail['page']} 页",
                found,
                owner(detail) if detail["issues"] else "按原件复查",
            ]
        )
    return {
        "headline": f"定位 {len(impact['targets'])} 行 · {len(impact['pending_notifications'])} 个岗位待提醒，未发送",
        "columns": columns,
        "rows": rows,
        "notes": notes,
    }


class Rect(Entry):
    x: int = Field(alias="左", ge=0, le=2000)
    y: int = Field(alias="上", ge=0, le=2000)
    w: int = Field(alias="宽", ge=1, le=2000)
    h: int = Field(alias="高", ge=1, le=2000)

    def bounds(self):
        return self.x, self.y, self.x + self.w, self.y + self.h

    def fits(self, size):
        try:
            Box(rect=list(self.bounds())).checked(size)
            return True
        except ValueError:
            return False


class Mark(Rect):
    name: Name = Field(alias="印章")
    page: Page = Field(alias="页码")
    angle: Literal["0°", "90°", "180°", "270°"] = Field(alias="旋转角度")


class Protected(Rect):
    page: Page = Field(alias="页码")
    name: Name = Field(alias="保护内容")


class Layout(Entry):
    total: Page = Field(alias="实际页数")
    expected: Page = Field(alias="预期页数")
    width: int = Field(alias="纸宽毫米", ge=1, le=2000)
    height: int = Field(alias="纸高毫米", ge=1, le=2000)
    allowed: Rect = Field(alias="允许签章区")
    marks: list[Mark] = Field(alias="拟签章", min_length=1, max_length=16)
    texts: list[Protected] = Field(alias="保护文字", max_length=32)


def _seals(raw):
    data = Layout.model_validate(raw)
    size = data.width, data.height
    last = min(data.total, data.expected)
    rows = []
    if data.total != data.expected:
        rows.append(
            [
                "整卷",
                "页数有差异",
                f"预期 {data.expected} 页，实际 {data.total} 页",
                "先核对目录和页序",
            ]
        )
    if not data.allowed.fits(size):
        rows.append(["整卷", "允许区越界", "超出纸张", "对照纸张尺寸重画允许区"])
    for b in data.texts:
        if b.page > last or not b.fits(size):
            rows.append(
                [f"第 {b.page} 页", "保护文字位置无效", b.name, "核对原页和保护范围"]
            )
    for i, m in enumerate(data.marks, 1):
        label = f"第 {m.page} 页 · {i} 号{m.name}"
        if m.page > last:
            rows.append(
                [
                    label,
                    "缺页" if m.page > data.total else "超出预期页数",
                    "页码未核实",
                    "补页或核对页码",
                ]
            )
            continue
        angles = {other.angle for other in data.marks if other.page == m.page}
        if angles != {"0°"}:
            rows.append(
                [
                    label,
                    "同页旋转不一致" if len(angles) > 1 else "页面有旋转",
                    m.angle,
                    "按原页统一方向后重新量取",
                ]
            )
            continue
        rect = m.bounds()
        if not m.fits(size):
            rows.append([label, "印章越界", "超出纸张", "按毫米重新量取"])
        if intersection(rect, data.allowed.bounds()) != rect:
            rows.append([label, "超出允许区", "章框未完全落入", "整体移入允许签章区"])
        zones = [b for b in data.texts if b.page == m.page]
        if not zones:
            rows.append(
                [label, "未提供保护文字位置", "无法核对遮挡", "标出本页原文范围"]
            )
        for b in zones:
            overlap = intersection(rect, b.bounds())
            if overlap:
                x, y, r, d = overlap
                rows.append(
                    [
                        label,
                        "遮挡文字",
                        f"{b.name} · {(r - x) * (d - y)} 平方毫米",
                        "移开章框并复查原文",
                    ]
                )
        for j, other in enumerate(data.marks[i:], i + 1):
            if other.page == m.page and intersection(rect, other.bounds()):
                rows.append(
                    [label, "印章重叠", f"与 {j} 号{other.name} 相交", "错开两枚印章"]
                )
    n = len(rows)
    return {
        "headline": f"{len(data.marks)} 处拟签章 · {n} 项待查"
        if n
        else "填报范围内未见位置冲突，仍需核对原件",
        "columns": ["位置", "发现", "说明", "下一步"],
        "rows": rows
        or [
            ["整卷", "待人工复查", f"已比对 {len(data.marks)} 处坐标", "核对原件与授权"]
        ],
        "notes": [
            "以未旋转纸张左上角为原点，向右、向下量取整数毫米。仅接触边界不计重叠。",
            "只比较填报的矩形范围。未读取原文件，不判断印章真伪，不执行签章。",
        ],
    }


def tasks():
    return {
        "clauses": {
            "title": "跨页条款与分包证明",
            "summary": "逐页核对表格续行，再看共用一份证明时哪个包还缺确认。",
            "sample": {
                "跨页原文": [
                    {
                        "页码": 17,
                        "表名": "技术要求",
                        "条款号": "T-03",
                        "第三列原文": "提供兼容性报告，续下页",
                    },
                    {
                        "页码": 18,
                        "表名": "技术要求",
                        "条款号": "T-03",
                        "第三列原文": "接上页：附检测机构原件",
                    },
                ],
                "已核对页尾与下页首行": True,
                "证明编号": "P-03",
                "证明已撤销": False,
                "核对日期": "2027-02-01",
                "逐包核对": [
                    {
                        "标包": lot,
                        "证明覆盖本包": True,
                        "责任人": owner,
                        "复核人": "主管丙",
                        "证明内容已复核": True,
                        "分包确认": state,
                        "确认有效至": "2027-02-28",
                    }
                    for lot, owner, state in [
                        ("A", "售前甲", "已核实"),
                        ("B", "售前乙", "待核实"),
                    ]
                ],
            },
            "execute": _clauses,
        },
        "amendment": {
            "title": "答疑与延期影响",
            "summary": "调整顺延天数，定位示例 A 包的报价行、技术要求和过期证明。",
            "sample": {
                "答复摘录": "采购人答复：标包：A，调整 A-1 与 TECH-09",
                "处理方式": "复核",
                "截止顺延天数": 62,
                "开标顺延天数": 55,
                "履约顺延天数": 54,
                "证明有效至": "2027-01-31",
                "分包确认有效至": "2027-01-31",
                "报价负责人在岗": True,
                "技术负责人在岗": True,
            },
            "execute": _amendment,
        },
        "seals": {
            "title": "签章位置核对",
            "summary": "按毫米填写章框和保护文字范围，分别检查缺页、文字遮挡与印章重叠。",
            "sample": {
                "实际页数": 11,
                "预期页数": 12,
                "纸宽毫米": 210,
                "纸高毫米": 297,
                "允许签章区": {"左": 90, "上": 196, "宽": 110, "高": 86},
                "拟签章": [
                    {
                        "印章": "单位章",
                        "页码": 11,
                        "旋转角度": "0°",
                        "左": 105,
                        "上": 210,
                        "宽": 40,
                        "高": 40,
                    },
                    {
                        "印章": "签名章",
                        "页码": 12,
                        "旋转角度": "0°",
                        "左": 150,
                        "上": 210,
                        "宽": 38,
                        "高": 38,
                    },
                ],
                "保护文字": [
                    {
                        "页码": n,
                        "保护内容": "报价金额",
                        "左": 100,
                        "上": 204,
                        "宽": 86,
                        "高": 12,
                    }
                    for n in [11, 12]
                ],
            },
            "execute": _seals,
        },
    }
