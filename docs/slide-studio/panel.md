# 从真实选稿到个人设计建议

个人校准是本地演示文稿工具的可选能力。网页预览与 PPTX 导出共用图形规则。批量盲选、图记忆试验和候选整稿复核使用离线命令行。默认部署无需权重、外部推理账户或 MemOS。个性化只参与合格稿的近分排序，不能自动批准、签发或覆盖客户原件。

## 怎样取得可信的选择

1. 使用同一份正文、同页码和同一汇报场景制作两稿。光影实验固定材质和相机，镜框实验只修改五个物件的粗糙度。构图类允许图标和位置一起变化，不能把整页选择归因给单个元素。
2. 打开生成目录里的 index.html。按 1 或 2 选择更想采用的一稿，按 3 表示都可以，按 4 跳过。可以在选前标记原因，使用方向键、放大比较、撤销和撤回。导出时才确认。换浏览器时，用导出文件恢复。浏览器禁用本地存储时请及时导出。在共享设备上结束后清除这一批暂存。
3. 导出后由操作者在私有目录明示确认。缺答不覆盖已有答案，只有显式撤回、跳过或平局才会移除对应训练选择。再导入相同文件不计新票。同题同修订号出现不同选择会报冲突。重新加载最新存档，修订后再导出。中途断电时先重放已校验的待处理清单，评估遇到未结束的写入会停止。
4. 不用页面浏览次数、素材数量、自动打分、未被选中的草稿或测试脚本代替本人选择。不把单次 A/B 结果当成已使用的商业定稿。改判、原因、动作、采用文件和撤回分别记录。

## 生成和导入

从仓库根目录运行，使用 Python 3.11、后端环境、NumPy、Pillow、scikit-learn 及支持 PPTX 的 LibreOffice 和 Poppler。需要重新生成三维素材时才用 Blender 5.3 和 psd-tools。设置 WORK 为受控的本地工作目录，LAYER 为包含 sapphire.png 和 porcelain.png 的素材目录。每个操作员使用独立系统账户和存储目录。下列使用虚构代号。

~~~sh
umask 077
export PYTHONPATH="$PWD/backend:$PWD"
mkdir -p "$WORK/private" "$WORK/tmp"
export TMPDIR="$WORK/tmp"
python -m tools.slide_lab.panel_render "$WORK/proofs" "$LAYER"
python -m tools.slide_lab.panel build "$WORK/proofs" "$WORK/bench" "$WORK/private/session.json"

# RECEIPT 指向本人导出的文件
python -m tools.slide_lab.panel accept "$RECEIPT" "$WORK/private" "$WORK/bench" \
  "$WORK/private/session.json" --owner me --space trial --confirmed

python -m tools.slide_lab.panel_eval "$WORK/private/session.json" "$WORK/bench" \
  "$WORK/private" --owner me --space trial
~~~

公开分发盲选页时只复制 bench 目录。原稿、映射表、导出文件、特征缓存和账本不应进入公开目录。文件摘要可检测内容变化，不能认证操作者身份。模板或引擎换代后使用全新 proofs 目录和会话，旧选票只对应旧图片，不得重绑。旧的盲选页也不得重新随机排序后再恢复原存档。

## 如何解释结果

- 题库由 6 个行业、12 个虚构项目和 20 类问题生成。每个行业有两个项目。每 20 题轮换题型，每 10 题为一批，左右位置全局均衡。不是 240 个独立客户项目。题型与受众存在关联，换行业、换受众的因果效果需另做同内容交叉试验。
- 采集前按固定项目和题型划分。全量 240 题中最多用 128 题训练，64 题只留出项目、32 题只留出题型、16 题两者都留出。两份能源项目都留作检验。平局、跳过、撤回、空缺都不参与分母，报告会分别给出实际数量。
- 比较 17 项渲染指标与可选 DINOv2-base 冻结特征。后者给评估命令加 --weights 本地权重目录 和 --cache 私有缓存目录。使用可信的本地 safetensors 权重。训练线性配对排序器，正反样本成对输入，无位置截距。额外对照仅在训练集构造行业和受众交互项。命中数、弃权数和位置基线均看留出题。边际分值不能解释为满意概率。
- 工作台可用 [选稿台说明](choiceboard.md) 的 context.json，在同一操作者与试验空间下，为新的虚构项目运行下方命令。只读仍然有效且属于指定合成题库的训练事件，按需重建 17 维排序权重。已有项目反馈优先，单页主题为 null 时不加分。禁用跨项目读取时仍可独立使用虚构题库。此模式不能同时指定 --cross-project。撤回后重新导入、重新生成，旧导出稿不会自行变更。

~~~sh
python -m tools.slide_lab.studio_loop "$WORK/deck.json" "$WORK/out-new" \
  --private "$WORK/private" --context "$WORK/context.json" \
  --panel-key "$WORK/private/session.json"
~~~

## 把改稿理由和采用结果连起来

用户解释一组稿件时可追加一次组级说明，只引用训练区中与之吻合的有效事件。说明不折算为新选票。以下仅演示参数，必须根据本人实际表达填写。镜框试验支持 satin、polish、defer 和 reject 四种结论，后两种不记为采用。没有确认时仅运行查询。

~~~sh
python -m tools.slide_lab.layers "$WORK/rig-work" "$WORK/lighting" --lighting --blender "$BLENDER"
python -m tools.slide_lab.layers "$WORK/rim-work" "$WORK/rims" --rims --blender "$BLENDER"

# 确认理由后填写 FINISH 和 REASON
python -m tools.slide_lab.panel_notes "$WORK/private/session.json" "$WORK/private" \
  --owner me --space trial --finish "$FINISH" --reason "$REASON" --confirmed
# 确认最终采用或退回后填写 OUTCOME
python -m tools.slide_lab.panel_notes "$WORK/private/session.json" "$WORK/private" \
  --owner me --space trial --study "$WORK/rims" --outcome "$OUTCOME" --confirmed
# 查看当前可用说明
python -m tools.slide_lab.panel_notes "$WORK/private/session.json" "$WORK/private" --owner me --space trial
~~~

镜框对照固定色值、视角、种子和灯组，独立复制着色器后只调整外圈、内圈、面框、银边和底座饰边。结果与两张 PNG 的摘要绑定。引用的原票撤回或改判后，组级说明失效。主动清除组级说明可在查询命令后加 --erase --confirmed，不影响原投票。原票和定稿文件的备份需要分别管理。

[可编辑架构图与图标](blueprint.md) · [设计经验图与作用范围](design-graph.md) · [原生办公软件验收](native-acceptance.md)
