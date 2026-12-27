"""Generate the same handover content as Markdown and Word from one fixed revision."""

import io
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from app.services.work_tasks.openxml import _docx_paragraph


def field_lines(rows, fields):
    result = []
    for item in rows:
        if isinstance(item, str):
            result.append(item)
            continue
        values = []
        for key, label in fields:
            value = item.get(key)
            if value is not None and value != "" and isinstance(value, (bool, int, float, str)):
                values.append(f"{label} {value}")
        if values:
            result.append(" · ".join(values))
    return result


def sections(snapshot):
    delivery, poc = snapshot["delivery"], snapshot.get("poc")
    version = snapshot.get("render_version", 1)
    lines = [
        (
            "移交范围",
            [
                f"项目 {delivery['title']}",
                f"基线版本 {delivery['revision']}",
                f"用途 {snapshot['purpose']}",
                f"基线摘要 {delivery['content_digest']}",
            ],
        )
    ]
    items = delivery.get("items") or []
    lines.append(
        (
            "承诺和交付项",
            field_lines(
                items,
                [
                    ("title", "事项"),
                    ("deliverable", "交付物"),
                    ("owner_id", "负责人"),
                    ("prerequisites", "前置条件"),
                    ("exclusions", "排除项"),
                    ("acceptance_criteria", "约定标准"),
                    *([("milestone", "里程碑"), ("due_at", "里程碑日期")] if version >= 2 else []),
                    ("status", "状态"),
                ],
            ),
        )
    )
    for item in items:
        if isinstance(item, dict) and item.get("source"):
            pins = item["source"]
            source = field_lines(
                [pins],
                [
                    ("entry_id", "资料"),
                    ("entry_revision", "资料版本"),
                    ("bid_id", "投标包"),
                    ("bid_revision", "投标版本"),
                    ("row_id", "条款"),
                ],
            )
            lines[-1][1].extend(f"{item.get('title', '交付项')} · {ref}" for ref in source)
    changes = delivery.get("changes") or []
    lines.append(
        (
            "范围变更",
            field_lines(
                changes,
                [
                    ("title", "变更"),
                    ("field", "字段"),
                    ("old", "原约定"),
                    ("new", "新约定"),
                    ("old_value", "原值"),
                    ("new_value", "新值"),
                    ("before", "原约定"),
                    ("after", "新约定"),
                    ("impact", "影响"),
                    ("status", "状态"),
                ],
            ),
        )
    )
    acceptance = delivery.get("acceptance") or []
    acceptance_lines = []
    for item in items:
        if not isinstance(item, dict):
            continue
        accepted = acceptance.get(item["id"], {}) if isinstance(acceptance, dict) else {}
        title = item.get("title", "交付项")
        for test in accepted.get("tests", []):
            detail = field_lines(
                [test],
                [
                    ("outcome", "结果"),
                    ("at", "测试时间"),
                    ("environment", "环境"),
                    ("observed", "实测"),
                    ("result", "实测"),
                    ("notes", "记录"),
                ],
            )
            acceptance_lines.extend(f"{title} · 测试 · {line}" for line in detail)
        for receipt in accepted.get("receipts", []):
            detail = field_lines(
                [receipt],
                [
                    ("state", "状态"),
                    ("signer_name", "签认人"),
                    ("confirmed_at", "签认时间"),
                    ("attachment_id", "凭证版本"),
                    ("sha256", "凭证摘要"),
                ],
            )
            acceptance_lines.extend(f"{title} · 凭证 · {line}" for line in detail)
        confirmation = accepted.get("active_confirmation") if version >= 2 else accepted.get("confirmation")
        if confirmation:
            methods = {
                "verified_customer_signature": "客户签名已验证",
                "independently_verified_external_receipt": "外部签收凭据已独立复核",
            }
            method = (
                methods.get(confirmation.get("method"), "签认已登记")
                if version >= 2
                else confirmation.get("method", "人工核验")
            )
            acceptance_lines.append(f"{title} · 签认方式 {method}")
    lines.append(("验收记录", acceptance_lines))
    if poc:
        info = [
            f"{k} {poc[key]}"
            for key, k in [
                ("title", "方案"),
                ("sample", "业务样本"),
                ("environment", "实测环境"),
                ("data_scale", "数据规模"),
                ("interfaces", "接口"),
                ("compute", "算力"),
                ("network", "网络"),
                ("acceptance", "验收条件"),
            ]
        ]
        info += field_lines(poc["routes"], [("route", "路线"), ("decision", "取舍"), ("reason", "依据")])
        for m in poc["measurements"]:
            observed = "未实测" if m["observed"] is None else f"{m['observed']} {m['unit']}"
            info.append(f"{m['metric']} · 目标 {m['threshold']} {m['unit']} · {observed}")
            if m.get("evidence"):
                info.append(f"测试依据 {m['evidence']['revision_id']} / {m['evidence']['span_id']}")
        lines.append(("方案与 POC", info))
    lines.append(("运维与回退", [snapshot["rollback"]]))
    unresolved = field_lines(
        (delivery.get("open_issues") or []) if snapshot["purpose"] == "customer" else [],
        [("title", "问题"), ("reason", "原因"), ("owner_id", "责任人")],
    )
    unresolved += [
        f"{issue['title']} · 负责人 {issue['owner_id']} · {'已认领' if issue.get('claimed_by') else '待认领'}"
        for issue in snapshot["open_issues"]
    ]
    lines.append(("未决事项与服务接收", unresolved))
    lines.append(
        (
            "附件清单",
            field_lines(
                snapshot["attachments"],
                [("title", "附件"), ("filename", "文件"), ("version", "版本"), ("sha256", "SHA-256")],
            ),
        )
    )
    return lines


