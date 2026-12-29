# 从同题选稿到可撤销的个人偏好

## 工作台能做什么

在演示文稿编辑器的正文面板，证据页可切换「按内容排版」和「左图右文」。前者适合有明确关系的数据、诊断或前后对照，后者适合需要稳定视觉重心的说明页。切换只改呈现。显式选项随工作台 PPTX 标记保存，外部工具若清除该标记，重新导入时需要再选一次。

四个短标题「接入层、编排层、模型层、数据层」按顺序各写一行，用「｜」隔开说明。可以在四行外再加一行导语和一行结论。系统画四个独立的原生形状组，不推断调用方向。职责、数据和权限边界仍需作者逐项提供。

工单复验请给出前三个步骤和独立的退回条件。仅在退回目标明确指向首步时显示返回标识。缺少去向、带否定词或条件出现在另一句时保留单列。切换「步骤清单」可以在较长说明时优先阅读正文。捕获依赖中英文短标签，不能覆盖所有自然语言。三个同年日期乱序时保留各自的事件和原日期，不能从视觉位置推测截止日。意见、规定、条件和完成状态不可混用。

## 在私有目录做候选比较

本地命令需要仓库后端环境、Python 3.11、NumPy、Pillow、LibreOffice、Poppler 与对应字体。POSIX 下使用文件锁。临时文件和输出应指向已挂载、具备私有访问权限的目录。不要把用户稿、私有权重、导出选择和客户素材放进仓库。目录代码只用作分类，不能替代登录和访问控制。

下文从仓库根目录运行。变量 WORK 指向明确指定的本地工作目录，PY 指向后端环境的 Python。deck.json 为演示文稿对象，有 title、theme、slides、warnings 字段，形状参见后端 Deck 类型。使用 PPTX 时先经工作台导入或使用本地导入函数。不要将外部原始 Office 二进制直接交给无头进程。

```sh
umask 077
test -d "$WORK" || exit 1
mkdir -p "$WORK/tmp" "$WORK/personal"
export TMPDIR="$WORK/tmp" PYTHONPATH="$PWD/backend:$PWD"
"$PY" -m tools.slide_lab.studio_loop "$WORK/deck.json" "$WORK/run-01"
```

打开 run-01/review.html，逐页比较。导出的 candidate.pptx 是建议稿，trace.json 记录同题图、选中序号、淘汰原因、视觉意见与返工路径。候选页包含客户文字，应按原材料同样保护。预览只在本地读取相邻 proofs 目录，移动时保留整个目录。关闭页面不写入任何偏好。

- 对可改页生成原稿、图文版和简版等不同组合，遇到特定语义再生成对应结构。锁定页、已配图页和图表页保留。文稿顺序、正文、备注、品牌和业务数据保持原样。
- 先检查阻断项、文本重叠、实际布局降级、空白和已知业务关系冲突。内容约束优先。所有方案都不合格时暂停导出，保留已渲染证据。人工改文后使用新输出目录。
- 版面分来自 Office 诊断和渲染图局部特征，权重分别为 55% 与 45%。语义命中轻微加分。只让距最佳不超过 4 分的合格稿参与用户偏好排序。偏好以合格组中位数为参照，最多改变 2 分。视觉换序一致时再加至多 0.65 分。差距低于 0.35 分优先保留合格原稿。以上是可审查的工程参数，未校准为满意概率。
- 整稿按相邻三页的构图和密度选择改动较少的组合。首尾页、锁定页、特定语义图和已有明确复审结果的页保持不变。只有差距在 1 分以内、无标记问题且符合目标语义的图解可替换。重组后再实渲并回读整份 PPTX，失败不交付为通过稿。

## 记录选择和改判

使用独立的 context.json 指明此次受众及每页主题。客户代号和项目代号使用无业务含义的短标识。以下示例对应两页。允许的主题和受众见 tools/slide_lab/personal.py。某页不参与个性化时，对应 cue 写 null。

```json
{
  "scope": {"owner":"u01","space":"s01","project":"p01","client":"c01","industry":"retail","audience":"review"},
  "cues": ["architecture", "service"]
}
```

