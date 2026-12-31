# V20.2–20.7 · 业务数量与交接判断

**结论**　企业检索隔离候选 `20.7.0-alpha.5` 已接入 `/console`。最后一批 64 道独立合成题，命中从 23 道增加至 31 道，交接事项完整命中少了 1 道。保留人工核对，暂不作为自动核账、验收、签发或派单依据。`/commercial` 仍为 3.0.0-rc.12。没有更新公开发行版。

[封存协议](protocol.md) · [分批分数及变更记录](evaluation.json) · [八份合成题库](questions/) · [上期基线](../quantity-wave/README.md)

## 用户能看到什么

- 销售核对分笔回款，可区分应收、到账与退款。合同金额与本期应收同时出现时，优先按应收核对。金额未确认、币种不一致或归属冲突时应提示补充信息。
- 售前核对标包和交付量，可以按单位、对象和生效变更比较。送达、签收、检测、验收合格属于不同环节。已运抵且刚开始检测的设备，不能据此认定已通过验收。
- 交付交班时可以查看哪些条件已解除、哪些要求撤回、哪些工作重新提出。单一条件解除不应清除其他未解决的依赖。服务人员可以核对计划与实绩，识别可确定的取消、重复计数和净完成量。
- 结果展示核对口径、差异方向、必要的补充问题和事项变化。金额和人名等原文不作为公开计算过程回显。离线测试额外核查解析器内部的值和单位。每道题都是单次请求，跨句状态基于本次输入的累计叙述，不代表跨会话记忆。

## 逐版本实现

| 版本 | 实现与测试入口 | 明确边界 |
| --- | --- | --- |
| 20.2 | [对象和数值归属](../../scripts/next_wave/enterprise_object_pair.py) · [测试](../../scripts/next_wave/test_enterprise_object_pair.py) | 从分句提取基准、实绩、单位、时间、仓位和项目。对象未能唯一绑定时保留不确定状态。 |
| 20.3 | [数量核对](../../scripts/next_wave/enterprise_reconciliation.py) · [范围和单位](../../scripts/next_wave/enterprise_scope_projection.py) · [变体测试](../../scripts/next_wave/test_enterprise_movements.py) | 分离收入、库存、履约与服务，使用有理数精确计算。货物等量不能触发预算持平。 |
| 20.4 | [事项变更](../../scripts/next_wave/enterprise_lifecycle.py) · [交接测试](../../scripts/next_wave/test_enterprise_lifecycle.py) | 撤销、恢复、改派和复验只改变对应的事项，保留已确认的人工决定。 |
| 20.5 | [指代和约束](../../scripts/next_wave/enterprise_chain_state.py) · [预算调整](../../scripts/next_wave/enterprise_budget_bridge.py) | 绑定多项前置条件、跨句对象、分期与修订。税额缺失时提示核实，明确税款或税率沿用既有计算。 |
| 20.6 | [本地角色分类](../../scripts/next_wave/enterprise_fact_model.py) · [准入测试](../../scripts/next_wave/test_enterprise_fact_model.py) | 仅补一个已有数量的语义角色。模型不能生成金额、覆盖明确否定或执行商业动作。 |
| 20.7 | [独立评测](../../scripts/next_wave/enterprise_relation_trial.py) · [岗位对照](../../scripts/next_wave/enterprise_action_pairs.py) · [浏览器验收](../../scripts/next_wave/enterprise_semantic_browser.mjs) | 隔离基线、候选和关闭语义辅助三条路径，分开保存开封首测与同题回放。 |

## 不能用回放代替盲测

| 题组 | 开封版本 | V20.1 | 首次结果 | α5 回放 |
| --- | --- | ---: | ---: | ---: |
| 数量、三阶段交接、预算、多意图和非业务边界 | 36560bd · α1 | 191/344 | 218/344 | 344/344 |
| 新的口语场景 | a4355de · α2 | 14/64 | 23/64 | 64/64 |
| 多步骤判断和交接 | 233eac9 · α3 | 24/72 | 36/72 | 70/72 |
| 最终保留题 | 5c43672 · α4 | 23/64 | 31/64 | 31/64 |

前三批开封后用于修订。第四批仅用于验收。α5（8ab6a8a）依据旧版税款回归和独立的岗位演练修复，第四批与 α4 逐行输出一致。共 544 个不同输入，第一批含同一情境的连续状态与数量变体，不能当作 544 个互相独立的客户项目。各批分布不同，按批与 V20.1 同题比较。

