"""Synthetic in-memory checks for the local review desk. No plugins or uploads."""

from datetime import datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from typing import Annotated, Literal, get_args
from uuid import UUID
from zoneinfo import ZoneInfo

import guarded
from forecast_io import day
from lingua_days import REGIONS, amount, resolve, windows
from ops_store import fingerprint, pack, sample, verify
from pydantic import AfterValidator, BaseModel, ConfigDict, Field


class Entry(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


Region = Literal["英国", "新加坡"]
Failure = Literal[
    "无异常", "附件损坏", "原文被替换", "整条丢失", "记录重复", "清单变化"
]
Branch = Literal["英国", "新加坡", "中国", "美国"]
Date = Annotated[
    str,
    Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}$"),
    AfterValidator(lambda s: day(s).isoformat()),
]
REGION_CODE = {"英国": "GB", "新加坡": "SG", "中国": "CN", "美国": "US"}
Count = Annotated[int, Field(ge=1, le=500)]


class Restore(Entry):
    origin: Region = Field(alias="备份地区")
    target: Region = Field(alias="恢复地区")
    same_tenant: bool = Field(alias="租户一致")
    count: Count = Field(alias="原始记录数")
    problem: Failure = Field(alias="备份异常")
    row: Count = Field(alias="异常记录序号")
    budget: int = Field(alias="允许停机分钟", ge=1, le=1440)
    elapsed: int = Field(alias="已停机分钟", ge=0, le=1440)


def _backup(data):
    # Model a sender's manifest separately from the working copy. A re-packed
    # truncated backup may be internally consistent and still miss a source row.
    origin = REGION_CODE[data.origin]
    source = sample(data.count, origin)
    docs = [pack(*r) for r in source]
    payload = {
        "schema_version": "af.drill.1",
        "tenant": "example",
        "region": origin,
        "documents": docs,
    }
    known = fingerprint(payload)
    item = docs[data.row - 1] if data.problem != "无异常" else docs[0]
    if data.problem == "附件损坏":
        item["attachment"] = "AA=="
    elif data.problem == "原文被替换":
        item["source"] = "altered"
    elif data.problem == "整条丢失":
        docs.pop(data.row - 1)
        for i, d in enumerate(docs, 1):
            d["id"] = i
    elif data.problem == "记录重复":
        docs.insert(data.row, item.copy())
    payload["digest"] = "0" * 64 if data.problem == "清单变化" else fingerprint(payload)
    try:
        decoded = verify(payload)
    except ValueError:
        decoded = None
    return (
        len(docs),
        decoded == source and known == payload["digest"],
        decoded is not None,
    )


def _ops(raw):
    data = Restore.model_validate(raw)
    same = data.origin == data.target and data.same_tenant
    remaining = data.budget - data.elapsed
    rows = [
        [
            "停机预算",
            f"已用 {data.elapsed} / {data.budget} 分钟",
            f"剩余 {remaining} 分钟" if remaining > 0 else "预算已耗尽，升级值班主管",
        ]
    ]
    if not same:
        title = "恢复范围不符，停止核对"
        rows.append(
            [
                "来源与目标",
                f"{data.origin} → {data.target}",
                "核实租户和地区，不跨区恢复",
            ]
        )
    elif data.problem != "无异常" and data.row > data.count:
        title = "无法模拟指定异常"
        rows.append(["记录序号", data.row, f"请输入 1 到 {data.count} 之间的序号"])
    else:
        size, match, valid = _backup(data)
        rows.extend(
            [
                [
                    "记录数",
                    f"原始 {data.count} 条 · 备份 {size} 条",
                    "数量一致" if size == data.count else "核清缺失与重复项",
                ],
                [
                    "内容与附件",
                    "包内校验通过" if valid else "包内校验失败",
                    "继续对照独立清单" if valid else "重新导出并核对附件摘要和序号",
                ],
                [
                    "独立清单",
                    "逐项一致" if match else "未通过比对",
                    "在隔离环境演练恢复" if match else "停止恢复，重新取得完整备份",
                ],
            ]
        )
        if not match:
            title = "备份未通过，停止恢复"
        elif remaining <= 0:
            title = "备份吻合，停机预算已耗尽"
        else:
            title = f"{size} 条记录及附件吻合，待隔离试恢复"
    return {
        "headline": title,
        "columns": ["检查项", "结果", "下一步"],
        "rows": rows,
        "notes": [
            "只在内存中生成合成记录并比对独立清单。未连接数据库、写入资料或执行恢复。",
            "停机时间由演练人员填写，并非实测恢复时长。",
        ],
    }


