# 3.0.0-rc.11 核验记录

本轮先同步上轮候选，再在本地增加项目核对能力。[逐项验收表](matrix.md)保留原版本号、原始验收要求、实现、复测文件与剩余工作。历史开发编号、项目版本和契约版本分别管理。没有批量创建标签。

## 本次候选的最终应用快照

[查看精简回执](rc11-checks.json) · [工作台与独立操作台图集](../media/rc11/gallery.md)

2026-12-28 在应用提交 `fbb5859` 重新运行统一商业回归。开始和结束时受检查的 2,462 份文件摘要一致。1,079 项前端和 2,348 项后端通过，另 4 项在专用环境通过。首次构建扫描到测试输出目录里的外部插件源码，已在应用的 TypeScript 配置中排除临时产物后重跑。这些数字仅适用于对应的应用代码，后续文档与媒体另行核对。

从源码包还原后，12 个独立 PostgreSQL 数据库场景全部通过。另启动四个独立应用，在本机回环端口核对 43 次 HTTP 响应，包括正确拒绝旧引用、缺少身份和撤权后的访问。主服务没有整体切换至独立应用的接口。

还原后首次浏览器回归有 27 个场景通过，WebKit 桌面商机复核出现一次超时。另一份独立还原副本的完整 28 场景重跑通过，单独连续复测该路径 5 次通过。未确定首次超时原因。未测试实体移动设备。

## 上轮分发基线