### 第四批拆解

| 指标 | V20.1 | 候选结果 | 观察 |
| --- | ---: | ---: | --- |
| 数量关系和必要追问 | 2/32 | 11/32 | 回款 3/8、履约 3/8、库存 4/8、服务量 1/8 |
| 可算题的关系、两侧值和单位均正确 | 未提供两侧值 | 6/24 | Q24 关系答对，两侧数值均错 |
| 费用与工时 | 14/16 | 14/16 | 87.5% 达到本批 85% 目标，未超过基线，样本仍少 |
| 最终交接事项集合完全一致 | 7/16 | 6/16 | 37.5%，不能据此替代人工交接 |
| 合计 | 23/64 | 31/64 | 11 题改善、3 题退步，退步为 Q32、H03、H05 |

第四批的 24 道可算数量题有 9 道不必要追问，12 道可算预算题有 1 道不必要追问。数量信息不足的 8 道中，4 道正确追问，3 道误判“不同”，还有 1 道未识别。未出现把不等或未知判断为相等，但 Q06 将回款相等误标为预算持平。原先“过度澄清”指标只统计明确的预算和多意图，不能拿它替代数量题指标。

- **Q06**　调整后的应收和实际到账都是 72,000 元。误触发了预算和增项标签，按规则计错。
- **Q24**　应当以实盘 53 台对照推算结存 51 台，内部取成了 66 台和 38 台。方向命中，严格数值计错。
- **Q07**　折让申请未决定是否批准，不能用原应收判定最终结果。
- **Q16**　第二批已到但没有点清数量，仅凭第一批不能判断结论。
- **Q32**　计划拟上调但新数额未给，不能把旧计划直接用作最后基准。
- **H03、H05**　撤回的需求重新生效、暂停复用后再次批准，仍有漏项。

第三批的库存 A19、A20、A24 将账面作为基准，系统按实盘作为基准。两侧方向颠倒，严格保留数值失败，未翻转答案追分。第三批 α5 数量关系 32/32，数值与单位严格正确 21/24。原题回放仍错的两道预算题为 B06、B09。

第一批多意图首测 29/40，回放 40/40。非业务边界首测与回放都没有触发业务误报（0/100），但仅 65/100 的细分用途判对。第一批可明确回答的预算和多意图首测错误追问 19/80，回放 1/80。之后三批未另测同分布非业务题或跨项目经验召回，不能声称这些目标已在全新项目上达成。

### 本地模型是否带来收益

分类器使用字符片段近邻、相似度与第一第二候选间隔计算分数。102 条合成校准片段中，高分区 29/29，平滑后为 30/31，低分区 58/73。角色分数需至少 0.30、分区支持数至少 20、平滑正确率至少 0.90。这个统计量只描述校准区间，不是每个答案的正确概率。

浏览器能触发模型辅助提示。四批首测和最终回放的跨领域数量题都没有触发辅助补位，关闭模型后各批主分不变。尚无证据证明模型改善了新题表现。保留现有本地默认路径、LangGraph 和可选外部组件，无外部推理或模型训练。

## 岗位演练

每岗 8 位虚拟角色、64 个不同任务，其中 32 个旧任务和 32 个扩展任务。每个任务两个镜像顺序，每种版本各跑两次，只计一票。46 个任务存在可直接提交的正确选择，其余应追问或跳过。独立完成要求无需帮助且正确提交。综合正确包括应追问时正确追问、应跳过时正确跳过。

| 岗位 | 独立完成 / 可提交 | 误提交 | 综合正确 / 全部 | 变更前后均正确 | 检索耗时中位数 |
| --- | --- | --- | --- | --- | --- |
| 销售 | 34 → 37 / 46 | 0 → 0 | 52 → 55 / 64 | 20 → 23 / 30 | 3.47 → 4.98 ms |
| 交付 | 38 → 40 / 46 | 0 → 0 | 54 → 56 / 64 | 19 → 22 / 30 | 2.79 → 5.08 ms |

两个岗位的第 52 题曾出现误提交或跳过。α5 解决了已撤回的免费工作重新提出、前置材料已经交付时仍按原条件处理的问题。岗位演练参与修复，结果属于回归。计时为本次并发测试下的进程内检索耗时，含冷启动，不含阅读、人工决策和操作。真人参与人数为 0，未评估新人培训时间、真实误操作率或组织 ROI。

## 测试覆盖与后续准入

