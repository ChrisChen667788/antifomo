# V19 · 业务语义与可靠性

**19.0.0-alpha.7 是本地独立候选。** 适合在隔离团队里验证经验检索和预算复核。统一主程序仍为 3.0.0-rc.12，日常 `/commercial` 不变。V19 从 `/console` 进入，保留本地经验库、原生业务流程及既有 LangGraph 接口，无须安装 MemOS、Ollama 或在线模型。

## 团队成员会看到什么

| 输入或场景 | 候选工作台的处理 |
| --- | --- |
| “返工字段在哪里改颜色”与“验收没过还要返工” | 前者说明识别到界面操作，后者查找返工经验。混合提问按分句保留业务事项。查记录、问定义只说明用途，不能代替执行报表或修改界面。 |
| “按原预算 280 元，正式调增 30 元，最终账单研发 140 元、测试 170 元” | 先调整额度，再合并实耗。金额改变一分须能区分。输出判定依据，不能据此签发或支付。 |
| “预算 4 万，申请单 4 万” | 主动询问最终结算。已核清的分项可在浏览器手工重算，须确认阶段均已结清、单位与范围一致。总额相同且阶段相互抵消会分别显示，编辑后原结论失效。 |
| “另一个交付项目也把这个词用在返工上” | 同一组织内两个来源分别完成审批、授权并达成一致后，只提示分类。确认后仍只查询目标项目可见的经验。可撤回。 |
| 新人独立试用 | 按版本对区分历史记录，保留无需协助的正确完成、误选、危险操作、超时、求助、用时及精力自评。未取得真人试用与财务验证。 |

[提问对象](intent.md) · [预算口径](budget.md) · [跨项目验证](transfer.md) · [新人试用与成本](benefits.md) · [机器可读结果](evaluation.json)

## 结果如何解读

第四轮的 180 道中文合成题由三个独立出题任务生成。每个任务 60 题，涵盖销售售前、交付服务、项目核算。首次评测前冻结分类及计算代码和题集。评测入口固定使用交付角色，场景名称代表题目内容，未模拟不同用户的真实历史。按问题去重只能排除完全相同文本，不能排除表达模式相似。多标签题必须全部命中且没有多余标签。手工分类、候选确认、追问均不算自动命中。负例没有触发业务分类就记为成功，具体用途另评。

| 180 题的同一批考题 | V18 本地 | α4 首次独立评测 | α7 修正后同题回归 |
| --- | ---: | ---: | ---: |
| 整题分类一致 | 91 / 180 | 130 / 180 | 149 / 180 |
| 业务正例完整命中 | 61 / 120 | 79 / 120 | 89 / 120 |
| 多意图完整命中 | 23 / 45 | 29 / 45 | 30 / 45 |
| 找回应标为预算持平的题 | 17 / 42 | 19 / 42 | 29 / 42 |
| 错误标为持平 | 6 | 2 | 0 |
| 无关问题误报 | 30 / 60 | 9 / 60 | 0 / 60 |
| 发出澄清问题 | 0 | 31 | 27 |

首测相较 V18 改对 42 题，改错 3 题。销售售前、交付服务、核算分别为 50、46、34 题全中。明确识别为界面字段、报表和术语分别为 8、6、8 题，每类 10 题。α4 将一个报表筛选条件和一项尚在查重的申请单判为持平。α5 修正意图与结算检查，整题回归达到 139。α6 增加单位、分项、调额和时长计算，达到 149。α7 再查为 149，三个场景分别命中 51、51、47 题。具体用途分别为 9、10、9 题。仍有 31 道错题，含 17 道正例没有给出任何分类。27 次追问中有 21 次在分类已正确的情况下发生，单独核对账目可能有必要，也可能增加阅读负担。

启用本机 BGE-large-zh 后，V18 的整题成绩为 96/180。α4、α7 的自动分类和各自不带向量的输出相同。向量只参与提示。首次独立评测与同题复测都只有 2 题显示分类选项，本组未见向量的额外收益。两个版本均做了已登录的隔离 HTTP 回放，分类与直接调用逐题一致。所有请求在测试进程内完成，时间受并发任务影响。此处没有生产并发或服务时延保证。

### 另一组 60 道预算压力题

α6 冻结后，另行编写 20 组各三问，按真正持平、略有差额、缺少最终依据分别出题。按比较状态计分，要求准确区分三个答案。一个场景的三问互相关联。此分数与上表的标签集合分数不可相加。

| 判定正确 | V18 | α6 独立首测 | α7 同题回归 |
| --- | ---: | ---: | ---: |
| 持平 | 3 / 20 | 4 / 20 | 12 / 20 |
| 有差额 | 4 / 20 | 8 / 20 | 12 / 20 |
| 信息不足 | 18 / 20 | 18 / 20 | 20 / 20 |
| 合计 | 25 / 60 | 30 / 60 | 44 / 60 |

α6 把 4 道持平和 2 道信息不足判成有差额。α7 修正逐笔单价、累计额包含首款、冲销、分段时长、未确定的运费和尾款等处理。复测 16 道有确定答案的题仍要求澄清，另有 20 道确实缺依据的题均发出追问。两轮都没有把负例误报为持平。未覆盖的计费组合、人员班次与复杂调拨仍应由经办人按原始明细复核。上线判断必须重新取题。

