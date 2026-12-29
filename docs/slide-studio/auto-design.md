# 让版式跟随业务内容

进入「AI 演示文稿」，输入汇报对象和目的，选择「整套演示」与「自动页数」，把[演练大纲](auto-design-example.txt)原样粘贴进参考材料。第一遍可以关闭文案模型。生成后点第二页，比较输入、推理和输出各自的说明。再切到第五页，确认题数和百分比没有被画在同一根数轴上。

## 一份可复用的写法

每页用 `# ` 和标题开头，空行分页。小标题与内容可用全角竖线分开。下列四类专用版式也接受中文冒号和英文冒号加空格。三行以内按各行处理。四到六行一般将首尾用作导语与结论，中间放两至四项。四行不同的纯数值指标可以直接并列。

| 材料结构 | 自动处理 | 建议复核 |
| --- | --- | --- |
| 输入、推理、输出 | 各用一个可整体移动的原生图标，按原顺序连接 | 缺一个环节或顺序不同就不画这条推理链 |
| 现象、原因、处置 | 分三行对齐，保留每项原文 | 不把猜测写成根因，不把处置写成已批准 |
| 现状、目标或 Before、After | 两栏等宽，标题与正文各自可改 | 目标仍是目标，不推算增幅 |
| 两至四个互异标签和数值 | 保留单位和小数，字号按最宽的值统一 | 同名、过多、含长段限定条件的数值需要普通要点或拆页 |
| 服务台、检索服务、制度库 | 调用已有分层检索图，支持反向列出 | 使用全角竖线，注意原文的顺序 |
| 经办、复核、留存 | 符合既有复核和移交条件时标出人工关口 | 免审、否定和条件例外需按原文复核 |

一个段落最多六行正文、每行最多 140 字、标题最多 96 字。整套自动分段最多 16 页。明确指定页数时，请让它和段落数一致。只有识别到合法大纲才走逐页保留路径，混合大纲中的陌生页保留为普通要点。未分段的长文、超限输入或冲突页数仍走常规编排，请核对未引用提示。不要把 5 项并列指标中的首尾当成结论或小结。

单页模式选择「自动」。手选版式的优先级最高，其次看明确要求、材料结构、可拒识的意图提示和原有关键词。纯文字提示目前只辅助中文单页选型。模型没有把握时退回基础规则。中性请求也可能得到默认的证据版式。整套演示的分段、旧稿美化和已有配图、图表的处理都不需要 BGE。一般版式的提示语不能覆盖已锁定的页面。

## 接入与校验

- 浏览器、CLI、Python SDK、MCP 使用同一个计划服务。整套演示用 `mode=create`、`count=0`，不传 `composition`。单页用 `count=1` 和 `composition=auto`。显式选项仍为 `evidence`、`journey`、`layers`。结构化整套大纲采用本地原文，选择写作模型时只追加讲稿建议。单页主动启用写作模型仍允许模型改写，须复核依据。外部文案服务仍遵循[单独授权规则](providers.md)。
- 按源行保留出处。比对「核对原始要求与材料」中的标题、原文、限定条件和责任，再在「比较版式」看其他方案。已有品牌使用本稿调色板。工作台不需要访问样本磁盘，也不会从任何个人素材目录自动拷贝图片。
- 浏览器与 PowerPoint 使用同一份绘图指令和匹配规则。文字以原生文本框保存。新推理和诊断页的图标由几何图形分组，可在 PowerPoint 中移动与取消组合。导入时读回支持的文本和版式，手工移动后的像素坐标不会在再次生成时原样保存。
- 「逐页复审」仅处理工作台重建的文件，需另装 LibreOffice 与 Poppler。检查碰撞、字符缺失、层级和边缘。讲稿默认不随外发文件导出。建议在演示设备打开文件复核替代字体和讲者备注。
- 个人风格学习、双稿盲评和 MemOS 实验按[既有流程](design-memory.md)独立开启。个人偏好需要真实选择记录。出现次数、几何接近度、模型信心和无碰撞均不能代替用户认可。

## 模型选择