- 旧版 1,540 题完整命中 1,504 → 1,505，历史 19 道回退全部恢复。另六批各 280 题无新增回退。历史未见题已经公开，不能再次用来衡量新题泛化。
- 上轮 60 道数量诊断按旧口径从 9 道增加至 40 道。旧口径要求全部相等都标为预算持平，按领域独立判定关系和追问则为 56/60。4 道入口拒绝仍计错。旧交接诊断从 20/40 增至 40/40。
- 10 种公式的 400 个扰动、12 组的 576 个变体分别全对。变体不计为独立盲题。工程、接口和浏览器检查详见 [验收凭证](evaluation.json)，各套件可能重叠。
- 下轮优先使用按业务事件分组的独立题，留出未见业务对象和同义改写。先核对基准、实际、数量单位和约束状态，再核对方向。未决条件上出现确定判断时单列风险。此前置条件通过前不开放自动执行。模型只有在有足够实际触发样本、相对关闭分支有稳定增益后，才考虑扩大权限。真人同岗验证待有授权样本后再做。

### 最终工程快照

- 隔离历史套件通过 4,216 项，覆盖 180 个测试文件与 691 处历史目标链接。没有把定向测试再次相加。全程排除微信公众号相关测试。
- 本地 SQLite 隔离团队 API 共 544 次查询，路由、比较、追问与事件均与直接调用一致，匿名和其他组织请求分别返回 401、403。测试未产生线上业务写入。匹配仅证明调用路径一致，语义是否正确仍按独立题判断。
- Chromium 1360 px 浅色与 WebKit 320 px 深色共 56 个界面状态，已关联和未关联场景都包括在内，未发现横向溢出或损坏值。WebKit 为浏览器模拟，本轮没有使用实体手机、VoiceOver 或原生 Safari。
- Ruff、改动的 JS 与浏览器脚本 ESLint、版本一致性及仓库敏感信息扫描通过。本次验证范围为 V20 企业检索、关联历史套件及合成用例，未重跑整个公开站点和真实第三方连接。

## 复现

使用[既有隔离环境](../structured-wave/README.md)，仓库需含基线提交。先在根目录执行以下命令。无生产连接，不需要客户数据或模型密钥。

```bash
set -eu
B="$PWD/backend/.venv311/bin/python"
N=scripts/next_wave
OUT=$(mktemp -d)
export PYTHONPATH="$PWD/backend:$PWD/backend/tests:$PWD/scripts:$PWD/$N:$PWD"
export AF_ENTERPRISE_TEST=1 AF_TEST_CLONE_SCHEMA=1 DATABASE_URL=sqlite://
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export COMMERCIAL_TEAM_MODE=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED AF_LIVE_TED COMMERCIAL_TEST_POSTGRES_URL
mkdir "$OUT/base" "$OUT/legacy"
git archive 126b60f "$N" | tar -xf - -C "$OUT/base"
git archive 889af2c "$N" | tar -xf - -C "$OUT/legacy"
export AF_BASE_PYTHONPATH="$OUT/base/$N"
Q=docs/relation-wave/questions
(cd "$Q" && cat ../*.sha256 | shasum -a 256 -c -)
"$B" "$N/enterprise_relation_trial.py" "$Q" > "$OUT/r1.json"
for batch in holdout audit checkpoint
do
  "$B" "$N/enterprise_relation_trial.py" "$Q" "--$batch" > "$OUT/$batch.json"
done
"$B" "$N/enterprise_action_pairs.py" > "$OUT/actions.json"
"$B" "$N/enterprise_number_properties.py" > "$OUT/properties.json"
"$B" "$N/enterprise_quantity_variants.py" > "$OUT/variants.json"
AF_BASE_PYTHONPATH="$OUT/legacy/$N" "$B" scripts/check_history.py --jobs 4 --output "$OUT/history"
```

安装好 Playwright 和对应 Chromium、WebKit 后，设置 `R26_PLAYWRIGHT` 指向可用模块。分别设置 `AF_BROWSER_LINKED=0` 或 `1`，以 `AF_BROWSER_GENERATION=20 node scripts/next_wave/enterprise_semantic_browser.mjs <新建的输出路径>` 运行。

若要核实首次成绩，将对应提交的 `scripts/next_wave` 和 `docs/relation-wave` 用 `git archive` 导出至单独目录，确保该目录的 `backend` 可导入。保持基线和题库绝对路径不变，改用导出的同名脚本。四次分别不传附加参数、传 `--holdout`、`--audit` 和 `--checkpoint`。不要将后续版本回放写成首次结果。