State = Literal["可用", "已撤销", "已退役", "依赖外部系统"]
Resume = Literal["一次核对", "中断后续查", "续查前权限撤销", "续查前项目变化"]


class Tool(Entry):
    state: State = Field(alias="工具状态")
    mode: Resume = Field(alias="执行情境")
    age: int = Field(alias="权限快照距今秒数", ge=0, le=3600)
    calls: int = Field(alias="最多核对次数", ge=1, le=128)
    price: int = Field(alias="拟引用金额元", ge=0, le=99999999)
    term: int = Field(alias="拟引用月数", ge=1, le=360)
    include: bool = Field(alias="附带服务期限")


def _trial(data):
    external = data.state == "依赖外部系统"
    rights = ["evidence.read", "draft.create"]
    policy = guarded.execute(
        "convert",
        {
            "plugin": {
                "name": "contract-preview",
                "version": "1.0.0",
                "runner": "template",
                "task": "contract",
            },
            "declaration": {
                "permissions": rights + (["network.request"] if external else []),
                "required": ["price"],
                "optional": ["term"],
                "dependencies": ["crm"] if external else [],
                "human_confirmation": True,
            },
        },
    )
    source = "合同价 860000 元，服务期限 36 个月。"
    project = {"space_id": str(UUID(int=1)), "project_id": str(UUID(int=2))}
    scope = {**project, "lot": "A"}
    row = {
        "document": guarded.digest("synthetic-doc"),
        "ref": guarded.digest("row-1"),
        "lot": "A",
        "text": source,
        "text_digest": sha256(source.encode()).hexdigest(),
        "event": None,
    }
    ledger = {
        "snapshot": guarded.digest(row),
        "entries": [row],
        "index_verified": True,
        "can_rebuild": True,
    }
    address = {
        **scope,
        "schema_version": "af.ref.2",
        "ref": row["ref"],
        "document": row["document"],
        "revision": ledger["snapshot"],
        "expected_text": row["text_digest"],
    }
    evidence = []
    for field, text in [("price", "860000"), ("term", "36")]:
        if field == "term" and not data.include:
            continue
        start = source.index(text)
        evidence.append(
            {
                "address": address,
                "field": field,
                "start": start,
                "end": start + len(text),
            }
        )
    at = datetime.fromisoformat("2027-01-04T08:00:00+00:00")
    grant = {
        **scope,
        "actor": "model",
        "subject": "draft-agent",
        "project_revision": guarded.digest(ledger),
        "tool": policy["fingerprint"],
        "observed_at": (at - timedelta(seconds=data.age)).isoformat(),
        "expires_at": (at + timedelta(hours=1)).isoformat(),
        "permissions": rights,
        "offline": True,
        "retired": data.state == "已退役",
        "revoked": data.state == "已撤销",
        "fields": ["price", "term"],
        "limit": {"calls": data.calls, "milliseconds": 5000, "memory_mb": 16384},
    }
    trial = {
        "manifest": policy["manifest"],
        "grant": grant,
        "at": at.isoformat(),
        "projects": [{**project, "ledger": ledger}],
        "context": {"price": str(data.price), "term": str(data.term)},
        "remove": [] if data.include else ["term"],
        "evidence": evidence,
        "stop_after": 1 if data.mode != "一次核对" else None,
    }
    return trial, source, at


