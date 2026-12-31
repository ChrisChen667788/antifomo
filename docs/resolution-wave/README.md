# 客户追加需求后，谁承担多出来的工作？

[逐项验收与测试源码](matrix.md) · [本地检索评测与设计参考](research.md) · [验证摘要](checks.json) · [上一轮](../assurance-wave/README.md)

销售接到两家门店扩容请求时，先核对原约定。售前对确实新增或置换的条目单独计价。交付按批准的标准逐项登记实测、缺陷、成本和客户意见。复盘时，另一名验收参与人核实整改数据，决定是否允许其他授权项目参考这类问题。

| 目标 | 工作台入口 | 实际产出 |
|---|---|---|
| 501–525 · V13.0–13.24 | [需求变更](scope.md) | 原范围比对、澄清凭据、关键路径和可计价清单 |
| 526–550 · V13.25–13.49 | [变更报价](estimate.md) | 人工与费用、让价测算、核准报价、客户异议和逐版回执 |
| 551–575 · V14.0–14.24 | [变更验收](signoff.md) | 抽样方案、整改复测、分项确认、实耗与全单签收摘要 |
| 576–600 · V14.25–14.49 | [变更复盘](variance.md) | 毛利变化、差额归因、整改前后对照、分岗位检查建议和恢复演练 |

## 走一次合成项目

1. 管理员在「需求变更」载入追加站点演练，登记客户确认，提交另一位成员独立核准。也可承接 V12 的有效上线记录。演练的内部计价清单应只含两条。
2. 项目编辑按两项合计 4,000 元、预计直接成本 2,000 元录入报价。管理员复核后登记送达和接受。将让价再加 5 个百分点并让成本增加 10%，毛利从 2,000 元降到 1,600 元。试算不写回报价。
3. 管理员承接已接受的报价，交付负责人定义标准并送审。逐项完成抽样、交付、实测、成本登记与确认，最后核准整单。若一项尚未通过，不能开始复盘。
4. 浏览器演练特意使用两个各 100 元的成本记录，检验大额节余的符号。净节余 1,800 元，归入资产复用后待归因金额回到零。登记返工时间从 60 分钟降至 30 分钟，换另一账号复核。这个例子只演示计算，不能作为节省比例或真实项目毛利参考。
5. 不同项目只能检索复核人主动共享的分类观察。若撤回上游客户计划，依赖它的审批、签收和经验即停止引用。独立建案与该客户计划无关。历史记录仍在，已下载的文件需要人工核查时效。

## 验收边界

- 两个版本使用独立候选契约。V12、V13、V14 对应分区 8、9、10。旧端不识别新模块时拒绝不完整备份。若新增模块已经产生修订，简单降级会被拒绝。
- 客户确认、报价送达、验收、实际成本和凭据都由人员录入。系统不向客户发信、代签、自动报价、触发银行交易或写入外部 CRM。金额是直接成本口径，不能用于认定实际到账、收入或组织 ROI。
- PostgreSQL 只测临时单机停库恢复。未验证生产历史迁移、跨节点接管、真实客户身份、原生设备辅助功能或真人提效。沿用本地经验和原生流程，未启用自动模型决策。公众号测试及 PPT 新开发保持暂停。
- 历史商业前端测试曾出现一次跨标签页订阅时序失败。仅修正测试等待条件，频道和处理器均已就绪再发送事件。单文件连续三次及整套商业回归通过。
- 保留的 60 道独立合成口语题完整命中 32 道，字面匹配为 10 道。界面可手工指定原因。不能据此声称已成熟理解用户口语。

## 工程验证 · 2026 年 12 月 31 日

| 范围 | 结果 | 口径 |
|---|---|---|
| V13 / V14 专项 | 119 项通过 | 需求 30，报价 29，验收 31，复盘 23，团队、恢复和回执 6。含 100 个不同的主测试 |
| 迭代历史回归 | 2,716 项通过 | 其中包括专项测试。核对第 110–600 项的 491 个源码链接 |
| 统一工作台回归 | 前端 1,173、后端 2,794 项通过 | 另含类型检查、构建与静态检查。不与上两项相加 |
| 浏览器 | 新版 42、V12 兼容 24 个检查点 | Chromium 1360 浅色与 WebKit 320 深色，隔离账号，不代表实机 |
| 恢复 | 两项目、27 份附件，记录数 40 → 44 → 48 → 44 → 40 | 另用 PostgreSQL 16.15 冷备恢复七阶段 89 条修订 |