GitHub main 为 `224a9d1`，对应[三项 CI 作业](https://github.com/ChrisChen667788/antifomo/actions/runs/52156038545)通过。ModelScope master 和 main 为 `9d8ae2a`。两个平台为 3.0.0-rc.10，ModelScope 有 22 项平台文档及素材路径适配，核对程序没有发现超范围差异。2026-12-28 10:40（北京时间）独立回读发现 AtomGit 仍为 03a1962，落后于 GitHub。2026-12-29 本轮推送前再次回读，镜像已追平上一轮的 `224a9d1`。如需核对当前分发，在 GitHub 来源的本地工作树运行以下命令，需有 ModelScope 对照提交对象，目标文件需不存在。

```sh
backend/.venv311/bin/python -B scripts/next_wave/verify_distribution.py "$(git rev-parse HEAD)" --output distribution.json
```

## 隔离测试

测试沿用仓库商业回归的文件选择和命令。先分开运行前端与后端，随后在固定提交上重跑统一回归。分别核对开始和结束时的源文件摘要。后端选择全部非微信测试，四个分组用各自临时库；前端包含 ESLint、Vitest、监测逻辑、公开地址规则与 Next.js 生产构建。测试中修过工具清单断言、身份暂停提示、模型异常后的租约释放、付款条款误报。修正后的测试结果如下。

| 核对范围 | 结果 | 证据边界 |
| --- | --- | --- |
| 后端主套件 | 332 个文件，2,348 通过，4 跳过，0 失败 | 跳过项在下一行逐个核对 |
| 可选能力 | 4/4 通过 | 临时 PostgreSQL 16.15 两项、macOS Vision 两项 |
| 前端 | 200 个文件，1,079 通过 | ESLint、独立 TypeScript、构建均通过 |
| 独立工作流与命令行 | 1,737 通过 | 包含文件与 HTTP 交叉验证，和其他回归有覆盖重叠 |
| 三个版本的候选服务 | 90 项专项用例通过 | 12 个显式验收文件，接口路由、项目权限、逆序操作、失败恢复与合成试用口径 |
| 候选操作台 | Chromium 与 WebKit 共 20 个检查点通过 | 合成团队、原生 API、同源管道转发，包含 320 像素及同名企业不同邀请 |
| 升级和恢复 | 4/4 通过 | 0048、0052 两个旧库分别进入 0055，SQLite 与 PostgreSQL 均验证旧备份可恢复和重复执行 |
| 两个浏览器内核 | 28 个场景，56 种中英文显示状态 | 1,440 与 320 像素，页面及复核区最大水平溢出为 0。使用隔离数据，未操作实体手机或 VoiceOver |
| 标包接管 | 两种数据库各自处理 121 页 | 第 100 条提交后强制结束应用工作进程，同键重放后继续 21 条。历史写入冲突为 409。三个新进程位于同一台机器 |
| 试用计分 | 四岗位、三档资历、60 个合成身份、180 条输入 | 只验证计分、分组、错配与缺测。无真人生产力数据 |

[浏览器实测方法](../next-wave/workbench-smoke.md) · [标包接管](../next-wave/native-evidence.md) · [受控预览清理](../next-wave/derived-store.md) · [离线词向量包](../next-wave/model-package.md) · [岗位试验](../next-wave/native-coach.md)

## 新增的工程验证

[候选服务](profiles.md)按三个主版本提供独立接口。实测发现三卷重建脚本在写出路径时错误使用了文件打开参数。已改用支持独占新建与自定义权限的写法，使用隔离 Python 解释器在临时目录复原并比对原始七文件包，重复写入被拒绝。

合成项目验证了同币种失单按原因分组、标书 12,000 元与 11,000.25 元的差异、证明延期后本人签收、重复确认只落一笔行动、反例关联原始经验版本、旧会话回收和双人分歧第三人裁决。岗位、行业和真实客户结果仍需另行采集。

[实测完整对照](experiments.md)含两款 GGUF 模型、BGE-large-zh、真实 MemOS 开源本地插件和退出后的 124 题本地复跑。该实验使用的是本地插件路径，没有接入外部记忆服务或开启默认同步。

## 早期发现与修正

- 公开采购使用[两份政府采购公告与隔离端点](../next-wave/source-recheck.md)。两份原始公告返回 200，正文摘要与历史记录一致。用错误的迁移候选复查时提示正文变化，不能直接替换。两份公告没有观察到真实迁移。重定向、失联及同文迁移使用本机端点验证。
- 本地运行 Ollama 0.31.1 和 qwen3.5:0.8b，使用八道固定合成题。发现原生规则将英语里的支付行业描述识别为付款义务。收窄匹配后增加 13 个正反例，固定题从 7/8 到 8/8。这是已知错题复测。模型首次及复测各一次批调用。第二次返回 JSON 可以解析，但只有 2 个题号，缺少 6 个，整批未采用，不能按两题答对或八题答错计算。重复同一键未触发第二次推理。保留原生规则，MemOS 按需启用，模型不负责商业批准。
- 伙伴协作执行额外的正常业务对照。一个标包中止后，另一个标包的受管资料保留。核验员失效可能导致临时中止，重新核验后可恢复，只有明确回收才是永久终止。现已在界面分开提示，恢复仍缺独立审计事件。

## 复测命令

准备仓库依赖和 Node 22 后，在仓库根目录运行。临时测试库不应指向现有业务库。下列选项不会启动定时任务。

```sh
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
D=$(mktemp -d)
P=backend/.venv311/bin/python
npm run version:check
npm run security:scan
COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_OUTPUT="$D/commercial.json" \
  COMMERCIAL_CHECK_PROVENANCE=1 VITEST_MAX_WORKERS=2 npm run check:commercial
"$P" -B scripts/r48/optional_backend.py --pg-bin "$PG_BIN"
"$P" -B scripts/acceptance/upgrade_trial.py --pg-bin "$PG_BIN" --output "$D/upgrade.json"
"$P" -B scripts/next_wave/lot_failover.py --pg-bin "$PG_BIN" --output "$D/failover.json"
"$P" -B scripts/next_wave/role_acceptance.py --output "$D/roles.json"
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave DATABASE_URL=sqlite://
export COMMERCIAL_TEAM_MODE=false AF_RUN_LOT_AUDIT_HTTP=1 AF_PARTNER_FILES_TEST=1
export AF_CRM_EXPORT_TEST=1 AF_PARTNER_EXPORT_TEST=1 AF_REFERENCE_EXPORT_TEST=1
export AF_KICKOFF_EXPORT_TEST=1 AF_ARCHIVE_EXPORT_TEST=1 AF_AMENDMENT_EXPORT_TEST=1
export AF_FORECAST_EXPORT_TEST=1 AF_CLAUSES_EXPORT_TEST=1
unset AF_R15_REAL_PDF AF_LIVE_TED AF_OFFICE_REPORT
"$P" -B -m pytest -q scripts/next_wave --tb=short -p no:cacheprovider
D0=scripts/next_wave
AF_TEST_CLONE_SCHEMA=1 "$P" -B -m pytest -q --tb=short -p no:cacheprovider \
  "$D0"/proof_inbox_acceptance.py "$D0"/escalate_team_acceptance.py \
  "$D0"/issue_snapshot_acceptance.py "$D0"/review_delta_acceptance.py \
  "$D0"/governance_acceptance.py "$D0"/index_acceptance.py \
  "$D0"/scan_team_acceptance.py "$D0"/trace_acceptance.py \
  "$D0"/trial_acceptance.py "$D0"/candidate_acceptance.py \
  "$D0"/partner_departure_acceptance.py "$D0"/runtime_check_acceptance.py
node scripts/next_wave/candidate_console_test.mjs
```

其中 PG_BIN 指向隔离 PostgreSQL 安装的 bin 目录。可选的 Vision 校验需要 macOS 与 Swift 工具链。无需配置 MemOS、CRM 或本地模型即可完成上述自动回归。实站和真实推理是分开的显式测试，不包含在默认回归中。
