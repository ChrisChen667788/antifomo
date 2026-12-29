# 用商业原文检验选版，再把选择带回可编辑稿

这是演示文稿实验室的本机功能，适用于已授权的售前交流与服务评审。所有命令都在仓库根目录执行。只处理可在同一私有环境审阅的材料。即使代号匿名化，图中仍有原文，整套评测目录都要按原稿的保密级别管理。

## 先用模拟内容试排

1. 依照[图标制作](field-icons.md)准备独立透明 PNG。也可提供自行制作的同名正方形图标。
2. 安装后端依赖，使用 Python 3.11 以上环境、LibreOffice、Poppler。WORK 指向已挂载、空间足够的私有工作目录。ICONS 指向图标所在目录。若打开本机字体后仍有替代字形，可用 `--fonts` 指定含 msyh.ttc 和 msyhbd.ttc 的获准字体目录。命令只在一次性 Office 配置中使用它们。
3. 复制[示范大纲](field-story.json)，修改每页的角色、用途、主物件和三组要点。需要复杂技术关系时使用[原生架构图](field-map.md)。完整叙事可参考[上线评审稿](field-deck.md)。

```sh
export PYTHONPATH="$PWD/backend:$PWD"
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PYTHONDONTWRITEBYTECODE=1
umask 077
test -d "$WORK" && test -d "$ICONS" || exit 1
mkdir -p "$WORK/tmp"
export TMPDIR="$WORK/tmp"
python -m tools.slide_lab.field_director docs/slide-studio/field-story.json \
  --icons "$ICONS" --out "$WORK/brief"
```

默认值为各行的 0。要试用指定组合，创建 `preset.json`，例如 `{"layout":0,"contrast":0,"focus":1}`，运行时加入 `--preset "$WORK/preset.json"` 并指定新输出目录。单页的 `override` 可设为整数 0 或 1，优先于预设。输出包含可编辑 PPTX、PDF、渲染图、检查结果和每页的决策来源。不会改工作台全局主题。

| 编辑意图 | 对照项 | 0 | 1 |
| --- | --- | --- | --- |
| checklist 核查三项 | layout | 横向逐条 | 并列三栏 |
| section 段落引入 | contrast | 浅色标题区 | 深色标题区 |
| topic 介绍主题 | focus | 右上小图 | 左侧大图、右侧分条 |

三种对照的业务用途由编辑者指定。分栏也会改变行宽、字号与编号位置，主题页同时改变图标比例、留白、栏宽、标题折行和底色。评价整套排法时，不要将结果归因于某一个视觉元素。角色控制读者和页签，预设不包含跨客户、跨行业的默认偏好。

## 准备原文对照

仅以只读方式访问明确选择的本地 PPTX。不会调用原稿的宏、链接、批注、演讲者备注或外部对象。命令使用放映顺序，从 1 开始数物理页。段落编号从 0 开始，仅计普通文字形状内去掉两端空白后至少两个字符的段落，顺序为 XML 物理顺序。表格、图表与嵌图不提取。编号未必与阅读顺序相同。

```sh
python -m tools.slide_lab.field_source "$SOURCE" --page 3
```

默认输出源文件 SHA-256、段落序号和筛查结果。只有在有权查看的私有终端才可追加 `--show-local-text`。留意隐藏页、隐藏形状与分组、显式断行、页码、动态字段和可能的敏感号码。自动筛查无法替代对人名、业务秘密、数字单位、否定条件和逻辑完整性的人工检查。禁止把非并列关系的片段强行凑成三个要点，不可把节选当作完整客户稿。

以下为私有 spec.json 的结构，需替换所有示例值。每页明确一个标题和三组正文，单个序号为原段落，两个序号分别为小标题及说明。一个项目多份版本沿用同一个代号。项目代号由操作者确认，不能靠文件名证明项目独立。

```json
[
  {
    "path": "approved.pptx",
    "sha256": "在此填入本机核准版的完整摘要",
    "project": "P01",
    "pages": [
      {
        "page": 3, "role": "service", "title": 0,
        "items": [[1, 2], [3], [4]],
        "mark": "headset", "axis": "layout"
      }
    ]
  }
]
```

角色可为 service、presales，图标可为 headset、chip、vault、gate。每批最多 100 页。源稿更新后必须重新确认摘要和页码。同页、同组三段正文、同稿冒充两个项目会被拒绝。每次构建可把同一授权范围内多份材料的节选放进私有临时对照底稿。不要把临时底稿、网页、截图、回执或排名权重上传。

## 预先固定模型和比较方式

使用[原选稿台](panel.md)的有效授权训练事件。CAL 指向含 session.json 和个人校准日志的私有目录。OWNER 与 SPACE 是同一操作者的代号。旧模型仅使用训练分区，撤回或变化会阻止用旧权重评分。优先检查能否直接使用固定版式，不将盲评结果自动回填。

```sh
python -m tools.slide_lab.field_trial build "$WORK/run" \
  --calibration "$CAL" --owner "$OWNER" --space "$SPACE" \
  --icons "$ICONS" --spec "$WORK/spec.json"
```

初次输出 1920 像素的评审图，另以同份 PDF 渲染 768 像素的模型输入。按岗位和对照项平衡左右位置，封存两侧图片摘要、模型输入和预测。打开 run/blind/index.html，本人评审后确认导出。选择权重不会出现在网页上。试用新规则时，在看新答案前建立第二批，指定另外一批原稿、全新目录、`--previous "$WORK/run" --policy "$WORK/preset.json"`。新批次阻止同一文件、同一项目代号或相同三段正文组合跨批复用。近似文案、同一项目另取代号及同版模板仍需人工排查。

## 确认、导出与回顾

```sh
python -m tools.slide_lab.field_trial score "$WORK/run" \
  --calibration "$CAL" --owner "$OWNER" --space "$SPACE" \
  --receipt "$VOTES" --confirmed-by-reviewer
python -m tools.slide_lab.field_selection "$WORK/run" \
  --spec "$WORK/spec.json" --icons "$ICONS" --receipt "$VOTES" \
  --confirmed-by-reviewer --out "$WORK/run/chosen"
python -m tools.slide_lab.field_review "$WORK/run" \
  --receipt "$VOTES" --out "$WORK/run/chosen"
```

同一批多次导出需在三条命令中都重复提供各个 `--receipt` 参数。只在本次提供的文件内按题取最高修订号，同版冲突拒绝处理。工具无法获知未提供的新版回执。只有明确的 A/B 计入命中率，模型弃权单列，平局、撤回、跳过和缺答均不构成有效选择。报告按题汇总，macro 另按有明确选择的项目代号等权平均。standard 和 alternative 是固定两种设计方向的命中数，区别于屏幕左右位置。policy_hits 只在预注册的复测批次出现。

打开 chosen/index.html 过滤读者、对照项和预测偏差。每份源稿独立输出，按原页序排序，只包含明确选中的节选。回执变化后应重新生成到新目录，旧导出仍是历史快照。下载前核对原生对象和嵌图。分稿复渲须通过逐行文字、边界与重叠检查。仅允许文字框内不超过整页 1% 的像素发生变化，报告另列完全一致页数。这是本地质量检查，无法证明实际客户已采用、上台效果更好或成交率提升。
