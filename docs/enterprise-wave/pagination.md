# 6.41.0 · 长标书逐段复验

目录和 PDF 书签可能都对齐，但某一段强制条款仍会在转换中丢失。[复验入口](../../scripts/next_wave/enterprise_pagination.py)在[原检查](../next-wave/pagination.md)之外，通过 Poppler 对照正文、页脚和字体。只读受信任的本地 DOCX 与同源 PDF，不启动桌面应用。

## 复现实验

在仓库根目录运行，准备 Python 3.11 依赖、LibreOffice 无界面版本、Poppler 及安装过模板字体的本地目录。WORK 指向获准使用的独立目录，AF_REGION_FONT_DIR 目录中应有许可可用的 Calibri.ttf、msyh.ttc。

```bash
P=backend/.venv311/bin/python
D="${WORK:?set output directory}/tender-641"
export PYTHONPATH=backend:scripts:scripts/next_wave
"$P" scripts/next_wave/enterprise_pagination_sample.py "$D"
V=$("$P" -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$D/render.json")
"$P" scripts/next_wave/enterprise_pagination.py "$(git rev-parse HEAD)" "$D/fixture.docx" \
  --font "Microsoft YaHei" --pdf libre "$V" "$D/fixture.pdf" > "$D/audit.json"
"$P" -m pytest -q scripts/next_wave/test_{enterprise_pagination,pagination}.py
```

[生成器](../../scripts/next_wave/enterprise_pagination_sample.py)仅渲染内置合成文档。它在目标目录保留原 DOCX、PDF、程序版本和两份文件的摘要，退出时清除临时字体及配置。已有目录会被拒绝。进行同源软件对照时保留同一份 DOCX，用其他软件导出独立文件，再在第二条命令末尾、输出重定向之前补充 `--pdf word 实测版本 导出路径` 和 `--pdf wps 实测版本 导出路径`。可多次提供 `--font`，按实际模板选择必须嵌入的 PDF 字体名。

## 如何读结果

| 字段 | 检查内容 |
|---|---|
| exports[].issues | 原件章节、目录印刷页码、PDF 书签与正文页的差异 |
| body.footer_mismatches | 页尾最后一个非空行与物理页码不符的页次 |
| body.first_differences | 按章核对从第一个标题起的正文字符序列。每章报告首个不同段的序号，最多展示 50 章。多余正文单独标记。摘要不含正文 |
| missing_embedded_fonts | 未找到带 Unicode 文本映射的嵌入字体，序号从第一个 --font 起算 |
| assessment.missing_office | 没有合格导出的软件清单。单一软件成功仍保留缺项 |
| assessment.render_disagreement | 通过单份检查后，各软件相对于首份的页数与标题所在页差异 |

退出码 0 表示本次提供的导出通过可重复检查。1 表示发现差异。2 表示输入不支持、导出不可读或缺少依赖。用于生产判断前仍需核实软件版本、原件授权、目录可用性、图片和条款的视觉呈现。脚本按两端文字规整后的顺序比对，忽略空白和换行，不能证明段落样式、签章或每个字的字形正确。页脚必须为单独一行十进制物理页码。多栏、跨页表格、自动编号、正文页眉、扫描件及分卷重编号可能须人工复验。

## 本轮测量

合成标书由 LibreOfficeDev 26.8.0.0.alpha0 实际导出。124 页 A4 含 4 页目录，120 个标题从第 5 页至第 124 页。目录印刷页、书签、正文标题均对齐。1,920 段正文按章顺序核对无差异，124 个页脚连续，PDF 中检测到带 Unicode 映射的嵌入字体 Microsoft YaHei。[回归用例](../../scripts/next_wave/test_enterprise_pagination.py)另检查丢段、增段、顺序变化、页码错误及缺失字体时剔除不合格的导出。

本次没有获准的客户原件、Microsoft Word 与 WPS 同源导出，仍缺跨办公软件生产验收。
