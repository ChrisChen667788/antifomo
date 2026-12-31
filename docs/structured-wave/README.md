# Anti-FOMO 20.0.0-alpha.6 · 业务语义与可靠性

**建议仅做隔离试用。** 已完成结构化检索引擎、企业工作台接入和自动回归。最近一批独立口语题达到 3 项门槛。复杂预算和过度澄清没有过线，当前修复版尚未通过新的独立口语验收。不能据此自动决定项目费用、批准变更、修改合同或签发。

[计分协议](protocol.md) · [账务解析](ledger.md) · [授权项目提示](transfer.md) · [同岗试用](paired.md) · [机器可读数据](evaluation.json)

## 一次真实操作会看到什么

| 输入示例 | 处理方式 |
|---|---|
| 验收打回，原厂账号没给，客户还要免费加一套接口 | 同时查找返工、外部依赖、范围变更。展开“判断依据”检查逐句来源。未授权的案例不会补进结果。 |
| 原预算 300 元，正式下调 10%，第一期支付了 200 元，第二期付清 70 元 | 核对已批准的变化，再合并两笔实付。核算步骤列明计算过程所用的规则，不回显原始数值。 |
| 验收被打回，预算八万，已付八万，另有尾款未结清 | 先给返工经验，单独要求核清尾款。缺资料时可以手动分阶段核算。 |
| 甲项目立项 10 万，乙项目花费 10 万，是否持平 | 不能跨项目抵销，先确认核算范围。 |
| 返工字段在哪里改颜色 | 分到界面操作，不触发项目复盘检索。分类器本身不替用户修改设置。 |

工作台仅在授权项目中检索复盘。它返回原因、卡片及澄清问题，不执行通用问答或财务记账。把“用户明确说相同”和“输入足够可独立复算”作为不同依据展示。业务人员仍须查证原始凭证。

## 独立验收

先提交[协议](protocol.md)，生成合成题的独立任务未读取实现或既有题目。每组在打开前核对摘要。每个阶段的首次结果只针对当时的引擎。项目内有五个独立批次，依次为 `first`、`second`、`third`、`final`、`holdout`。第四批名为 final，第五批 holdout 才是这次报告的终验。每批 280 题，跨批精确文本去重，未做近义去重。题目均来自合成任务，作者任务之间也可能有类似的表达偏好。

| 同一批终验 | V19 | α5 首次 | 目标 | α6 已见题回放 |
|---|---:|---:|---:|---:|
| 多阶段预算 | 27/60 | 37/60，61.7% | ≥85% | 60/60 |
| 多意图完全命中 | 35/60 | 51/60，85% | ≥85% | 60/60 |
| 明确题被错误追问 | 31/100 | 20/100 | <10% | 0/100 |
| 非业务问题误报 | 36/100 | 2/100 | <3% | 0/100 |
| 跨项目未见表达 | 33/40 | 39/40，97.5% | ≥80% | 39/40 |

- 预算按 20 个项目各 3 问。α5 在 20 道持平、20 道有差额、20 道信息不足中分别命中 8、11、18 道。信息不足时追问 18 次。误判持平两次，其中一道漏了一张工单，另一道批准额为 270,000 元，实际为 269,900 元。
- α5 在两、三、四意图上分别完整命中 29/30、15/20、7/10。明确题中还有 10 道答错且没追问。追问率不能单独作为发布标准。
- 100 条非业务问题中，α5 具体用途正确 87 条。仅 2 条触发业务检索并不表示界面、报表、术语与闲聊的分类准确率达到 98%。
- 跨项目 39 个正例全部由本地路径命中，开放两个合成授权项目后净新增 0。单独调用跨项目提示时命中 16/40。20 道迁移反例端到端误报 0。当前无法证明共享能改善真实跨项目收益，仍需验证“只买中文版又希望不加价附送英文版”一类口语。
- 每批解封后转作开发资料。前三批用于本地分类器再训练，第四批只用于修订解析，α5 的代码先冻结在 `361deb8`，第五批题目在 `e29e805` 归档。之后针对第五批改动的 α6 为 `cbe0cf1`。α6 的 5 批重放及历史题回放都不计入独立验收。`engine.json` 和 `sources.json` 为当时引擎及原题校验摘要。重现第一至四批首次结果分别检出 `cc829c3`、`c6f74cb`、`6a74014`、`f6cdb2a`。

## 实现和可审计边界