def _guarded(raw):
    data = Tool.model_validate(raw)
    trial, source, at = _trial(data)
    rows = []
    resumed = False
    try:
        if data.mode != "一次核对" and not data.include:
            raise ValueError("no second step")
        result = guarded.execute("draft", trial)
        if result["status"] == "paused":
            resumed = True
            nxt = (at + timedelta(seconds=1)).isoformat()
            grant = {
                **trial["grant"],
                "observed_at": nxt,
                "revoked": data.mode == "续查前权限撤销",
            }
            if data.mode == "续查前项目变化":
                grant["project_revision"] = guarded.digest("updated")
            rows.append(["断点", "已核对金额，期限待查", "重新读取权限和项目版本"])
            result = guarded.execute(
                "resume",
                {
                    **trial,
                    "grant": grant,
                    "at": nxt,
                    "checkpoint": result["checkpoint"],
                },
            )
    except ValueError:
        if not data.include and data.mode != "一次核对":
            why = "单字段没有续查步骤，请改为一次核对"
        elif data.state == "已撤销" or (resumed and data.mode == "续查前权限撤销"):
            why = "权限已撤销，停止使用草案"
        elif data.age > 300:
            why = "权限快照超过五分钟，重新核实授权"
        elif resumed and data.mode == "续查前项目变化":
            why = "项目版本已变，须从新版本重新核对"
        else:
            why = "核对金额、服务期限与证据原文"
        rows.append(["续查" if resumed else "试跑", "未生成草案", why])
        title = "核对中止，需人工复核"
    else:
        status = result["status"]
        if status == "draft_only":
            excerpt = source if data.include else source.split("，")[0]
            rows.append(["合成合同第 1 行", excerpt, "请按原文核对拟引用值"])
            for step in result["checkpoint"]["steps"]:
                field = step["field"]
                rows.append(
                    [
                        "金额（元）" if field == "price" else "期限（月）",
                        result["verified_fields"][field],
                        f"原文第 {step['start'] + 1} 至 {step['end']} 字，交人工复核",
                    ]
                )
            title = (
                "续查完成" if resumed else "核对完成"
            ) + f" · {len(result['verified_fields'])} 个字段可列入草案"
        elif status == "limited":
            msg = {
                "calls": "核对次数不足，请缩小范围或复核预算",
                "timeout": "超时，请缩小范围",
                "memory": "内存不足，转原生表单",
            }[result["reason"]]
            rows.append(["资源限制", "未生成草案", msg])
            title = "试跑达到预算限制"
        elif status == "native_fallback":
            title = "工具已退役"
            rows.append(["退役处理", "停止试跑", "改用原生合同表单"])
        elif status == "external_blocked":
            title = "外部依赖已拦截"
            rows.append(["离线策略", "涉及 CRM", "改用本地材料复核"])
        else:
            raise ValueError("unexpected status")
    return {
        "headline": title,
        "columns": ["环节", "结果", "下一步"],
        "rows": rows,
        "notes": [
            "仅在内存中模拟证据核对。单次核对按一个字段计数，续查会重新确认权限和项目版本。",
            "模型没有审批或签发权限。不会加载实际插件、发送请求或保存草案。",
        ],
    }


Language = Literal["中文", "英文", "德文"]
Order = Literal["未确认", "日月年", "月日年"]
Currency = Literal["CNY", "SGD", "GBP", "USD", "EUR"]


class Timing(Entry):
    customer: Branch = Field(alias="采购地区")
    delivery: Branch = Field(alias="交付地区")
    date: Date = Field(alias="截止日按世界时")
    hour: int = Field(alias="截止小时按世界时", ge=0, le=23)
    lead: int = Field(alias="提前工作日", ge=1, le=30)
    holiday: Date = Field(alias="采购休息日")
    off: Date = Field(alias="交付休息日")
    working: Date = Field(alias="交付补班日")
    ambiguous: str = Field(
        alias="原始单据日期",
        pattern=r"^(?:[0-9]{1,2}/[0-9]{1,2}/20[0-9]{2}|20[0-9]{2}-[0-9]{2}-[0-9]{2})$",
    )
    order: Order = Field(alias="日期顺序")
    value: str = Field(
        alias="单据金额", pattern=r"^(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?$"
    )
    currency: Currency = Field(alias="原币")
    language: Language = Field(alias="显示语言")


