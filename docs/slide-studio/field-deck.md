# 从售前方案到服务复验的八页评审稿

用一宗虚构的退货咨询练习上线评审。业务负责人判断客服能否把草稿发给顾客，技术团队说明权限和引用如何校验，服务团队负责把误引追查到原请求。末页只申请内部演练，外发还需要复验和单独评审。

这是本地制稿示例。它不访问客户材料，不执行实际工单、检索、推理或审批，也不把设计判断写进个人偏好。模拟的退货规则仅供演练。

## 先看哪一页

| 页码 | 需要做出的判断 | 视觉安排 |
| --- | --- | --- |
| 1 | 本轮是否允许直接发给顾客 | 深色封面上的问题与档案库，保留一道简短建议 |
| 2 | 没有商品类别时，客服该追问什么 | 客服耳麦与原问题在左，补充条件前后的答复在右 |
| 3 | 哪些条款可以进入模型，谁复核草稿 | 三层[售前架构](field-map.md)，独立标明权限拒绝和缺少依据 |
| 4 | 与人工查条款相比，附引用的草稿省去哪一步 | 左侧比较三种做法，右侧提醒对整段操作计时 |
| 5 | 模拟请求误引主管资料，哪个岗位先处置 | 深色记录单保留身份、请求编号和错误引用，右侧说明停发、定位、复测 |
| 6 | 业务复验失败后，原工单如何续查 | [服务架构](field-map.md)分开版本与权限两条核查线，底部展示退回路径 |
| 7 | 每个用例要由谁复核什么证据 | 四列对齐，突出第 5 页同一编号，列出暂停条件 |
| 8 | 何时允许重新讨论外发 | 深色收尾，明确演练前、中、后三个责任节点 |

画布为 960 × 540 磅。正文页两侧各留 44 磅。蓝色表示主要判断或正常传递，琥珀色提示风险，青色标示预期条件。异常连线同时使用虚线和文字。标题、文字、分隔、背景光、图例、线条和节点保留为 PowerPoint 对象。第 7 页按行分组，用原生文本框对齐各列。[四个立体图标](field-icons.md)以透明 PNG 等比嵌入，可整体移动或替换，改变零件和材质请使用相应 Blender 文件。每页带简短讲者备注。

## 本地生成

在仓库根目录，使用安装了后端依赖的 Python 3.11+。先准备已获准使用的工作盘和本地图标目录。目录内需要 `vault.png`、`headset.png`、`chip.png`、`gate.png`，可按[图标说明](field-icons.md)生成。请保留每次导出的独立目录。

```sh
test -d "${WORK_DISK:?}" && test -d "${ICONS:?}" || exit 1
umask 077
RUN=$(mktemp -d "$WORK_DISK/review.XXXXXXXX") || exit 1
export TMPDIR="$RUN" PYTHONDONTWRITEBYTECODE=1
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PYTHONPATH="$PWD/backend:$PWD"
python -m tools.slide_lab.field_deck --icons "$ICONS" --out "$RUN/example"
python -m pytest -q -p no:cacheprovider tools/slide_lab/test_field_deck.py
```

打开 `example/field-deck.pptx` 查看原生稿。另存 `case.json` 的副本，替换同类退货演练中的问题和引用。可用以下命令渲染新稿，需安装 LibreOffice Impress 和 Poppler。若 soffice 不在 PATH 中，用 `AF_SLIDES_SOFFICE` 指向其绝对路径。

```sh
python -m tools.slide_lab.field_deck --input "$RUN/example/case.json" \
  --icons "$ICONS" --out "$RUN/rendered" --proof --fonts "${FONT_DIR:?}"
```

`FONT_DIR` 指向本机已有的微软雅黑目录，包含常规与粗体的 `msyh.ttc` 和 `msyhbd.ttc`。渲染进程只在临时配置内链接该目录下的这两个文件。省略 `--fonts` 时使用本地 Office 可见的字体，可能发生替换。用 `pdffonts` 检查最终 PDF。

## 替换范围与复查

- `question`、`clarification`、`condition`、`draft` 和 `source` 分别给出顾客问题、追问、补充条件、模拟草稿和可用条款。`restricted` 指定仅主管可用的资料。`request` 是串联误引和复验的模拟请求编号，由一到两个大写英文字母、短横线、三到四位数字组成。
- 输入仅接受 64 KiB 以内的普通 JSON 文件，单行文字超出版心会拒绝生成。应保留适用条件和否定词。图标须是 96 至 2048 像素、单个不超过 8 MB 的正方形透明静态 PNG。售前图、服务图、岗位和审批条件固定。更换行业或流程时需一并修改相关图面、备注和复测用例。
- `direction.json` 按页列出主图位置、图示类型、可见文字量、字号范围与阅读负担。检查器会提示相邻主视觉重复、连续三页密集、模拟标识缺失、画布越界或字号异常。以至少 27 个文字框或 330 个字符划作密集页。这些阈值只用于这一类评审稿。
- `--proof` 增加 `field-deck.pdf`、`page-1.png` 至 `page-8.png`、`overview.png` 和 `proof.json`。本地渲染核对文字、边界、明显重叠和局部对比度。若提供字体目录且可用 pdffonts，还会检查 PDF 实际使用的字体。检查失败返回非零退出码，保留已有产物。
- 先看总览，再核对第 3、6 页的异常分支和第 5、7 页的编号。程序不能确认业务规则适用性、真实演练效果或评审结论。目标放映设备上的 PowerPoint 和 WPS 仍需复查换行、线段位置与字体。手工修改请保留独立版本，从 JSON 重建会重新排版。
