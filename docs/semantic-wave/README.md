# 第 701–800 项 · 从一句提问到可核对的项目经验

**先看问题是否听懂，再看有没有依据。** 例如交付新人问“验收打回，原厂账号没给，客户还要免费加一套接口”。候选工作台将这句话分成返工、外部依赖和合同外增项。若当前授权项目只共享了返工复盘，结果页只展示这一类行动建议，并指出另外两类没有可用证据。系统不会代替项目负责人承诺免费实施。

[100 项实现和主测试](matrix.md) · [三轮逐项指标](evaluation.md) · [工程回执](checks.json) · [错题复盘](review.md) · [设计参考](research.md) · [四岗演练](practicum.md#四岗合成演练) · [试点方法](field.md)

## 最终 180 道新合成题

|同题对照|完整命中|有业务分类的题|复合全中|持平标签找回|负例误报|
|---|---:|---:|---:|---:|---:|
|V16 本地|67/180|41/120|13/45|7/42|34/60|
|候选本地|118/180|75/120|31/45|24/42|17/60|
|V16 + BGE|87/180|63/120|13/45|10/42|36/60|
|候选 + BGE|122/180|79/120|31/45|24/42|17/60|

用同题对照的下载格式复核三个合成题组，默认路径相对 V16 改对 58 题，改错 7 题。候选本地还有 28 道业务题未给出类别，17 道给了不完整或错误分类。持平是独立标签，候选本地多报 3 次。向量只对未归类的相关问题补充候选，不能直接补出持平或对已经归类的多意图补全。继续采用本地默认，保留手动修正及可关闭的本地 BGE。前两轮共 360 道题已转为开发题，不计入本表。

## 怎样试用

|研发目标|进入工作台后可以做什么|
|---|---|
|[V17.0–17.24](reasoning.md)|在「找经验」提出跨部门问题，展开分句判断，核对原因和排除项。两位获授权同事开启限时同题检验，逐题比较旧版和新版的漏项与多选。|
|[V17.25–17.49](balance.md)|比较实际花费与计划，检查分项、单位与未结算条件。“预算 0.3 元，支付 0.1 元，另付 0.2 元”可以按分项核对，“没有超预算”本身不足以判定持平。|
|[V18.0–18.24](calibration.md)|从分类反馈进入项目修订。以“白鹭折返”为合成例，指定交付岗位和返工类别，以“白鹭折返演练”作为反例，提交另一人复核。仅经核准的项目和岗位生效，可以撤回。|
|[V18.25–18.49](practicum.md)|管理员邀请新人，参与者同意后依次完成两版同题检索，按归类、动作、独立完成、耗时和难度对照。最后六项还验证并发撤回、升级回退、隐私和回执完整性。|

## 用岗位反馈改正一次漏查

在 8 道固定练习里，如果没有共享复盘，即使分类正确，脚本也不会选择行动。给每个分类各一份合成经验卡后，脚本按相邻词重合选择动作，V16 的分类和动作均正确 4 道，新版 6 道。两名合成同事复核销售漏项“没进单子”后，新版为 7 道。该条规则来自已知问题，仅用于验证反馈流程。两种顺序不重复计题。[演练明细](practicum.md#四岗合成演练)

## 工程验证

- 最终专项 199 项通过。历史回归 154 个文件、3,030 项测试通过，对照 691 个目标。两者有包含关系。统一商业回归在本轮执行，前端 1,173 项、后端 2,794 项通过，按原要求排除 34 份微信及关联测试文件。该次统一检查早于最后两次候选检索修订，最终候选另行运行上述专项与历史回归。
- V16 → V17 → V18 → V17 → V16 的隔离迁移保留 2 个项目和 27 个附件，分区中对象数为 56、58、60、58、56。停库复制的 PostgreSQL 16.15 数据包含 7 类记录和 72 条历史修订，重新启动后逐条比对相同。
- Chromium 1360 像素浅色及 WebKit 320 像素深色触控模拟，新版空项目和已有项目合计 50 个截图检查点，V16 兼容流程 18 个。未用真实 Safari、实体手机、VoiceOver 或生产租户，未验收跨节点故障接管。
- 组织反馈使用项目内授权短语和反例，无全局自动训练。参试状态在本地受控保留，不随业务迁移包流转。两位同事确认不能证明样本真实，五人报告门槛也不能独立证明统计有效。跨项目真实问句命中、真人独立完成率和节时收益仍待验证。

## 从哪里进入

本批沿用独立候选操作台的编号。100 行对应两个可运行候选的功能目标。未创建 100 个安装包、标签或生产发布。统一主程序仍为 `3.0.0-rc.12`，日常 `/commercial` 入口保持原样。新能力位于 **`/console`**。V18 包含 V17 的能力。

使用 Python 3.11、Node 22 和本仓库依赖。已有隔离团队实例时，按[团队配置](../native-wave/profiles.md)准备测试数据库、合成商机、负责人及另一名项目编辑。不要指向生产库。非 LOCAL 区域还需明确配置允许的空间清单 `AF_ENTERPRISE_SPACES`。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED
backend/.venv311/bin/python -m uvicorn enterprise_app:learning_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

在本机打开 http://127.0.0.1:8180/console ，使用测试项目编号和短期团队会话。会话不放入 URL。要只试用 V17，将工厂改成 `enterprise_app:semantic_app`。两套服务分别返回 `18.49.0-alpha.1` 与 `17.49.0-alpha.1` 契约头。无需安装 MemOS 或调用模型。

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
"$P" -m pytest -q "$N"/test_enterprise_{reasoning,balance,quantities,itemized,calibration,practicum,semantic_team,semantic_upgrade,semantic_check}.py --junitxml="$OUT/tests.xml"
"$P" - <<'PY' > "$OUT/restore.json"
import json, enterprise_upgrade
from test_enterprise_semantic_upgrade import v16
from test_enterprise_operations_upgrade import _opts
start = v16()
print(json.dumps(enterprise_upgrade.rehearse(start, target_generation=18, **_opts(start))[1]))
PY
"$P" "$N/enterprise_semantic_check.py" --restoration "$OUT/restore.json" "$OUT/tests.xml" > "$OUT/targets.json"
for generation in 17 18; do
  for linked in 0 1; do
    AF_BROWSER_GENERATION=$generation AF_BROWSER_LINKED=$linked node "$N/enterprise_semantic_browser.mjs" "$OUT/v$generation-$linked"
  done
done
AF_BROWSER_GENERATION=16 AF_BROWSER_LINKED=1 node "$N/enterprise_retrieval_browser.mjs" "$OUT/v16"
"$P" "$N/enterprise_semantic_trial.py" "$N"/enterprise_{semantic,unseen,final}_{sales,service,challenge}.json > "$OUT/rules.json"
"$P" "$N/enterprise_semantic_http_trial.py" "$OUT/rules.json" > "$OUT/http.json"
"$P" scripts/check_history.py --jobs 3 --output "$OUT/history"
```

校验工具只读取本地可信测试回执。变更验收表或测试行号后，使用 `"$P" "$N/enterprise_semantic_check.py" --write-matrix` 重新生成索引，再运行整组测试。它会拒绝断号、重复用例、缺失、跳过、错误、过期索引或还原不一致。

主程序的统一检查使用 `COMMERCIAL_CHECK_OUTPUT="$OUT/commercial.json" npm run check:commercial`，可选的隔离 PostgreSQL、原生 OCR 和办公软件环境按[既有复测说明](../releases/3.0.0-rc.12.md)配置。工程测试有交集，不能直接加总。

## PostgreSQL 停库恢复

沿用上节测试环境。在支持本地 Unix 套接字且安装 PostgreSQL 16 工具的机器上，指定包含 `initdb`、`pg_ctl`、`postgres` 的可信目录。演练只创建临时实例，不连接现有服务。临时路径要足够短，避免超过套接字长度限制。

```sh
TMPDIR=/tmp "$P" "$N/enterprise_semantic_pg.py" --pg-bin "${PG_BIN:?supply local PostgreSQL executables}"
```

脚本在空库执行迁移，以两个合成账号复跑变更、报价、验收、复盘、限时验证、岗位纠偏与同题试用，再停库、复制、启动副本。它逐条比较修订号、记录标识、操作人和业务内容，仅输出计数及结论。该用例已计入专项测试，在 PostgreSQL 上额外验证一次。停库复制不评估在线备份、跨节点接管或生产恢复时间。

## 可选的本地向量复测

仅启用本地规则即可运行上面的全部操作。若已安装 CPU 版 PyTorch、NumPy、Transformers 和 tokenizers，并持有[已核对的模型快照](../../backend/app/services/commercial_v4_bge.py)，可继续使用上方的隔离测试环境。预先把环境变量 `BGE_DIR` 设为该快照的绝对路径。权重未随代码交付。

```sh
export OMP_NUM_THREADS=3 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
"$P" "$N/enterprise_semantic_trial.py" --bge-dir "${BGE_DIR:?supply local model snapshot}" "$N"/enterprise_{semantic,unseen,final}_{sales,service,challenge}.json > "$OUT/trial.json"
"$P" "$N/enterprise_semantic_http_trial.py" "$OUT/trial.json" --bge-dir "$BGE_DIR" > "$OUT/hybrid-http.json"
```

如要在候选服务里试用，在上述工厂启动命令前设置 `AF_FINDER_BGE_DIR="$BGE_DIR"`。删除变量并重启即关闭。模型无法加载、忙碌或格式不合规时保留本地路径。延迟是本机单次演练的观测，未覆盖并发服务承诺。
