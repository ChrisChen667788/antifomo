# 从客户承诺到交付复核与经营预测

[逐版验收表](matrix.md) · [工程验证摘要](checks.json) · [同类产品与模型对照](research.md) · [上一批 301–400](../operations-wave/README.md)

销售现场经常出现一个问题。客户答应试点，售前演示效果不错，交付也排了期，这笔业务就能写入本月承诺吗？

本轮把判断拆成四份可追溯的记录。上游依据变化时，团队能知道哪份结论还能用、下一步需要谁重核。独立计划仍可单独试用。组合使用时，必须由服务端验证同一项目的真实交接关系。

| 里程碑 | 主要使用者 | 在工作台里要做的事 | 得到的结果 |
|---|---|---|---|
| [401–425 · V11.0–11.24](mutual.md) | 销售与售前 | 对齐业务目标、基线、决策日期和双方责任，试算延期，补充客户确认依据 | 倒排里程碑、冲突提示、验证交接单 |
| [426–450 · V11.25–11.49](pilot.md) | 售前与独立复核人 | 先确定可用数据和通过条件，再逐题对照旧方案与试点。复测不能换题 | 关键退步清单、全量成功率、时延、成本与有限适用范围 |
| [451–475 · V12.0–12.24](rollout.md) | 交付与服务 | 分批登记站点和责任人，检查禁改期、恢复演练、培训、观察量和异常处置 | 可追溯到版本及执行批次的服务签收摘要 |
| [476–500 · V12.25–12.49](outlook.md) | 销售、复核人和负责人 | 审核预测，解释变动，核对同期同币种组合，观察最大项目失守后的缺口，补录实际结果 | 经营例会摘要、偏差复盘、风险核对建议和备份恢复验证 |

## 验收结果 · 2026 年 12 月 31 日

| 范围 | 结果 | 读数边界 |
|---|---:|---|
| 本批专项 | 131 项通过 | 客户计划 28、售前验证 36、上线交付 32、经营预测 27、联测与验收工具 8。含 100 个不同的主测试 |
| 历史候选回归 | 2,597 项通过 | 131 个测试模块，逐一验证了第 110–500 项共 391 个测试链接。本批专项包含在内 |
| 统一商业工作台 | 前端 1,173、后端 2,794 项通过 | 通过 Lint、生产构建和本次选定回归。后端选中用例跳过 0 项，排除文件和暂停组不计为通过 |
| 新旧浏览器流程 | 新版 66、V10 兼容性 16 个检查点 | 新版 4 个场景各跑两种引擎，Chromium 1360 像素浅色、WebKit 320 像素深色触控模拟。未见整页溢出，核对金额及试点核心数字断行 |
| 组合例会 | 5 个合成项目 | 同一空间编辑能汇总 2 项，管理员能汇总 3 项。异币、异期分别排除，隔离其他区域，换项目作为入口得出相同金额 |
| 快照演练 | 2 个项目、27 份附件 | 32 → 36 → 40 → 36 → 32 个对象，V10 原始包未改。向下转换会拒绝丢弃已经产生的新修订 |
| PostgreSQL 16.15 | 41 条修订停库恢复 | 客户计划 12、售前验证 10、分批上线 17、经营预测 2 条。两个账号完成后从独立副本复核 |
| 本机风险选取 | 12 组均在换序后改变首选 | 回退本地规则。固定模板试验无自动准入，详见[实验记录](research.md) |

## 从哪里进入

本批沿用独立候选操作台的编号。100 行对应两个可运行候选的功能目标。未创建 100 个安装包、标签或生产发布。统一主程序仍为 `3.0.0-rc.12`，日常 `/commercial` 入口保持原样。新能力位于 **`/console`**。V12 包含 V11 的能力。

使用 Python 3.11、Node 22 和本仓库依赖。已有隔离团队实例时，按[团队配置](../native-wave/profiles.md)准备测试数据库、合成商机、负责人及另一名项目编辑。不要指向生产库。非 LOCAL 区域还需明确配置允许的空间清单 `AF_ENTERPRISE_SPACES`。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
unset AF_ORDER_ENABLED
backend/.venv311/bin/python -m uvicorn enterprise_app:assurance_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

在本机打开 http://127.0.0.1:8180/console ，使用测试项目编号和短期团队会话。会话不放入 URL。要只试用 V11，将工厂改成 `enterprise_app:evaluation_app`。两套服务分别返回 `12.49.0-alpha.1` 与 `11.49.0-alpha.1` 契约头。无需安装 MemOS 或调用模型。

没有测试团队时，可直接按下方命令运行浏览器脚本。每次启动独立临时数据库、合成账号和本地进程，结束后自动释放。测试目录只保留检查记录和演练截图。

## 推荐验收路径

1. 用销售负责人账号载入协作演练，核对客户每件处理时间从 24 分钟到 12 分钟的业务目标。登记合成纪要后，换账号复核。试点过期时间同时受决策日和确认期限约束。
2. 按[验证样本](pilot.md)选择承接计划。保留相同基线，对比三题，检查关键样本退步能否挡住交接。核准新一轮结果后下载摘要，检查里面没有逐题明细。
3. 交付从核准的验证接续，设置上线窗口和恢复版本。先演练故障和退回，再核对服务接班。上线窗口不能越过验证截止时间。时间回拨时不得签收或导出未来记录。
4. 以 158,000 元、83% 胜率申报，换人复核。以 200,000 元为例会目标，应得到 131,140 元加权预测、68,860 元缺口。撤回客户计划后，验证与交接失效，承诺移出汇总。下次会谈建议需要重读有效依据。
5. 换回 V10，旧端无法认领新阶段任务或导出会遗漏新模块的备份。项目行动台仍保留原有阶段。V11、V12 新增的备份分区分别为 `af.partition.7`、`af.partition.8`。