DocumentKind = Literal["full", "solution", "poc", "acceptance", "operations"]
DOCUMENT_TITLES = {
    "full": "交付与服务移交",
    "solution": "方案说明",
    "poc": "POC 验证报告",
    "acceptance": "验收报告",
    "operations": "运维移交手册",
}


def deliverable_sections(document, snapshot, pack_data, snapshot_digest):
    """Project one deliverable from the already audience-filtered, frozen sources."""
    base = dict(sections(snapshot))
    delivery = snapshot["delivery"]
    poc = snapshot.get("poc")
    purpose = {"internal": "内部交接", "customer": "客户材料", "service": "服务运维"}[snapshot["purpose"]]
    metadata = [
        f"项目 {delivery['title']}",
        f"基线版本 {delivery['revision']}",
        f"用途 {purpose}",
        f"基线摘要 {delivery['content_digest']}",
        f"移交包摘要 {snapshot_digest}",
    ]
    if poc:
        metadata.append(f"已复核 POC {pack_data['poc_id']} · 第 {pack_data['poc_revision']} 版")
    blocks = [("冻结来源", metadata)]
    no_poc = "本冻结版本未关联已复核的 POC。"
    if document == "solution":
        constraints = field_lines(
            [poc] if poc else [],
            [
                ("sample", "业务样本"),
                ("data_scale", "数据规模"),
                ("interfaces", "接口"),
                ("compute", "算力"),
                ("network", "网络"),
                ("acceptance", "验收条件"),
            ],
        )
        route_names = {"process": "流程优化", "data": "数据治理", "ai": "AI 应用"}
        decisions = {"selected": "采用", "deferred": "待验证", "excluded": "排除"}
        routes = [
            f"{route_names.get(row['route'], row['route'])} · {decisions.get(row['decision'], row['decision'])} · {row['reason']}"
            for row in (poc["routes"] if poc else [])
        ]
        blocks.extend(
            [
                ("承诺范围与交付边界", base["承诺和交付项"] or ["待补交付承诺与约定标准。"]),
                ("设计条件", constraints or [no_poc + "设计条件待补。"]),
                ("技术路线与取舍", routes or [no_poc + "路线与依据待补。"]),
                ("范围变更", base["范围变更"]),
            ]
        )
    elif document == "poc":
        design = field_lines(
            [poc] if poc else [],
            [
                ("sample", "业务样本"),
                ("environment", "验证环境"),
                ("data_scale", "数据规模"),
                ("interfaces", "接口"),
                ("compute", "算力"),
                ("network", "网络"),
                ("acceptance", "验收条件"),
            ],
        )
        measurements = []
        for row in poc["measurements"] if poc else []:
            observed = "未实测" if row["observed"] is None else f"实测 {row['observed']} {row['unit']}"
            measurements.append(f"{row['metric']} · 目标 {row['threshold']} {row['unit']} · {observed}")
            if ref := row.get("evidence"):
                measurements.append(f"测试依据 {ref['revision_id']} / {ref['span_id']}")
        blocks.extend(
            [
                ("验证样本与条件", design or [no_poc + "样本和环境待补。"]),
                ("验证设计与指标实测", measurements or ["冻结版本未登记指标，目标及实测结果待补。"]),
            ]
        )
    elif document == "acceptance":
        evidence = []
        pending = []
        acceptance = delivery.get("acceptance") or {}
        for item in delivery.get("items") or []:
            if not isinstance(item, dict):
                continue
            record = acceptance.get(item["id"], {}) if isinstance(acceptance, dict) else {}
            for test in record.get("tests", []):
                ref = test.get("evidence")
                if ref:
                    evidence.append(f"{item['title']} · 测试依据 {ref['revision_id']} / {ref['span_id']}")
            if not record.get("tests"):
                pending.append(f"{item['title']} · 冻结版本未登记测试结果。")
            if not record.get("active_confirmation", record.get("confirmation")):
                pending.append(f"{item['title']} · 客户签认待确认。")
        blocks.extend(
            [
                ("交付项与约定标准", base["承诺和交付项"]),
                ("验收测试与签认", base["验收记录"] or ["冻结版本尚未登记验收记录。"]),
                ("测试依据", evidence or ["本版本可见范围未附独立测试出处。"]),
                ("待补验收记录", pending),
            ]
        )
    elif document == "operations":
        blocks.extend(
            [
                ("运维范围与负责人", base["承诺和交付项"] or ["待补移交范围与运维负责人。"]),
                (
                    "运行环境与依赖",
                    field_lines(
                        [poc] if poc else [],
                        [
                            ("environment", "环境"),
                            ("interfaces", "接口"),
                            ("compute", "算力"),
                            ("network", "网络"),
                        ],
                    )
                    or [no_poc + "运行环境与依赖待补。"],
                ),
                ("适用变更", base["范围变更"]),
            ]
        )
    blocks.extend(
        [
            ("运维与回退", base["运维与回退"]),
            ("未决事项与服务接收", base["未决事项与服务接收"]),
            ("附件清单", base["附件清单"]),
        ]
    )
    return blocks


