# 《从招采线索到续约交接》可编辑工程

影片沿着一个商业化团队要回答的三个问题展开。销售怎么判断一条线索值得跟进，售前如何证明响应满足要求，交付和服务如何把承诺接下来。三个岗位的操作来自独立演练空间。影片使用多个合成项目，剪辑按业务顺序组织。

## 找到原始材料

| 材料 | 用途 |
| --- | --- |
| [录屏和截帧](captures/) | 2026-12-03 在 2.126 本地生产构建中录制。三个原始 WebM 分别包含建立采集计划、登记标包验收子项、从项目工单建立成功计划的操作。PNG 是旧稿依据被撤回后的实际页面。成片会放大字段并延长关键状态的停留时间。 |
| [来源与运行记录](provenance.json) | 记录代码提交、界面布局、演练通过的步骤和公开试搜的样本范围。采集统计沿用 12 月 2 日的独立试搜记录，场景里的项目数据为合成数据。 |
| [讲稿](lines.json) 与 [字幕切换时间](cue-breaks.json) | 每章两句。切换点来自分句合成后的实际音频拼接位置，单位为秒。|
| [分章旁白](audio/) | 原始音轨为 FLAC。可直接替换录音，用新的分句时间更新字幕。|
| [排版和剪辑脚本](render.py) | 负责章节次序、裁切、图表、字幕、成片和海报。 [字体及授权](fonts/) 随工程附上。 |

## 重新导出

需要 Python 3.10+、Pillow 和支持 libx264 与 AAC 的 FFmpeg。以下命令在本目录执行。默认使用仓库内的原始录屏和分章音轨，无需模型服务。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install Pillow
python render.py --output ./export
```

输出包括可流式播放的 H.264 MP4、JPEG 海报和 UTF-8 WebVTT 字幕。影片也烧录了同一组字幕。只生成海报可追加 `--poster-only`。

macOS 版成片使用系统安装的冬青黑体简体中文。其他平台可在运行前用 `AF_ZH_FONT` 和 `AF_ZH_BOLD_FONT` 指向合法安装的中文常规、粗体字体文件，用 `AF_ZH_BOLD_INDEX` 指定粗体在 TTC 文件中的索引。更换字体后应重新检查换行和画幅。[西文字体许可](fonts/Montserrat-OFL.txt)

## 更换普通话讲解

本片采用 Kokoro v1.1 中文开源模型的预置合成音色，模型运行在本机。编辑讲稿后，可下载并解压 Kokoro 的多语 1.1 ONNX 发行包，在隔离 Python 环境中安装 `sherpa-onnx==2.0.3`、`soundfile` 和 `numpy`，然后执行下列命令。该步骤会更新本目录的音轨和字幕切换时间。[模型说明](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) · [ONNX 发行包](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2)

```sh
KOKORO_MODEL=/path/to/kokoro-multi-lang-v1_1 python narrate.py
python render.py --output ./export
```

## 导出核验

成片为 80.07 秒、1920 × 1080、30 帧每秒，含 48 kHz 的 AAC 单声道讲解。实际在 Chrome 中定位到第 44 秒后继续播放，并抽帧检查七章界面及字幕。独立重新导出后，海报、影片、字幕的 SHA-256 与交付件完全一致。[编码、播放与语音回读记录](quality.json)

## 解读实测画面

公开来源一章取自深圳市医疗保障局的政府采购栏目。两轮共读取四份不同公告，其中设计咨询进入人工复核，第二轮结束仍有十一个待检查链接。表中使用标题简写，数字描述这次单站、小样本试搜。片中的签发和续约交接属于团队内部业务操作。[采购栏目](https://hsa.sz.gov.cn/xwzx/zfcg/) · [设计咨询询价公告](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html)