## 从零复测

在仓库根目录用 Bash 或 Zsh。临时空间不足时，将 `TMPDIR` 指向足够大的专用可写目录。脚本会准备隔离环境，浏览器需要可用的 Playwright、Chromium 和 WebKit。若通过其他工具安装，可设置 `R26_PLAYWRIGHT` 为 Playwright 模块目录。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL=sqlite:// AF_ENTERPRISE_TEST=1 AF_TEST_CLONE_SCHEMA=1
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export COMMERCIAL_TEAM_MODE=false PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
unset AF_ORDER_ENABLED COMMERCIAL_TEST_POSTGRES_URL
P=backend/.venv311/bin/python
N=scripts/next_wave
OUT="$(mktemp -d)"
"$P" -m pytest -q "$N"/test_enterprise_{mutual,pilot,rollout,outlook,assurance_team,assurance_extra,assurance_upgrade,assurance_check}.py --junitxml="$OUT/tests.xml"
"$P" - <<'PY' > "$OUT/restore.json"
import json, enterprise_upgrade
from test_enterprise_assurance_upgrade import v10
from test_enterprise_operations_upgrade import _opts
start = v10()
print(json.dumps(enterprise_upgrade.rehearse(start, target_generation=12, **_opts(start))[1]))
PY
"$P" "$N/enterprise_assurance_check.py" --restoration "$OUT/restore.json" "$OUT/tests.xml" > "$OUT/targets.json"
for generation in 11 12; do
  for linked in 0 1; do
    AF_BROWSER_GENERATION=$generation AF_BROWSER_LINKED=$linked node "$N/enterprise_assurance_browser.mjs" "$OUT/v$generation-$linked"
  done
done
AF_BROWSER_GENERATION=10 AF_BROWSER_LINKED=1 node "$N/enterprise_operations_browser.mjs" "$OUT/v10"
"$P" "$N/enterprise_signal_trial.py" --output "$OUT/rules.json"
"$P" scripts/check_history.py --output "$OUT/history"
```

校验工具只读取本地可信测试回执。变更验收表或测试行号后，使用 `"$P" "$N/enterprise_assurance_check.py" --write-matrix` 重新生成索引，再运行整组测试。它会拒绝断号、重复用例、缺失、跳过、错误、过期索引或还原不一致。

可选的本机对照使用已安装且经核对的 `qwen3.5:0.8b`。只在回环服务可用时将 `AF_ORDER_ENABLED=1` 与已核对的本机模型内容摘要 `AF_ORDER_DIGEST` 传给独立的 `enterprise_signal_trial.py --local --seconds 35 --output 新文件路径`，随后可用 2 秒重跑。不要将配置带到团队服务。对照结果见[实验记录](research.md)。

主程序的统一检查使用 `COMMERCIAL_CHECK_OUTPUT="$OUT/commercial.json" npm run check:commercial`，可选的隔离 PostgreSQL、原生 OCR 和办公软件环境按[既有复测说明](../releases/3.0.0-rc.12.md)配置。工程测试有交集，不能直接加总。

## 交付边界

- 客户确认、试点测量、上线执行和签收由人员登记与复核。系统不执行远端发布、回滚、客户通知、CRM 回写或财务过账。下载的内部摘要不会被自动收回，使用前须核实当前修订。
- 生产历史迁移、真实客户确认与签字、真实模型全业务增益、跨节点故障恢复、财务到账、真实团队 ROI 和新版本实机辅助功能仍需另行验收。公众号与桌面采集测试继续暂停。
- 此轮没有改动主程序的默认模型、LangGraph、原生工作流或本地经验库策略。PPT 功能开发仍暂停。

## PostgreSQL 停库恢复

沿用上节测试环境。在支持本地 Unix 套接字且安装 PostgreSQL 16 工具的机器上，指定包含 `initdb`、`pg_ctl`、`postgres` 的可信目录。演练只创建临时实例，不连接现有服务。临时路径要足够短，避免超过套接字长度限制。

```sh
TMPDIR=/tmp "$P" "$N/enterprise_assurance_pg.py" --pg-bin "${PG_BIN:?supply local PostgreSQL executables}"
```

脚本在空库执行迁移，以两个合成账号复跑计划、验证、上线、预测与撤回，再停库、复制、启动副本。它逐条比较修订号、记录标识、操作人和业务内容，仅输出计数及结论。该用例已计入专项测试，在 PostgreSQL 上额外验证一次。停库复制不评估在线备份、跨节点接管或生产恢复时间。

## 本轮复测中遇到的问题

并行测试需要为临时数据库预留空间。内盘不足时，首次主程序与历史回归中断。历史套件转入外置盘后完整重跑。主程序另有四个模拟本地模型的用例，在临时文件解析为包含空格及非 ASCII 字符的路径时被加载器拒绝。主程序复测应选足量、路径仅含英文和数字及常用分隔符的临时目录。加载器校验未放宽。失败批次不合并进通过统计。
