# 在本地学习演示文稿风格

适用于有明确使用权限的模板库。已拥有风格文件时，不用重新训练。进入「AI 演示文稿 → 设计与复审 → 导入本地风格」，选择 `style.json`。导入仅调整本次编辑中「实测选版」的排序。若还想套用颜色，在「预览配色」中确认后应用到全稿。已有品牌或存在锁定页时保留原样。

**如何退回**。清除本地风格会停用本次排序调整。已确认应用的颜色和字体随稿件保存，另用撤销或移除品牌恢复。源模板不进入工作稿。编辑器仅接受至多 16 KiB、严格字段和数值范围的配置。个人样本驱动的字号微调与定制图标仍由离线 compare 导出。[自动选版](auto-design.md)内置的推理和诊断图标支持在线预览与原生导出，工作稿保存页面内容和版式。请保留生成的 PPTX，重新从 JSON 导出会重建图形与字号。

## 在工作盘上训练

在仓库根目录，使用安装了 backend/requirements.txt 依赖的 Python 3.11+ 和 POSIX 环境。以下示例用 shell 变量指定目录。请先确认 WORK_DISK 指向已挂载的卷，TEMPLATES 指向已授权的 PPT 模板目录，ARTWORK 指向可用的素材目录。不要把目录选成个人主目录、系统卷、聊天记录或照片库。目录有交叠时按内容摘要去重。

```sh
test -d "${WORK_DISK:?}" || exit 1
umask 077
LAB="$WORK_DISK/slide-lab"
mkdir -p "$LAB/features" "$LAB/tmp"
export TMPDIR="$LAB/tmp" XDG_CACHE_HOME="$LAB/tmp/cache" PYTHONDONTWRITEBYTECODE=1
python -m tools.slide_lab scan --work "$LAB/features" --group pages --root "${TEMPLATES:?}"
python -m tools.slide_lab scan --work "$LAB/features" --group assets --root "${ARTWORK:?}"
python -m tools.slide_lab train --work "$LAB/features" --out "$LAB/run-01" --rounds 8
```

- 多个来源重复指定 `--root`。每次 scan 是该组的完整清点，缺失的原文件不继续参与。相同内容复用特征，解析器升级后追加 `--refresh`。每轮使用新的输出目录。保留外盘的特征库、回执与上一轮模型。中断时保留上次完成的目录。训练不需要联网或模型密钥。
- 读取 PPTX/POTX 可见物理页的布局、可见字数、色值及显式字号，忽略隐藏页、讲者备注和外链。标题文本只在内存用于弱标注。旧 PPT、Keynote、加密、超限或损坏档案无法直接参与。母版没有展开的字号记为缺失。相同页面结构较多的稿件近似归为一组，无法证明识别了所有模板变体。
- 素材包括 PNG、JPEG、WebP、SVG、PSD、GLB、OBJ、STL 和部分文本 FBX。PSD 采合成图，不拆原始图层。GLB 可读局部几何范围、内嵌材质和主色，不会执行脚本、加载外部纹理或渲染任意 3D 场景。没有像素、几何或颜色的文件不能算进相应模型。BLEND、外链 glTF、二进制 FBX 等需要先在可信软件中导出到独立目录。
- 特征库记录每文件摘要、页号及数值，仍属私有。不要上传 `features/`、`seen.json` 或样稿预览。分享前核对数据权属。可单独传递的最小配置为 `style.json`，含格式标志、文稿数、页数、参与配色的素材数、强调色与 3×5 个排序调整值。选用的颜色和字体会随稿件到自己的工作台后端。

## 模型和迭代边界