轻量模式内置约 99 KB 的合成训练参数，不增加后台推理依赖。可在受控后端配置 `ANTIFOMO_SLIDES_BGE_DIR`，指定 [BAAI/bge-large-zh](https://huggingface.co/BAAI/bge-large-zh) 快照 `b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8` 的绝对目录，包含分词器、配置和 `model.safetensors`。这是旧版中文大模型的特定快照，不同模型的向量空间不能共用原型。需要 torch、transformers、safetensors，使用本地只读模型，校验权重摘要。未安装或不匹配时回退轻量提示。取消变量并重启后台即可停用。权重和私有文件不随工程分发。

本次新题由十个行业场景各出架构、流程、证据三题。旧规则命中 14/30，默认 18/30，选装 BGE 24/30。另有十条中性输入，两个提示器均放弃判断。基础页面生成仍有默认选项。另一批 36 道合成选型题中，冻结原型命中 34 道，末层前馈投影的秩 1、4、16 低秩更新配合分类头分别为 32–33、33、32–33 道，未部署微调权重。结论限于中文意图分类。未训练或测评图像生成模型的 LoRA。

## 从授权目录重新提取设计统计

离线命令在仓库根目录运行，复用[工作盘与依赖说明](local-learning.md)。下面假设 `LAB` 是新的私有实验目录，`DESIGN` 是批准使用的绝对路径。多个输入目录可以重复传入 `--root`。使用 Python 3.11、后端依赖、Pillow、defusedxml，读取压缩 Blender 文件还需 zstandard。只在可信本地实验环境执行。

```sh
set -eu
umask 077
: "$LAB" "$DESIGN"
test -d "$LAB" && test -d "$DESIGN" || exit 1
mkdir -p "$LAB/tmp"
export TMPDIR="$LAB/tmp" PYTHONDONTWRITEBYTECODE=1
python -m tools.slide_lab.inventory --root "$DESIGN" --out "$LAB/survey" --stage-zips
private="$LAB/survey/private"
python -m tools.slide_lab.techniques --inventory "$private/slides.jsonl" --inventory "$private/zip-slides.jsonl" --out "$LAB/layout"
python -m tools.slide_lab.media_craft "$private/media.jsonl" "$private/zip-media.jsonl" --out "$LAB/media.json"
python -m tools.slide_lab.legacy_design --manifest "$private/legacy.jsonl" --out "$LAB/legacy.json"
python -m tools.slide_lab.craft_profile "$LAB/layout/profile.json" "$LAB/media.json" "$LAB/candidate.py"
python -m tools.slide_lab.intent_holdout --out "$LAB/routing.json"
```

先用 `--inspect-zips` 可以只读目录。使用 `--stage-zips` 时，受限的归档条目会以匿名文件名临时展开。私有清单含原始绝对路径，临时副本仍是私有内容。不要提交、上传或交给推理服务。传统二进制文稿与场景统计只用于观察，不合入几何训练集。旧版 PPT 按有效版本引用统计对象。不执行文稿宏、场景脚本或外部链接。未解析的文件保留在失败数中。

编译仅接受有足够独立样本的数值统计。原生排版从中取栏距、标题与正文字号、数值字号、图示位置。栅格边距保留 40 pt。图标外轮廓尺度参考透明覆盖率，细线参考归一到 24 单位的 SVG 描边，叠层厚度与高光尺寸参考 PSD 可见图层和 GLB 材质。这个映射是经过限幅的工程选择，无法还原原模型的灯光和相机。

维护者应在独立分支比较候选和现有 `backend/app/services/commercial_slides_priors.py`，通过设计评审再替换。用 `python backend/app/services/commercial_slides_scene.py` 重建浏览器指令。在前后端重新跑 PPT 测试并核对明暗主题导出。不要在服务请求内遍历个人目录。重新对照 BGE 和低秩更新可用 `python -m tools.slide_lab.router_bench --weights "$ANTIFOMO_SLIDES_BGE_DIR" --out "$LAB/semantic"`，另需 numpy、scikit-learn。每次实验用新目录。已经用于选型或修订的题只作回归，下一轮应留出新的业务场景。

## 设计参考

[PowerPoint 模板建议](https://support.microsoft.com/en-au/powerpoint/creating-custom-templates-that-work-well-with-designer-in-powerpoint)和[阅读次序](https://support.microsoft.com/en-gb/powerpoint/make-slides-easier-to-read-by-using-the-reading-order-pane)启发了内容角色、对象分组和可编辑性检查。[PPTAgent](https://github.com/icip-cas/PPTAgent/blob/main/skills/pptagent/SKILL.md)与 [PPT Master](https://github.com/hugohe3/ppt-master/blob/main/skills/ppt-master/references/native-shape-authoring.md)提供了生成后渲染复审、优先表达原生几何的思路。图层与材质特征参考 [Photoshop 混合和不透明度](https://helpx.adobe.com/photoshop/desktop/create-manage-layers/apply-layer-effects/set-layer-opacity-and-blending-modes.html)与 [glTF 2.0 材质定义](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)。低秩对照方法可参考 [PEFT LoRA 说明](https://huggingface.co/docs/peft/main/en/conceptual_guides/lora)。这些链接是设计参考。实验数据来自本地执行。
