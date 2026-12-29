# 在 macOS 上复核可编辑文稿

本工具把三类证据分开记录。对象能否修改、保存并重开，由 PowerPoint 或 Photoshop 原生应用确认。PPTX 中的组、箭头、虚线数量由保存前后的文件结构确认。标点孤行、无文本层、整页近乎空白等问题单独检查 PDF。只有实际打开对应原生应用并完成往返，才会记录 `native_roundtrip: true`。

## 运行条件

仅限可信的本地产生的合成样稿。工具只接受小于 64 MiB 的输入、最多 60 页的 PPTX，拒绝已知外链、嵌入对象及宏相关部件。包结构预检不能替代恶意文件检测。不要把客户原件或来源不明的文稿交给原生脚本。

在仓库根目录使用装有 Pillow、defusedxml、pyobjc-framework-Cocoa 的 Python。PDF 另需 Poppler 的 `pdftotext`、`pdftoppm`。在无人编辑的时段运行。对应应用应已运行、位于后台且已获得系统自动化许可，PowerPoint 不得正在放映，Photoshop 必须没有打开的文档。

```bash
# OUT 指向可写的本地工作盘，每条命令需要尚不存在的子目录。
python -m tools.slide_lab.native_accept "$DECK" "$OUT/check"
python -m tools.slide_lab.native_accept "$DECK" "$OUT/edit" --execute
python -m tools.slide_lab.native_accept "$DECK" "$OUT/export" --execute --render
python -m tools.slide_lab.native_accept "$PSD" "$OUT/layers" --execute
python -m tools.slide_lab.native_accept "$PDF" "$OUT/pdf" --pdf-pages 10
```

默认只查文件结构和应用环境。加入 `--execute` 后才复制文件并操作副本。PowerPoint 在后台按完整路径和唯一文件名定位副本，在首页第一个非空顶层文本框加测试标记，保存并重新打开，核对文本标记、页数、顶层对象总数和包结构计数。组内箭头统计只能说明数量，无法证明每条箭头的语义和端点关系都正确。原生打开会产生临时窗口，Office 可能保留最近打开记录。工具不发送键鼠输入、不激活或退出应用、不调整偏好设置。

`--render` 另复制一份无测试标记的文稿输出 PDF。新路径可能触发应用的数据访问授权。若发生超时或弹窗，检查对应测试副本，按自己的意愿处理授权。工具不会自动点击、跨文档清理或重复提交。完成后再以新目录重跑。已有 PDF 可直接用 `--pdf-pages` 并填入期望页数。逐行检查只返回问题页码和数量，未标注导出来源的 PDF 无法充当原生渲染证明。

## 排查换行差异

为预先确认过的文本对象追加 `--measure 页码 对象序号`，每次最多 12 个。两个序号都从 1 开始，对应第一页起的原生顶层对象顺序，不能把 XML 内部 ID 直接当作对象序号。限采用连续编号且未调换过顺序的生成稿。下面的三个编号只适用于相应的十页回归样本。

```bash
python -m tools.slide_lab.native_accept "$DECK" "$OUT/wrap" --execute \
  --measure 7 12 --measure 7 17 --measure 7 20
```

`measure` 在修改前读取行数、文本框宽度、文本实际宽高。宽高按 pt 取整。两个版本比较时要固定字体、内容、机器和应用版本。行数下降应同时确认文字完整、无裁剪或遮挡。已知文稿里把 264 pt 文本框扩至 278 pt 后，三个 2 行正文均恢复为 1 行。这一尺寸只对该场景有证据。

## 结果口径

每个目录下的 `native-report.json` 只含文件摘要、应用版本、计数、状态或错误码。原始副本、PDF 和逐页渲染保留在本地，勿随报告发送。若源码尚未获得系统自动化权限，预检返回 `automation_not_granted`。应用缺失、正在使用、状态变化、超时或可疑排版均返回非零退出码。结构检查或 `pdf_only` 不能当作往返成功。

Photoshop 的独立 JSX 仅针对本项目的三层搜索图标。预检通过后尝试在副本中隐藏首层，保存、重开并核对图层显隐。无 Photoshop 主程序时只报告 PSD 尺寸及层结构，保留原生验收缺口。该分支仍需在装有 Photoshop 的机器验证。使用 `python -m pytest -q tools/slide_lab/test_native_accept.py` 只做离线回归，不启动桌面应用。