1. 保留商业主线、LangGraph 及本地经验库。V20 只挂载到独立候选入口。无需 Ollama、MemOS、外部模型或新服务。本轮没有对可选的 BGE、MemOS 或云端模型做效果背书。
2. [工作台入口](../../scripts/next_wave/enterprise_finder.py)选择版本。[用途判断](../../scripts/next_wave/enterprise_purpose.py)先区分实际任务、字段、查询和解释。[事件](../../scripts/next_wave/enterprise_frames.py)提取主体、时间、对象、条件和否定，[跨句绑定](../../scripts/next_wave/enterprise_event_chain.py)处理相邻分句。工作台只展示枚举与依据。因果关系由语言线索推断，不能证明现实里的因果关系。
3. [协调层](../../scripts/next_wave/enterprise_structured.py)结合原本的术语、授权反馈、字符片段线性分类器和显式事件。训练脚本固定三批已解封输入，不会自动吸收新验收题。推理读取带摘要校验的本地权重，训练用 scikit-learn 1.9.0。默认运行无需安装训练依赖。
4. [账务解析](../../scripts/next_wave/enterprise_ledger_graph.py)单独处理变化、数量、单位、包含关系、付款、退款、封账和待核条件。只按题中明确给出的折算规则计算，不查询实时汇率。金额比较独立于分类器。超出语法覆盖的表达仍可能误判。
5. 跨项目仅在来源授权、角色相符、例外排除后提供选择。用户仍需主动确认。权限回收、空库、草稿和未授权状态在工作台及接口单独验证。修改候选版本时备份隔离团队库，停止候选后用旧入口 `enterprise_app:reliability_app` 回退，勿把试用库接到主业务环境。

## 修复版验证与后续门槛

隔离历史工作流 3,560 项通过，覆盖 691 个关联目标。263 项检索专项回归包含在内，不重复计数。未运行微信公众号测试，也未对主线全部产品开展生产验收。

- 设置固定种子 2027010141，10 种数值结构各生成 10 组金额或工时，每组包含持平、上下误差和待结算。400 个变体通过，微差取 1 元或 0.25 小时。非持平误判 0/300，必要追问 100/100，错误追问 0/300。这是变体压力测试，覆盖 10 种结构。
- 终验 280 次 HTTP 检索和本地直接调用的分类、核算、追问和事件完全一致。合成空团队、无共享提示。未登录返回 401，跨空间拒绝 403。此项只验证入口一致性。
- Chromium 1360 像素亮色与 WebKit 320 像素深色，关联团队和空项目合计 44 个观察点。覆盖键盘展开、结果焦点、核算、澄清、同题对照、练习与退出。未模拟真实 Safari、系统读屏或真机输入法。
- 修复版历史检索样本从 1,428/1,540 提高至 1,481/1,540。修正 72 题，新增 19 题回退。这些问题均已用于训练。历史检索训练样本对照见 `enterprise_structured_history.py`。部分退化来自“哪些项目”既表示查报表又可能是找复盘、“字段映射错误”容易被当作界面操作，以及交付方补齐资料和客户方补齐资料混淆。应由产品人员复核金标口径，再采用完整短语和角色关系召回。后续模型训练按项目家族隔离题目，冻结后另出新题，保留本次所有回归。优先消除错误持平，并用明确答案题和待核题一起检验追问策略。
- 合成新人对照见[演练记录说明](paired.md)。每岗两道题、两名脚本身份，按相反顺序操作。两版各独立完成 12/16，跳过 4 次，提交 12 次中误操作 0。销售和交付均为 2/4，售前与服务均为 4/4。无授权卡片时两版均跳过 16/16。程序计时不计为新人劳动时间。评估真人时同岗配对、轮换顺序、保留未完成题目，分开报告耗时、独立成功、求助、跳过与危险误选。没有授权记录前，真人完成率、学习成本及组织 ROI 均留空。

## 复现

沿用 [V19 隔离环境准备](../reliability-wave/README.md)。在仓库根目录启动已迁移的测试团队数据库，访问 http://127.0.0.1:8180/console 。测试标志不得用于对外部署。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED AF_ENTERPRISE_TEST
backend/.venv311/bin/python -m uvicorn enterprise_app:structured_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

独立终端运行下列本地验证。首次成绩需用对应提交。当前代码运行同一组只会产生回放结果。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false AF_ENTERPRISE_TEST=1
export DATABASE_URL=sqlite:// COMMERCIAL_TEAM_MODE=false PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
B=backend/.venv311/bin/python
N=scripts/next_wave
"$B" "$N/enterprise_structured_trial.py" holdout
"$B" "$N/enterprise_structured_http.py" holdout
"$B" "$N/enterprise_structured_history.py"
"$B" "$N/enterprise_number_properties.py"
"$B" "$N/enterprise_paired20.py"
"$B" -m pytest -q "$N/test_enterprise_structured.py" "$N/test_enterprise_context_transfer.py" "$N/test_enterprise_ledger_graph.py" "$N/test_enterprise_paired20.py" "$N/test_enterprise_reliable.py" "$N/test_enterprise_reliable_team.py"
```