## 从哪里进入

本批沿用独立候选操作台的编号。100 行对应两个可运行候选的功能目标。未创建 100 个安装包、标签或生产发布。统一主程序仍为 `3.0.0-rc.12`，日常 `/commercial` 入口保持原样。新能力位于 **`/console`**。V14 包含 V13 的能力。

使用 Python 3.11、Node 22 和本仓库依赖。已有隔离团队实例时，按[团队配置](../native-wave/profiles.md)准备测试数据库、合成商机、负责人及另一名项目编辑。不要指向生产库。非 LOCAL 区域还需明确配置允许的空间清单 `AF_ENTERPRISE_SPACES`。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
unset AF_ORDER_ENABLED
backend/.venv311/bin/python -m uvicorn enterprise_app:resolution_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

在本机打开 http://127.0.0.1:8180/console ，使用测试项目编号和短期团队会话。会话不放入 URL。要只试用 V13，将工厂改成 `enterprise_app:pricing_app`。两套服务分别返回 `14.49.0-alpha.1` 与 `13.49.0-alpha.1` 契约头。无需安装 MemOS 或调用模型。

没有测试团队时，可直接按下方命令运行浏览器脚本。每次启动独立临时数据库、合成账号和本地进程，结束后自动释放。测试目录只保留检查记录和演练截图。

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
"$P" -m pytest -q "$N"/test_enterprise_{scope,estimate,signoff,variance,resolution_team,resolution_upgrade,resolution_check}.py --junitxml="$OUT/tests.xml"
"$P" - <<'PY' > "$OUT/restore.json"
import json, enterprise_upgrade
from test_enterprise_resolution_upgrade import v12
from test_enterprise_operations_upgrade import _opts
start = v12()
print(json.dumps(enterprise_upgrade.rehearse(start, target_generation=14, **_opts(start))[1]))
PY
"$P" "$N/enterprise_resolution_check.py" --restoration "$OUT/restore.json" "$OUT/tests.xml" > "$OUT/targets.json"
for generation in 13 14; do
  for linked in 0 1; do
    AF_BROWSER_GENERATION=$generation AF_BROWSER_LINKED=$linked node "$N/enterprise_resolution_browser.mjs" "$OUT/v$generation-$linked"
  done
done
AF_BROWSER_GENERATION=12 AF_BROWSER_LINKED=1 node "$N/enterprise_assurance_browser.mjs" "$OUT/v12"
"$P" "$N/enterprise_variance_trial.py" > "$OUT/rules.json"
"$P" scripts/check_history.py --output "$OUT/history"
```

校验工具只读取本地可信测试回执。变更验收表或测试行号后，使用 `"$P" "$N/enterprise_resolution_check.py" --write-matrix` 重新生成索引，再运行整组测试。它会拒绝断号、重复用例、缺失、跳过、错误、过期索引或还原不一致。

主程序的统一检查使用 `COMMERCIAL_CHECK_OUTPUT="$OUT/commercial.json" npm run check:commercial`，可选的隔离 PostgreSQL、原生 OCR 和办公软件环境按[既有复测说明](../releases/3.0.0-rc.12.md)配置。工程测试有交集，不能直接加总。

## PostgreSQL 停库恢复

沿用上节测试环境。在支持本地 Unix 套接字且安装 PostgreSQL 16 工具的机器上，指定包含 `initdb`、`pg_ctl`、`postgres` 的可信目录。演练只创建临时实例，不连接现有服务。临时路径要足够短，避免超过套接字长度限制。

```sh
TMPDIR=/tmp "$P" "$N/enterprise_resolution_pg.py" --pg-bin "${PG_BIN:?supply local PostgreSQL executables}"
```

脚本在空库执行迁移，以两个合成账号复跑计划、验证、上线、变更、报价、验收、复盘与撤回，再停库、复制、启动副本。它逐条比较修订号、记录标识、操作人和业务内容，仅输出计数及结论。该用例已计入专项测试，在 PostgreSQL 上额外验证一次。停库复制不评估在线备份、跨节点接管或生产恢复时间。