def _locale(raw):
    data = Timing.model_validate(raw)
    label = amount(
        data.value,
        data.currency,
        {"中文": "zh", "英文": "en", "德文": "de"}[data.language],
    )
    rows = [["金额", label["display"], f"保留 {label['scale']} 位小数，不换算币种"]]
    try:
        parsed = resolve(
            data.ambiguous, {"未确认": None, "日月年": "GB", "月日年": "US"}[data.order]
        )
    except ValueError:
        rows.append(["单据日期", data.ambiguous, "日期无效或与顺序冲突，核对原件"])
        pending = True
    else:
        pending = parsed["confirmation_needed"]
        if pending:
            values = parsed["options"]
            rows.append(
                [
                    "单据日期",
                    f"日月年 {values['DMY']} / 月日年 {values['MDY']}",
                    "向出具方确认日月顺序",
                ]
            )
        else:
            rows.append(["单据日期", parsed["date"], "对照原件确认"])
    if data.working == data.off:
        title = "交付日历冲突，暂缓排期"
        rows.append(["交付日历", data.off, "休息日与补班日冲突，请核实"])
    else:
        deadline = f"{data.date}T{data.hour:02d}:00:00Z"

        def calendar(region, holiday, extra):
            return SimpleNamespace(
                region=REGION_CODE[region],
                week=[1, 2, 3, 4, 5],
                holidays=[holiday],
                extra=extra,
            )

        req = SimpleNamespace(
            deadline=deadline,
            lead_days=data.lead,
            customer=calendar(data.customer, data.holiday, []),
            delivery=calendar(data.delivery, data.off, [data.working]),
        )
        calc = windows(req)
        due = calc["internal_due_date"]
        local = datetime.fromisoformat(deadline).astimezone(
            ZoneInfo(REGIONS[req.delivery.region][0])
        )
        rows.extend(
            [
                [
                    "采购当地截止",
                    calc["deadline_local"],
                    f"按采购日历倒推 {data.lead} 个工作日",
                ],
                ["交付当地截止", local.isoformat(), "在双方所在时区分别确认截止时间"],
                [
                    "内部截止",
                    due,
                    "交付当日可用"
                    if due in calc["shared_dates"]
                    else "交付当日休息，请提前协调",
                ],
            ]
        )
        for d in sorted(set(calc["customer_open"] + calc["delivery_open"])):
            same = d in calc["shared_dates"]
            rows.append(
                [
                    d,
                    "双方营业"
                    if same
                    else "仅采购营业"
                    if d in calc["customer_open"]
                    else "仅交付营业",
                    "核对重叠时段" if same else "协调替班",
                ]
            )
        title = (
            f"内部截止 {due} · 至采购截止共 {len(calc['shared_dates'])} 个共同营业日"
        )
    return {
        "headline": title + (" · 单据日期待确认" if pending else ""),
        "columns": ["项目或日期", "结果", "下一步"],
        "rows": rows,
        "notes": [
            "默认周一至周五营业，只计入填报的休息日与补班日。演练数据不代表法定节假日。",
            "营业日按当地日期标签对照，包含内部截止和采购截止日，不保证当天工作时段相交。单据日期与排期独立。",
        ],
    }


def tasks():
    return {
        "ops": {
            "title": "备份恢复前检查",
            "summary": "改变记录数量与故障类型，先确认备份可用范围和停机预算。",
            "options": {
                "备份地区": list(get_args(Region)),
                "恢复地区": list(get_args(Region)),
                "备份异常": list(get_args(Failure)),
            },
            "sample": {
                "备份地区": "英国",
                "恢复地区": "英国",
                "租户一致": True,
                "原始记录数": 30,
                "备份异常": "整条丢失",
                "异常记录序号": 3,
                "允许停机分钟": 45,
                "已停机分钟": 20,
            },
            "execute": _ops,
        },
        "guarded": {
            "title": "合同工具试跑",
            "summary": "按合成合同的金额和服务期限核对引用，检查撤权和续查结果。",
            "options": {
                "工具状态": list(get_args(State)),
                "执行情境": list(get_args(Resume)),
            },
            "sample": {
                "工具状态": "可用",
                "执行情境": "中断后续查",
                "权限快照距今秒数": 60,
                "最多核对次数": 2,
                "拟引用金额元": 860000,
                "拟引用月数": 36,
                "附带服务期限": True,
            },
            "execute": _guarded,
        },
        "locale": {
            "title": "跨地区交接日历",
            "summary": "按采购所在地倒推内部截止，比较两地营业日、单据日期和原币金额。",
            "options": {
                "采购地区": list(get_args(Branch)),
                "交付地区": list(get_args(Branch)),
                "日期顺序": list(get_args(Order)),
                "显示语言": list(get_args(Language)),
                "原币": list(get_args(Currency)),
            },
            "sample": {
                "采购地区": "英国",
                "交付地区": "新加坡",
                "截止日按世界时": "2027-03-29",
                "截止小时按世界时": 18,
                "提前工作日": 3,
                "采购休息日": "2027-03-26",
                "交付休息日": "2027-03-23",
                "交付补班日": "2027-03-27",
                "原始单据日期": "03/04/2027",
                "日期顺序": "未确认",
                "单据金额": "1234567.800",
                "原币": "GBP",
                "显示语言": "德文",
            },
            "execute": _locale,
        },
    }