选定一张采用稿和另一张淘汰稿，勾选原因和主要改动。在选稿台明确确认，导出单页选择。仅在本人确认后导入。示例中的 choice-2.json 指本批导出的文件，family 应保持为同一内容家族代号，同页不同主题色也使用相同代号。

```sh
"$PY" -m tools.slide_lab.choiceboard "$WORK/run-01" \
  --receipt "$WORK/choice-2.json" --context "$WORK/context.json" \
  --private "$WORK/personal" --family case02 --confirm-personal-choice
"$PY" -m tools.slide_lab.studio_loop "$WORK/deck.json" "$WORK/run-02" \
  --private "$WORK/personal" --context "$WORK/context.json"
```

修改之前的选择时，添加 --supersedes 和上次返回的事件编号。外部改稿可以使用 decision vote，以 --selected、--rejected、--final 分别指定本人确认的入选稿、淘汰稿和实际交付稿渲染图。终稿与淘汰稿相同时应显式改判。不要推测未填写的理由。自动返工历史在 trace.json 中，未获用户采用的自动输出不得充当正样本。

```sh
"$PY" -m tools.slide_lab.decision report "$WORK/personal" \
  --owner u01 --space s01 --project p01 --client c01 --industry retail --audience review
```

将 report 替换为 withdraw 并追加 --id 和事件编号可撤回，返回撤回事件编号。erase 和当前编号删除完整改判链。外部备份、已导出稿件、评审文件需另行管理。排序每次从有效记录重新拟合，不依赖常驻模型。时间回放仍服从当前撤权。写入时和查询时均明确 --cross-project 才允许跨项目复用，且客户、组织空间、用户、行业和受众必须完全一致。不同客户只比较脱敏的总体评测，不直接套用个人记录。

模型采用成对逻辑排序，输入来自色彩、构图重心、图面占比、边距与纹理等 17 个信号。同题归一，按 180 天半衰期降低旧记录权重。理由是供人复查的标签，不能证明某一特征是用户取舍的原因。按主题和共用渲染页分组留出。缺少第二个独立项目时不声称跨项目泛化。按项目切分可调用 judge_dino.holdout_margins，并传入项目分组。真实投票、受控损伤和模拟票应使用独立目录。

## 可选视觉、记忆和材质实验

- 本地视觉模型仅在传入 --local-llama-port、--model 与一个或多个 --review-page 后参与指定页复审。使用可信的回环服务，先验证其不会向外转发。模型只看合格稿中前两张的渲染图，正反换序，失败或选择相互冲突时弃权。DINOv2 作为独立冻结编码器对照，使用本地 safetensors、PyTorch、Transformers 和 scikit-learn。诊断用权重与个人排序分开训练。
- 从本地合成记录评测新增、改判、撤销和召回，运行 `python -m tools.slide_lab.evolution --output "$WORK/memory-01"`。额外验证开源 MemOS 时，设置 AF_TRIAL_MEMOS_SRC 和必要的 AF_SLIDE_MEMOS_DEPS，添加 --memos、--bge 和 --ollama-models，换一个空输出路径。--structured 另跑一组字段约束对照。实验固定使用合成数据，覆盖单轮提炼和本地记忆重载，未接入生产个人记忆服务。
- 材质试验安装 psd-tools[composite] 1.29，执行 `python -m tools.slide_lab.layers "$WORK/geometry" "$WORK/materials" --blender "$BLENDER"`。用 Blender 5.3 后台生成原创场景和三层像素 PSD。玻璃边缘属于近似合成，改变灯光或遮挡时需重渲染。
- 冻结题目的版式选择与视觉评审分开。使用 `python -m tools.slide_lab.contest "$ANSWERS"` 离线重算，再用 `python -m tools.slide_lab.contest_render "$ANSWERS" "$DEST"` 复验。只有明确使用 --live 和已注册的 --provider 时才会对合成题发起付费请求。静态参考一致数、Office 诊断和匿名用户票分别报告。保留未推断、未通过和弃权数。