def render_markdown(title, revision, checksum, blocks):
    result = [f"# {title}", "", f"移交包版本 {revision} · 内容摘要 {checksum}"]
    for heading, rows in blocks:
        result += ["", "## " + heading, ""] + [
            "- " + row.replace("\n", "\n  ") for row in (rows or ["未登记"])
        ]
    return ("\n".join(result) + "\n").encode()


def render_word(title, revision, checksum, blocks, *, edition_label="移交包版本", keep_from=None):
    rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paragraphs = [
        _docx_paragraph(title, bold=True, size=36),
        _docx_paragraph(f"{edition_label} {revision} · 内容摘要 {checksum}", size=18),
    ]
    for index, (heading, rows) in enumerate(blocks):
        together = keep_from is not None and index >= keep_from
        paragraphs.append(_docx_paragraph(heading, bold=True, size=26, keep_next=True, keep_lines=together))
        lines = [line for row in rows or ["未登记"] for line in row.splitlines()]
        for n, line in enumerate(lines):
            paragraphs.append(_docx_paragraph(
                line, size=21, keep_lines=together, keep_next=together and n < len(lines) - 1,
            ))
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<w:document xmlns:w="{word}"><w:body>'
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1200" w:bottom="1200" w:left="1300" w:right="1300"/></w:sectPr></w:body></w:document>',
    }
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as doc:
        for filename, content in parts.items():
            doc.writestr(
                ZipInfo(filename, (2000, 1, 1, 0, 0, 0)), content.encode(), compress_type=ZIP_DEFLATED
            )
    return buffer.getvalue()
