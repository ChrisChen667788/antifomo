# 图标、文字与位置的离线复核

用四枚[业务图标](field-icons.md)做小范围试验。模型分别读取图像和短标题，再与作者指定的图标核对。它只给复核提示，不会改稿、保存用户输入或切换线上服务。可以用同一张图配两句标题，检查视觉判断是否受到预设标签干扰。

## 怎样使用

需要本机已有的 DINOv2 /14 safetensors 目录和四张可信的透明 PNG。BGE 为可选项，沿用仓库中文路由器校验的本地 BGE 权重。设置 `PYTHONPATH="$PWD/backend:$PWD"`，从仓库根目录运行。每批复用一个实例。

```python
from tools.slide_lab.scene_vision import SceneVision

review = SceneVision(dino_dir, icons_dir, bge_dir=bge_dir)
check = review.inspect_page(
    page_png_bytes,
    expected="gate",
    text="谁有权查看原始数据",
    canvas=(960, 540),
    icon_box=(792, 10, 134, 134),
    text_boxes=[(44, 64, 716, 45)],
    caption_index=0,
)
```

坐标为页面左上角起算的横坐标、纵坐标、宽和高。图片框应来自实际页面。传入图标原件或独立截图时用 `inspect`，可以省略位置参数。文字框只传需要避让的区域。若指定 `caption_index`，它表示配对文字在 `text_boxes` 的零起始索引。完整页面截图须与画布等比例，图片框应落在画布内。检查越界时要给原始图标与真实位置，单凭已裁掉边缘的截图无法复原。

- **图形**　冻结 DINOv2，把图标与芯片、耳麦、钥匙、档案盒各一张参考图比较。最高余弦相似度低于 0.75 或前两名差距小于 0.10 时返回 `observed=null`。分数未校准为概率。相似度与作者选择的 `expected` 无关。
- **隐喻**　中文短句与每类三个业务短语的 BGE 均值向量比较，最低相似度 0.84，最低间隔 0.035。模型拒识时，最多 64 字的短标题可由单一明确词组补充，前提是最高候选同类或间隔不足 0.035，来源记作 `phrases_on_abstention`。多类词组、部分否定表达和明显分歧交人工判断。省略 BGE 时只用词组。这里没有 OCR，标题需由调用方另行提供。长文本、多义句、跨页论证与因果链仍需人工判断。
- **空间**　把不透明主体采样点投到画布上，测量主体与文字框并集的交叠、越界比例及最近文字距离。比指定标题近超过画布高度 2.5% 的其他文字会触发归属复核。透明留白不会直接算成遮挡。对于扁平截图，用四角插值估计平滑背景。复杂底图、不可见文字、细小物件或被遮挡的图标仍要看原页。
- **质感**　去掉轮廓边缘后，观察亮度跨度和 RGB 每通道按 4 级一档量化后最常见六种颜色的占比。颜色过度集中或明暗变化过弱提示平涂。与同类参考图比较蓝红通道差，明显偏离时提示色调变化。相同尺寸的透明复渲可用 `compare_finish(before, after)` 成对测量，轮廓交并比低于 0.985 时拒绝比较。请另核实视角、光源与几何一致。无法据此从单图反算粗糙度、金属度或用户偏好。

`wrong_icon`、`text_icon_mismatch`、`text_overlap`、`clipped` 会标为 `conflict`。其他提示标为 `review`，无已触发提示时为 `pass`。没提供文本或空间信息的维度没有验过。模型的结果不能代替 Office 版面校验或人工审稿。

## 复现

以 Python 3.11、Pillow、NumPy、Torch、Transformers 与后台 Blender 5.3 运行。变量指向已有的本机目录或文件。工作目录应单独新建，复现会在其中写入原始渲染与日志。原始 Blender PNG 可有路径元数据，只分享复核目录内的重建 PNG 和合成数据报告。

```bash
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/backend:$PWD"
mkdir -p "$WORK/tmp"
export TMPDIR="$WORK/tmp"
HOME="$WORK/tmp" "$BLENDER" -b --factory-startup --disable-autoexec \
  --python-exit-code 3 --python tools/slide_lab/scene_vision_blender.py \
  -- "$WORK/dataset" > "$WORK/render.log" 2>&1
python -m tools.slide_lab.scene_vision_trial --data "$WORK/dataset" \
  --icons "$ICONS" --dino "$DINO" --bge "$BGE" --font "$FONT" --out "$WORK/review"
python -m pytest -q -p no:cacheprovider tools/slide_lab/test_scene_vision.py
```

`views.png` 展示原始图库及留出渲染，`report.json` 保留模型文件摘要、图像预乘 RGBA 摘要、基线、各例诊断以及失败项。图像指标只计算 28 张留出图，另有四张图库原图、六张校准图和四张无光照校准图。运行器检查跨集合精确像素重复。同一造型的视角、颜色和表面变化具有相关性，不能当作独立产品或不同行业的样本。

## 本次小样本结果

| 检查 | 结果 | 如何解读 |
| --- | --- | --- |
| 图标身份 | DINOv2 命中 24/24，白底 128 px 像素均方差最近邻命中 22/24 | 20 张为同模型换视角、颜色或表面，另 4 张重写造型。像素基线在独立重建和暖色芯片上误判 |
| 类外物件 | 显示器、盘组、瓶子、礼盒均拒识 | 仅验证这四个同风格干扰项 |
| 新短标题 | 词组与 BGE 单路各命中 9/16，合并命中 12/16，4 条拒识，无错判 | 另有 6 条中性、多义或否定句均拒识。单路 BGE 也沿用前置的多义、否定筛查 |
| 反事实回归 | 换错图标、换错标题、文字重叠、配对标题距离异常、主体越界各提示 4/4，8 张明暗底对照无提示 | 前两项用页面截图，后三项用源图与指定坐标。各组反复使用同四个物件，数量不能相加成独立样本量 |
| 表面变化 | 无光照平涂 4/4 提示，暖色哑光 4/4 提示偏色 | 同色哑光与同视角原件配对时，亮度相差至少 12 级的主体像素占 26.94% 至 71.61%。四组自比较均为零，四组不同视角均未通过轮廓检查 |

初次尝试用 BGE 判断业务含义时，第一批短标题仅命中 11/16，四条授权标题都未指派。补入明确短词组后，同一批复跑命中 13/16。这批文字连同换标题测试只算回归。表内新短标题结果来自 `text_holdout`，与初测分开报告。四条拒识涉及加速卡数量、单卡生成速度、维修人员致电车主、成员读取范围。遇到类似标题时，人工复核需要结合正文确认业务动作以及图标在页面中的用途。
