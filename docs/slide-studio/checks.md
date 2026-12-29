# 演示文稿工作台的验证方法

使用独立测试数据库和虚构项目。不要指向客户库、个人浏览器配置或真实销售资料。模型测试只用合成的门店问题。以下命令在仓库根目录运行，测试返还的页数、模型参与页和等待时间受环境影响。

## 功能回归

```sh
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
(
  cd backend
  .venv311/bin/python -B -m pytest -q tests/test_commercial_slides*.py
)
npx vitest run src/components/commercial/slides-editor.test.tsx src/components/commercial/slides-studio.test.tsx src/components/commercial/r20-project.test.tsx src/components/commercial/wave-workspace.test.tsx src/components/commercial/project-workspace.test.tsx
```

| 层次 | 最重要的判据 |
| --- | --- |
| 团队权限 | 无权成员不能读取、导入、生成或导出。项目版本不匹配时拒绝。运算期间撤权后不再交付结果 |
| 内容规划 | 不伪造材料行号。只改标题、只补讲稿、精确替换与调整构图各守其范围。无效模型页不覆盖有效页 |
| 文件处理 | 跳过隐藏页，拒绝非法包和外部关系，不能显示裁剪区域之外的原图。检查中文、手动换行、锁定页、备注、原生文本框和连接线 |
| 主流程 | 资料带入需点选，建议稿可保留或单独采用，导出备注逐次确认，冲突后先复核权限再另存 |
| 编辑器 | 重排、复制、删除确认、锁定、图片大小、预览键盘操作，页面切换不能把迟到的图片写到另一页 |

## 浏览器走查

需要 Node 22、项目依赖、已安装浏览器的 Playwright 和后端虚拟环境。若本地 Playwright 不在依赖目录，设置 `R26_PLAYWRIGHT` 为包含 Playwright 包的绝对路径。运行脚本会在 `output/slide-studio/browser` 生成截图和下载文件。

```sh
node scripts/next_wave/workbench_smoke.mjs --slides
```

脚本在独立工作区构建前端、准备测试数据并登录，搜索 PPTX，打开合成案例，锁定封面，定点修改第二页，比较、采用、撤销和重做。下载工作稿及 PPTX，再分别导入，核对锁定状态、页数、标题与英文界面。检查 Chromium、WebKit 各自的 1440px 和 320px 界面，窄屏启用深色与触摸模拟。

配置受信任的本地模型后，可增加一次 Chromium 桌面试验。脚本会要求实际模型参与，纯规则结果不能通过该断言。仍会在其余主流程中显式关闭模型。

```sh
node scripts/next_wave/workbench_smoke.mjs --slides --local-ollama
```

## 这次观察到的结果

- 两次使用同一份四页合成材料，本机 Qwen 3.5 0.8B 分别参与第 2–4 页、第 2–3 页。封面由规则生成。实际界面会报告哪些页有模型改动，不能因为选中了 AI 就假定全部页面都已改写。
- 另一次高负载下的旧稿试验中，纯版式重排修改第 2–4 页的版式，保留全部文字。单页标题请求未产生可接受的新标题，讲稿请求超时，整稿优化仅第 2 页采用了模型建议。其余按规则处理，锁定的封面保持不变。重复试验不等于独立业务样本。
- 对 8 种会议目的分别使用中英文材料，16 份规则稿共 96 页，经导出、回读后页面内容一致。
- 将 1 份模型参与的初稿和 5 份编辑审阅样稿交给 LibreOffice 无界面转换。共 25 页，按页核对可见字符与 PDF 文字边界，检查实际渲染页面和讲者备注。PDF 是独立验证产物，工作台当前提供 PPTX 和工作稿下载。
- 这些检查不覆盖 Microsoft PowerPoint 或 WPS 原生界面、真实客户母版、商业数据准确性、客户满意度或新人节省的工时。真实文件交付需要操作者在目标设备确认。

[使用说明](README.md) · [起稿与改稿方法](playbook.md)
