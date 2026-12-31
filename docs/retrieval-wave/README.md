# 从一句口语到一份有依据的交接

[100 项开发与测试索引](matrix.md) · [检索评测与外部参考](research.md) · [工程回执](checks.json) · [上轮变更与复盘](../resolution-wave/README.md)

销售问“甲方还想免费加两家店，有没有类似情况？”时，系统先判断涉及哪些原因，再汇总其他项目主动共享的观察。销售可以用这些经验准备澄清。售前、交付和服务则在当前项目查证原约定、变更、报价与签收状态，逐条分清哪些可以承诺、哪些需要补充证明。每次查证均使用当前权限。

| 研发目标 | 可操作的能力 | 验收重点 |
|---|---|---|
| [601–625 · V15.0–15.24](finder.md) | 用中英文口语找复盘经验，区分否定、多个原因、筛选后无结果和缺少证据 | 模型可关闭，岗位切换不增加授权。个人筛选不存问题或答案，重查重新取数 |
| [626–650 · V15.25–15.49](vocabulary.md) | 项目简称提交、正反例回放、同事复核、错误反馈、撤回与归档 | 成员撤权再授权也不能继承过去的私人编辑权限，过期词条可以释放名额 |
| [651–675 · V16.0–16.24](trace.md) | 查当前项目依据、分阶段和条目定位、分页选取、逐条复核与固定清单 | 证据版本变化后旧引用和翻页条件失效。跨项目类比不计为当前项目凭据 |
| [676–700 · V16.25–16.49](briefing.md) | 接收人核对原文、标记缺口、局部返工、岗位复盘、接收与回访 | 撤回上游时交接停止引用。最后六项覆盖跨项目权限、并发、回退和验收核验 |

## 新人如何使用

1. 进入「找经验」，选择服务，试问“不是接口没开，只看缺陷修复”。先核对识别出的原因和已排除的分类。也可直接多选原因，筛出未改善记录。如果没有共享项目，界面会解释缺少依据。
2. 在「项目术语」把合成示例“银杏返场”解释为修复缺陷后再次进场。提议人添加样句、检查影响并提交，由另一位授权同事核准。生效后查询可以看到「项目术语」标记。停用只取消该映射，普通词语仍会按通用规则匹配。
3. 在「项目查证」查“第 2 项验收了吗”，回到来源核实时先确认版本。把有关条目加入清单，交由另一人逐项核实，再固定依据。只有当前项目已形成的有效记录才能进入后续交接。
4. 在「岗位交接」由负责人选择接收人。接收人核对材料、写下限制与行动。缺口可退回，冲突只重审涉及的条目。逐项通过后完成情境复盘并确认首个动作，回访发现问题时再次核实。内部接收凭单不能用于客户签收或财务到账证明。

## 口语检索的真实边界

两套新合成题共 120 道。只匹配分类名称 20 道全对，V14 为 52 道，V15 和 V16 的本地默认方案为 77 道，加本机 BGE 后为 92 道。在 20 道无关或否定题里，默认和向量方案分别误报 1 和 4 道。当前选择本地默认，向量补查按需开启。此前用于开发的 60 道题只保留作回归。

岗位建议来自明确的业务检查项。检索覆盖六类变更复盘意图，查证覆盖当前项目四个阶段的受控信息。没有验证跨行业任意文档问答，尚缺脱敏真人提问、真实点击与最终业务结果。

## 工程验证

实现提交 `02a613ce3`。隔离环境，2026 年 12 月 31 日。

| 检查 | 结果 | 解释 |
|---|---|---|
| 专项测试 | 115 项通过 | 100 项编号目标均可追溯到实际执行的主测试 |
| 历史回归 | 2,831 项通过 | 145 个测试文件，逐项核对第 110–700 项共 591 条源码链接，包含上面的专项 |
| 统一商业套件 | 前端 1,173，后端 2,794 | 同一工作区主程序独立检查，排除了公众号及关联采集流程。未把排除项计入通过 |
| 浏览器 | 新版 54 个检查点，旧版 14 个 | Chromium 1360 像素亮色与 WebKit 320 像素暗色触控模拟，两种环境均核对屏幕宽度、会话清理和下载内容 |
| 检索接口 | 2 × 120 次合成提问 | 授权会话逐题与独立分类器对照，没有写入问句或伪造来源 |
| 跨版还原 | 2 个项目、27 份附件 | V14 → V15 → V16 → V15 → V14，48 → 52 → 56 → 52 → 48 个对象，核对原件未变 |
| PostgreSQL 16.15 | 84 条业务修订一致 | 8 个模块，停库复制后重新启动并读取，对照全部记录 |

这些检查有交集，不累计。未进行客户生产环境、真实 CRM、财务流水、真人 ROI、实体移动设备或跨节点故障切换验收。没有向外部人员发送交接或激活生产服务。

## 从哪里进入

本批沿用独立候选操作台的编号。100 行对应两个可运行候选的功能目标。未创建 100 个安装包、标签或生产发布。统一主程序仍为 `3.0.0-rc.12`，日常 `/commercial` 入口保持原样。新能力位于 **`/console`**。V16 包含 V15 的能力。

使用 Python 3.11、Node 22 和本仓库依赖。已有隔离团队实例时，按[团队配置](../native-wave/profiles.md)准备测试数据库、合成商机、负责人及另一名项目编辑。不要指向生产库。非 LOCAL 区域还需明确配置允许的空间清单 `AF_ENTERPRISE_SPACES`。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED
backend/.venv311/bin/python -m uvicorn enterprise_app:briefing_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

