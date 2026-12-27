# 候选工作树验证记录

此文保留上一轮基线。最新记录见[后续工程与回归](current.md)。当时验证范围为 2.x 新增流程及 3.0.0 的引用预演，使用合成商机、临时账号与隔离数据库。未修改运行中的团队库，未发布版本或同步远端。以下数字按套件列出，定向重跑不重复计入总量。

[汇总数字与试验范围](checks.json) · [合成案例明细](pilot-v1.json) · [备份恢复演练](reference-restore.md)

## 已检查

| 范围 | 验证方式 | 观察结果 |
| --- | --- | --- |
| 前端 | 按 `scripts/check_commercial_release.py` 的文件选择规则，Vitest 最多 3 个 worker | 163 个测试文件，824 项通过。调整窄屏排版与双语位置文案后另跑映射组件 27 项通过 |
| 静态与构建 | ESLint、TypeScript、Next.js 生产构建 | 检查通过。端到端使用独立工作目录和 `next build --webpack` |
| 独立脚本 | `competitive:monitor:test`、`public_url_guard.test.mjs` | 4 项和 5 项通过 |
| 后端 | 项目筛选器选择 293 个文件，以 4 个独立临时目录运行 | 1,893 项中 1,891 项通过、2 项 PostgreSQL 专项跳过。跳过的 2 项随后单独通过，不重复计数。此轮在来源复核扩展前完成 |
| 3.0.0 后端增量 | 公告、证明、映射、正式响应书与投标核对联测 | 48 项通过，其中 12 项为本次扩展新增。整理测试导入及格式后，重跑引用相关的 22 项通过。与上一行有交叉，未按总和计算 |
| 模型准入判断 | 独立运行 `scripts/next/test_local_screen.py` | 8 项通过，含延迟边界、漏报无改善、单语无改善、新增误报和不完整输出 |
| PostgreSQL | 17.12 本地临时实例，只经进程私有 Unix socket | 空库迁移与旧任务 JSON 保护 2 项通过。空映射表升级至 0053、退至 0052、再升至 0053 已通过。非空数据不可用该方式丢弃 |
| 对照实验 | [16 条中英文保留样本](pilot-v1.json) | 原生规则 15 次正确、4 次误报、11 次漏报。模型未通过增益验收，保持默认关闭 |
| 新界面端到端 | [脚本](../../scripts/next/scenarios.mjs)，Chromium 桌面、WebKit 390 像素触控模拟 | 共 6 个场景通过。个人视图保留条件且不保留搜索词，条款核对各定位 4 条候选，Chromium 隔离写入 5 条标包映射和 1 条公告映射，WebKit 重新登录读到相同数量。两端均核对正式响应簿空状态、中文页码和行号 |
| 工作台巡检 | `scripts/r26/audit.mjs` 使用登录态、不同窗口和主题 | 102 个画面，未记录页面错误或所选 axe 违规。13 个画面有需进一步检查的右缘元素，已在两种引擎核对滚动、可见与键盘可达 |
| 多标签与长页 | 同一项目两标签竞争提交、六个决策岗位、60 条共同行动、80 条标书条款 | 两标签冲突返回 409，连续性 24 项通过。长页覆盖桌面、移动、放大字号，客户关系核对两个直接风险和经采购引荐的法务风险 |

## 分段复验与修复记录

- [多来源映射与复核写入](reference-switch.md)通过单条独立复核的备份、冻结、旧版读取和事件恢复测试。2 条引用、1 次实际受理，修订 2 升至 3，恢复后仍为 3。注入额外映射改动或尝试覆盖已有副本时被拒绝。另以已签发响应书验证映射前后回执相同，真正撤销证明来源后原引用失效。将访问范围缩为仅所有者时，所有者仍能读取，两个场景分别判断。

- 8 个合成角色的 64 次脚本任务全部达到指定状态。客户关系核查从原先两个直接风险扩为两项直接风险和一项依赖风险。两处旧脚本已改为核对期望岗位与返回后的筛选。另一次跨组件回归定位到服务表单回焦竞态，已修复并加入反例。
- 公开界面巡检与流程检查分两次运行。前半段完成桌面、移动、放大字号、权限恢复、合成角色和 102 个场景的巡检。修订角色断言后从长标书准备步骤恢复后半段，使用本次巡检列出的 13 个画面分别做 Chromium 和 WebKit 边界检查，未用历史通过数替代。补跑流程含 84 个关系和键盘断言、18 个视觉场景、12 个列表与待办路径、12 个移动状态。
- 运行中途一次全量后端测试用到了旧进程中的配置类，新增字段尚不可见。停止修改后端业务代码并重启全套后端测试，最终 0 失败。对变动 Python 文件补做 Ruff，新增文件通过。四个原文件与基线同样存在 15 条历史提示，集中在导入排序、模型注册和旧异常处理。
- [恢复演练](reference-restore.md)在第 80 条后制作隔离备份，重放首批仍为 80 条，续跑变为 81 条。故障副本中 1 条摘要不一致被识别，重复提交未覆盖。只验证 SQLite 临时库。

## 复现

前端使用 Node 22，后端使用 Python 3.11。以下均在项目根目录执行，需具备项目依赖。浏览器脚本需本地 Chrome、Playwright 与配套 WebKit、Puppeteer Core、axe-core，参见 [R32 环境](../r32/README.md)。

```sh
backend/.venv311/bin/python scripts/next/roadmap.py
WECHAT_AGENT_AUTO_START=false COMMERCIAL_CHECK_OUTPUT=output/next/regression.json npm run check:commercial
backend/.venv311/bin/python scripts/r26/run.py --next
backend/.venv311/bin/python scripts/r26/run.py --r32
backend/.venv311/bin/python scripts/check_local_clauses.py --pilot
backend/.venv311/bin/python -m pytest -q scripts/next/test_local_screen.py
backend/.venv311/bin/python -I -B scripts/next/rehearse_reference_restore.py
backend/.venv311/bin/python -I -B scripts/next/rehearse_bound_review.py
```

先创建 `output/next` 或先运行路线图脚本。核查时保留了前端和后端分开执行的结果。浏览器更换测试账户、证据、联系方式时应继续使用隔离库。未运行微信公众号、桌面采集或主动对外发送。未启用生产迁移或定时任务。

## 尚不能从这些结果推出的结论

- WebKit 的触屏模拟无法验证实体触屏、真实 Safari、VoiceOver 逐句朗读或系统最大动态字号。上轮入口朗读反馈仅覆盖当时的版本和入口。
- 未测真人学习耗时、客户转化率、付费竞品同题任务成绩。当前数字不能当作 ROI。
- 合同引文主题识别存在漏项。模型建议不具备批准、签发、付款判断或对外发送权限。
- 3.0.0 映射限当前项目下有权读取的来源。单次独立复核只在 SQLite 副本执行。全空间历史迁移、正式契约切换、多事件并发恢复和生产回退仍待完成。