- 至少六组可区分的模板，且训练、验证和验收部分都需要可标注页面。特征近似的文稿按组划分，避免整份文稿随机拆页。若先做过试跑，加入足够多的新模板后，可用 `--exclude-from-test "$LAB/run-01/seen.json"` 将已接触过的组移出最终验收。没有新增组时不要宣称得到新的独立验证。
- 按字数分三段，最多 100、101–200、201 及以上。训练端按可提取的全页文字计，编辑端按正文估算，临界页面可有差异。每页按该稿可用样本数的平方根倒数加权。最多八轮平滑强度，用验证损失选出量化后的参数。只有在验收部分的加权对数损失降低且首选命中率不退步时，才开启模型偏置。列依次是要点、对比、证据、流程、分层，取值 −8 到 8。用户指定受众和实际版面安全仍优先。
- 标题和正文各自按文字量与版式做稳健回归，以训练中位数为基线。验收平均绝对误差改善超过 0.01 磅才启用。每次调整至多 2 磅。投影用分项说明不降字号，检索图左侧标签均不超过四个字符时将多余宽度让给说明。未测到字号的页面不参与字号拟合。弱标签和字体误差只能衡量对模板的拟合，不能证明阅读或销售效果。
- 颜色按模板、图标、图片、PSD 与 3D 各自归一化后，在色相圆上分四组，最多迭代 24 次。限制白底对比度。没有足够样本时使用可读的默认色。导入新的配色前可先用 metrics.json 里的色板复制多个独立配置比较。图标可见覆盖率和模型局部宽高比只用于限定图标大小和偏移。支持三行互异的接收、退回、责任、制度、核查及门店类标签，语义不充分时保留原设计。
- metrics.json 的 enabled 是各模型是否通过本轮准入。结果通过验收集决定是否启用，该批数据没有同时提供独立的上线后评估。验收失败时不为凑轮次继续调同一批样本。

## 同题试稿与复选

使用工作台导出的文稿对象 JSON，顶层含 title、theme、slides、warnings。Agent 导出如果还有外层项目字段，仅取 deck 对象。compare 依赖 LibreOffice Impress 和 Poppler，详见 [服务器配置](visual-design.md)。已有品牌的稿件沿用原配色与字号。请在沙箱工作区用合成题先跑一遍。

```sh
python -m tools.slide_lab compare --input "$LAB/source.json" --fit "$LAB/run-01" --out "$LAB/review-01" --use-palette
```

去掉 `--use-palette` 保留原色。每个候选按原始页序实际渲染，保留文案、来源与备注，不把备注交给预览工具。改排出现缺字、越界、疑似重叠、新风险或诊断分退步时保留原排版，合并稿再次出现风险时整稿回滚。检查 trial.json 中的 rollback、fonts、trials、selected，并在目标办公软件复核。before.pptx 是从输入 JSON 重建的对照，after.pptx 是候选成品。业务文件和渲染预览均应私有保存。

有两种以上可用版式的页面会生成离线 review.html。打开后比较同文案、同主题的真实渲染。导出更新后的风格 JSON 可直接回到本工作台。或将导出的反馈文件放到工作目录，另开一轮拟合。

```sh
python -m tools.slide_lab train --work "$LAB/features" --out "$LAB/run-02" --feedback "$LAB/feedback.json"
python -m tools.slide_lab compare --input "$LAB/source.json" --fit "$LAB/run-02" --out "$LAB/review-02" --use-palette
```

反馈只含 bin、winner 和 loser。相同批次按字数段和版式累计净票，增减幅度限制为 3。平局与跳过不产生票。每次 train 从特征重新拟合，若要保留历史反馈，应合并不重复的选择再传入；重复拟合同一批反馈不会持续加分。不要将网页已加权的风格再与同一批反馈叠加。没有反馈也能正常工作。程序不运行后台监听或定时任务。

项目内可复用 [Anti-FOMO Slide Lab Skill](../../.agents/skills/anti-fomo-slide-lab/SKILL.md)。离线模块不训练或修改第三方生成式模型的权重。

## 审核与可选记忆

[设计样本复核、个人排序与开源 MemOS 对照](design-memory.md) 说明如何逐页确认、按岗位和场景保留偏好、核验撤回，以及在实际渲染后拦截版面风险。
