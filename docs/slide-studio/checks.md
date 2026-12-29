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

## 远程模型与 Agent 验证

先见[模型设置](providers.md)和[Agent 接入](../../tools/slide_agent/README.md)。远端实测必须单独发起，常规测试不需要真实的模型密钥。除本页前面的回归命令外，在仓库根目录用已经装有可选 MCP 依赖的 Python 3.11 环境运行以下检查。

```sh
python3 -B -m unittest tools.slide_agent.test_client -v
npx vitest run src/lib/api/commercial-slides.test.ts src/lib/api/commercial.test.ts src/lib/api/commercial-business.test.ts
```

| 试验 | 结果与复核方法 |
| --- | --- |
| MiniMax M4 合成试用 | SDK 试点 5/5 页和交付 3/4 页，CLI 首访 4/4 页和续约 3/4 页，MCP 投标 3/4 页。分子是首轮实际采用模型改动的页数 |
| 补写未采用页 | 针对投标第 1 页、交付与续约第 3 页，先补足事实，再单页改写。逐项断言其余页一致。三页主要补充讲稿，不能算作模型独立写成 21 页 |
| 文件 | 五份合成稿编审后另加可编辑封面图形。21 页重新导入，比较标题、正文、备注、出处、版式。LibreOffice 转 PDF 后核对页数、文字和边界。自定义图形不在工作台往返保真范围内 |
| 浏览器 | Chromium 1440 宽，托管配置，检测前与未同意时不能生成。确认一次后生成 5 页，导出、回读并复查备注。WebKit 320 宽触屏模拟，从模型服务切回本地，改一页、撤销、重做、导出与回读，无外部推理。两组共 10 个截图状态无横向溢出 |
| Agent | 官方 MCP Python 客户端经 stdio 枚举 7 个工具，实际调用状态、生成、单页检查与导出。额外使用回环替身测试文件约束、错误脱敏、冲突与显式外发许可。未逐一安装或测试各厂商 Agent 宿主 |
| 断盘运行 | 阻断 /Volumes 读写和网络，导入本地模块，使用规则创建 5 页，导出并重新读入。验证范围限该路径，不包含整机物理拔盘和任意第三方插件 |

本轮专项覆盖后端 127 项、前端 57 项和 Agent 6 项。截图、模型试用和文件回读不叠加为统计样本。合成稿不代表客户验收、模型准确率或真实团队生产力。常规回归未启动桌面微信。