在本机打开 http://127.0.0.1:8180/console ，使用测试项目编号和短期团队会话。会话不放入 URL。要只试用 V15，将工厂改成 `enterprise_app:retrieval_app`。两套服务分别返回 `16.49.0-alpha.1` 与 `15.49.0-alpha.1` 契约头。无需安装 MemOS 或调用模型。

没有测试团队时，可直接按下方命令运行浏览器脚本。每次启动独立临时数据库、合成账号和本地进程，结束后自动释放。测试目录只保留检查记录和演练截图。

## 从零复测

在仓库根目录用 Bash 或 Zsh。临时空间不足时，将 `TMPDIR` 指向足够大的专用可写目录。脚本会准备隔离环境，浏览器需要可用的 Playwright、Chromium 和 WebKit。若通过其他工具安装，可设置 `R26_PLAYWRIGHT` 为 Playwright 模块目录。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL=sqlite:// AF_ENTERPRISE_TEST=1 AF_TEST_CLONE_SCHEMA=1
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export COMMERCIAL_TEAM_MODE=false PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED COMMERCIAL_TEST_POSTGRES_URL
P=backend/.venv311/bin/python
N=scripts/next_wave
OUT="$(mktemp -d)"
"$P" -m pytest -q "$N"/test_enterprise_{finder,vocabulary,trace,briefing,retrieval_team,retrieval_upgrade,retrieval_check}.py --junitxml="$OUT/tests.xml"
"$P" - <<'PY' > "$OUT/restore.json"
import json, enterprise_upgrade
from test_enterprise_retrieval_upgrade import v14
from test_enterprise_operations_upgrade import _opts
start = v14()
print(json.dumps(enterprise_upgrade.rehearse(start, target_generation=16, **_opts(start))[1]))
PY
"$P" "$N/enterprise_retrieval_check.py" --restoration "$OUT/restore.json" "$OUT/tests.xml" > "$OUT/targets.json"
for generation in 15 16; do
  for linked in 0 1; do
    AF_BROWSER_GENERATION=$generation AF_BROWSER_LINKED=$linked node "$N/enterprise_retrieval_browser.mjs" "$OUT/v$generation-$linked"
  done
done
AF_BROWSER_GENERATION=14 AF_BROWSER_LINKED=1 node "$N/enterprise_resolution_browser.mjs" "$OUT/v14"
"$P" "$N/enterprise_finder_trial.py" "$N"/enterprise_finder_{sales,service}.json > "$OUT/rules.json"
"$P" "$N/enterprise_finder_http_trial.py" "$OUT/rules.json" > "$OUT/http.json"
"$P" scripts/check_history.py --output "$OUT/history"
```

校验工具只读取本地可信测试回执。变更验收表或测试行号后，使用 `"$P" "$N/enterprise_retrieval_check.py" --write-matrix` 重新生成索引，再运行整组测试。它会拒绝断号、重复用例、缺失、跳过、错误、过期索引或还原不一致。

主程序的统一检查使用 `COMMERCIAL_CHECK_OUTPUT="$OUT/commercial.json" npm run check:commercial`，可选的隔离 PostgreSQL、原生 OCR 和办公软件环境按[既有复测说明](../releases/3.0.0-rc.12.md)配置。工程测试有交集，不能直接加总。

## PostgreSQL 停库恢复

沿用上节测试环境。在支持本地 Unix 套接字且安装 PostgreSQL 16 工具的机器上，指定包含 `initdb`、`pg_ctl`、`postgres` 的可信目录。演练只创建临时实例，不连接现有服务。临时路径要足够短，避免超过套接字长度限制。

```sh
TMPDIR=/tmp "$P" "$N/enterprise_retrieval_pg.py" --pg-bin "${PG_BIN:?supply local PostgreSQL executables}"
```

脚本在空库执行迁移，以两个合成账号复跑变更、报价、验收、复盘、术语、私有筛选、依据查证、岗位交接与撤回，再停库、复制、启动副本。它逐条比较修订号、记录标识、操作人和业务内容，仅输出计数及结论。该用例已计入专项测试，在 PostgreSQL 上额外验证一次。停库复制不评估在线备份、跨节点接管或生产恢复时间。

## 可选的本地向量复测

仅启用本地规则即可运行上面的全部操作。若已安装 CPU 版 PyTorch、NumPy、Transformers 和 tokenizers，并持有[已核对的模型快照](../../backend/app/services/commercial_v4_bge.py)，可继续使用上方的隔离测试环境。预先把环境变量 `BGE_DIR` 设为该快照的绝对路径。权重未随代码交付。

```sh
export OMP_NUM_THREADS=3 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
"$P" "$N/enterprise_finder_trial.py" --bge-dir "${BGE_DIR:?supply local model snapshot}" "$N"/enterprise_finder_{sales,service}.json > "$OUT/trial.json"
"$P" "$N/enterprise_finder_http_trial.py" "$OUT/trial.json" --bge-dir "$BGE_DIR" > "$OUT/hybrid-http.json"
```

如要在候选服务里试用，在上述工厂启动命令前设置 `AF_FINDER_BGE_DIR="$BGE_DIR"`。删除变量并重启即关闭。模型无法加载、忙碌或格式不合规时保留本地路径。延迟是本机单次演练的观测，未覆盖并发服务承诺。