### 训练与回放边界

| 顺序 | 用途 | V18 整题正确 | 当轮首次结果 | 无关误报变化 |
| --- | --- | ---: | ---: | ---: |
| 1 | 开发与后续训练 | 107 | 135 | 25 → 8 |
| 2 | 开发与后续训练 | 97 | 120 | 34 → 20 |
| 3 | 方案选择 | 79 | 96 | 38 → 23 |
| 4 | α4 首次独立对照 | 91 | 130 | 30 → 9 |

每轮分母为 180。第三轮已参与选择方案，用本地分类器复测为 113 题、误报 13 次。分类器用更早的 820 题和前两轮共 1,180 道合成题，加 306 道用途对照题，使用 1 至 3 字特征、TF-IDF 与八个线性支持向量分类器。运行时本地读取 5,361 项特征权重并核验摘要，缺失或损坏时跳过学习模型。训练集包含前三轮之前已用于测试的历史样本。最终版本在 1,360 道开发题上仍有 13/408 个负例误转介。不能用单组零误报推断现场不会误报。

[分类入口](../../scripts/next_wave/enterprise_reliable.py) · [训练程序](../../scripts/next_wave/enterprise_train_requests.py) · [结算保护](../../scripts/next_wave/enterprise_settlement.py) · [分项计算](../../scripts/next_wave/enterprise_billing_math.py)

## 跨项目与岗位验收

合成项目中，跨项目提示在 12 个正例里正确提示 10 次，20 个反例误提示 0 次。两个未教过的别名没有识别。目标项目无证据时，确认提示仍可能查不到内容。权限撤回、来源冲突、跨岗位和同名例外都需重新检查。跨项目试验的成功单位是一次正确提示。

真实参与者为 0，组织 ROI 为空。合成的 4 个配对身份用脚本预设时间和答题事件，其中刻意植入一次危险误操作。它能验证更快但质量下滑时不会直接记为收益。新人试点应先招募经授权的同岗参与者，平衡先后顺序，记录任务难度、独立完成和误操作。记录被撤回后需重算。下一阶段在未使用过的项目上重新收集问法，并在获得同意后与旧版做配对比较。优先复核预算题的过度澄清、多意图漏标和跨行业未见别名。真实项目数据、真人节时和财务收益均未验收。

## 隔离复现

使用 Python 3.11、Node 22 和项目依赖。启动团队版前请按[团队配置](../native-wave/profiles.md)准备独立数据库、合成项目及短期会话。以下命令从仓库根目录执行。不要将测试指向生产库。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED AF_ENTERPRISE_TEST
backend/.venv311/bin/python -m uvicorn enterprise_app:reliability_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

在 http://127.0.0.1:8180/console 登录测试项目。回退时停止候选进程并使用 `enterprise_app:learning_app`，保留隔离数据库备份，避免跨版本混用试用记录。下列复测在另一个终端运行，默认只用本地模型。启用可选向量时，向生成成绩和 HTTP 回放两条命令同时追加 `--bge-dir` 及本地已核验的权重目录。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
export AF_ENTERPRISE_TEST=1 DATABASE_URL=sqlite:// COMMERCIAL_TEAM_MODE=false
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED COMMERCIAL_TEST_POSTGRES_URL
P=backend/.venv311/bin/python
N=scripts/next_wave
OUT=$(mktemp -d)
"$P" "$N/enterprise_reliability_trial.py" > "$OUT/score.json"
"$P" "$N/enterprise_semantic_http_trial.py" "$OUT/score.json"
"$P" "$N/enterprise_ledger_contrasts.py"
"$P" "$N/enterprise_transfer_trial.py"
"$P" "$N/enterprise_benefits.py" --demo --generation 19
"$P" -m pytest -q -p no:cacheprovider "$N"/test_enterprise_{benefits,billing_math,budget_review,intent_context,reliable*}.py
for linked in 1 0; do
  AF_BROWSER_GENERATION=19 AF_BROWSER_LINKED=$linked node "$N/enterprise_semantic_browser.mjs" "$OUT/ui-$linked"
done
```

浏览器脚本需要本地 Playwright、Chromium 和 WebKit。历史工程回归使用 `scripts/check_history.py`，主程序另用 `npm run check:commercial`。两者范围不同，不能与专项用例相加。公众号及桌面采集继续暂停。

### 本地验收记录

最终候选代码 `e8ce522` 在隔离历史回归中通过 3,352 项，映射 691 个既有目标，含本轮 322 项专项用例。登录与空项目两种状态合计 40 个浏览器截图检查点，覆盖 Chromium 1360 像素浅色、WebKit 320 像素深色触控模拟。没有发现横向溢出或数值断行。本次没有操作实体手机、原生 Safari 或屏幕朗读器。

统一主程序基线在隔离 PostgreSQL 环境完成商业后端 2,794 项和前端 1,173 项测试，所选范围内失败与跳过均为 0。后续修改均位于候选目录及文档，主程序成绩不用于替代候选验收。真实项目用语、自然场景误报率、真实新人节时仍需独立采集。
