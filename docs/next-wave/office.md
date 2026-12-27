# 文件交接前复核

在有权读取相关文件的隔离目录运行。所有输入均为本机路径，输出不写入项目。

```sh
backend/.venv311/bin/python scripts/next_wave/office_review.py positions layout.json source.pdf
backend/.venv311/bin/python scripts/next_wave/office_review.py responses view.json reviewed.xlsx returned.xlsx
```

第一项将 PDF 的真实页数、旋转信息和原件 SHA-256 与计划核对。布局 JSON 由制作者按原件给出。左上角为零，坐标按页面宽高归一化。示例中签章区压到受保护正文，必须先调整位置。仅检查声明的区域，不识别印章真伪，不执行签署。

```json
{
  "document": "此处替换为原文件的64位小写十六进制摘要",
  "expected_pages": 1,
  "seals": [{
    "page": 1,
    "allowed": {"left": 0.5, "top": 0.6, "right": 0.9, "bottom": 0.9},
    "proposed": {"left": 0.6, "top": 0.7, "right": 0.8, "bottom": 0.8},
    "protected": [{"left": 0.1, "top": 0.7, "right": 0.7, "bottom": 0.8}]
  }]
}
```

第二项使用合作方问答导出时的授权快照，读取其中 sheet.sheet、sheet.rows 中的 id 和 matrix 的 id、check。按该快照的问题顺序比较两份 Excel。沿用原生模板校验和仅文本规则，编号、题干、校验码或公式异常时整包拒绝。只输出序号、长度和状态，区分新增、变更、清空、一直为空、未变。两端空白沿用原生解析去除。无自动采纳或在线权限续期。

复查使用 `backend/.venv311/bin/python -m pytest scripts/next_wave/test_office_review.py`，实际生成 XLSX 与 PDF，含错页、旋转、盖章冲突、字段篡改、损坏文件。实体打印、Office 实机与签章真伪另验。
