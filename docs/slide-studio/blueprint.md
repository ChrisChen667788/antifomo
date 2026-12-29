# 把业务交接画成可编辑的演示稿

适用于有明确先后关系的服务流程。例如跨店退货时，先核对门店权限，再找下单日适用的制度，最后由店长审核答复。这里的下单日规则来自虚构案例，不能用作实际退货依据。

本工具属于本地制稿模块。输入为业务人员整理的结构化 JSON。输出保留“模拟场景”页脚，适合合成演练和设计评审。全程无需模型、联网、真实投票或客户材料。它不执行审批，也不更新个人偏好库。

## 生成与复核

在仓库根目录运行。使用具备 backend 依赖的 Python 3.11+，预先设置已挂载的工作盘目录。每次指定新目录，避免覆盖曾经审阅过的稿件。

```sh
test -d "${WORK_DISK:?}" || exit 1
umask 077
RUN=$(mktemp -d "$WORK_DISK/blueprint.XXXXXXXX") || exit 1
export TMPDIR="$RUN" XDG_CACHE_HOME="$RUN/cache"
export PYTHONPATH=backend PYTHONDONTWRITEBYTECODE=1
python -m tools.slide_lab.blueprint --out "$RUN/retail"
python -m tools.slide_lab.blueprint --icon-sheet --out "$RUN/icons"
```

先阅读 `retail/blueprint.json` 和 `retail/blueprint.pptx`。修改 JSON 副本后可在本地调用 LibreOffice Impress、pdftotext、pdftoppm 逐页复核。若 soffice 不在 PATH 中，设置 `AF_SLIDES_SOFFICE` 为该程序的绝对路径。

```sh
python -m tools.slide_lab.blueprint --input "$RUN/retail/blueprint.json" \
  --out "$RUN/review" --proof
python -m tools.slide_lab.blueprint --icon-sheet --out "$RUN/objects" --proof
python -m pytest -q -p no:cacheprovider tools/slide_lab/test_blueprint.py
```

复核仅向隔离的本地 Office 实例传递本次新生成的幻灯片。目录里有 `blueprint.pdf`、逐页 PNG 以及 `proof.json`。报告包含文稿与 PDF 的 SHA-256，逐行比较文本框内的实际渲染文字，另查页外对象、明显的词框碰撞和局部低对比。核对失败返回非零退出码，保留已有产物用于排查。渲染器会受字体替换影响，特别是 PingFang SC。交付前复查目标放映设备上的字号、图标、箭头方向和审批含义。

## 组织四页内容

| 页 | 输入字段 | 阅读任务 |
| --- | --- | --- |
| 1 | topic、cover、question、可选 cover_icon | 先读两行问题，再看关键物件。封面图标可选 search、key、pen、seal，默认用 search。 |
| 2 | architecture、scope、systems、payloads、exceptions、reviewer | 逐步说清哪个系统处理什么，交给谁，什么情况会停。 |
| 3 | review_title、review_summary、evidence_title、evidence、decision、approved、rejected | 左侧三行事实，右侧复核问题和两个处理结果。审批人和审批动作取自第二页。 |
| 4 | verification、verification_hint、cases、stop_rule | 逐条列明测试条件、核查动作和预期处置。写清哪种情况应暂停试点。 |

- systems 按流程顺序填 3 到 5 个系统，每项用 name、action、icon。每对相邻系统需要一个 payload，写传递的具体内容。五系统时将载荷名称控制在 5 个汉字以内。
- 中间系统逐一对应 exceptions，按从左至右顺序，每项填写 condition、owner、action。末端交接人由 reviewer 指定。蓝色实线传递业务数据，橙色虚线把异常交给对应岗位。各个异常是独立分支。
- approved 和 rejected 也使用 condition、owner、action，批准与退回条件要分开。不可给未经确认的状态配上“通过”图标。cases 填 3 到 5 条，每条包含 given、check 和 expected。
- 输入是最多 64 KiB 的普通 JSON 文件。文字超出版心会在输出前拒绝。不要为缩短文本删除责任人、日期、生效条件或否定词。平行协作、一般有向图和多重回环无法原样表达，建议另画并行职责图或拆解为多个案例。
- 选择窗格中“系统”“岗位”“单据”和“用例”均可单独移动或取消组合。标签和单向连接线各自可编辑，手动挪动组件后须重新核对连线位置。保留人工精修的 PPTX 文件，从 JSON 重建会重新排版。

## 业务图标选用表

`--icon-sheet` 生成一张可独立使用的 `blueprint.pptx` 和用途表 `icons.json`。上排图标在 78 磅方框中绘制，下排在深色底的 40 磅方框中绘制。每个物件均由可拆分的原生图形构成。全组使用蓝色主形、深蓝侧面和亮蓝高光，关闭默认阴影以免小尺寸下轮廓粘连。

| 标识 | 主要用途 | 区分特征 |
| --- | --- | --- |
| store | 门店受理 | 遮阳篷和店门 |
| key | 访问权限 | 匙孔和两级齿 |
| library | 查阅制度 | 成排书脊和索引 |
| pen | 起草答复 | 笔尖和笔迹 |
| search | 检索原文 | 镜圈和放大行 |
| seal | 已复核通过 | 盾面和对勾 |
| paper | 核对单据 | 折角和标题 |

以上检查不衡量审美偏好或岗位人员的实际理解。将图标缩至放映尺寸，遮住文字，确认可区分核权、检索和批准。再恢复文字，分别走一遍正常交接、越权、缺件和退回。
