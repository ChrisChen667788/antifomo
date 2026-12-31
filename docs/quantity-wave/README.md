# Anti-FOMO 20.1.0-alpha.3 · 数量关系与业务语义

**目前仅供隔离试用。** 这一轮改动进入 V20 的 `/console` 企业检索候选。原 `/commercial` 统一候选仍为 3.0.0-rc.12。检索结果只帮助定位复盘和决定下一步需要核实什么。不得用作发票、正式财务凭证、审批或签发依据。

[首次协议](protocol.md) · [分数、指纹和历史 19 题逐条记录](evaluation.json) · [跨句推理](discourse.md) · [销售和交付同岗练习](roles.md) · [全部 280 道合成题](../../scripts/next_wave/structured_sets/quantity)

## 业务人员可以这样核对

| 输入 | 核对方式 | 结果 |
|---|---|---|
| 预算 3,600 元，实际 9 个月，每季度付 1,200 元 | 9 个月覆盖 3 个季度，三笔合计 3,600 元 | 持平 |
| 上一条又补充有服务费未入账 | 已发生数不再代表完整结算 | 撤回持平，追问是否结清 |
| 甲项目批 600 元，乙项目实付 600 元 | 单位相同，项目不同 | 追问项目范围 |
| 计划 2 人日，实际 16 小时 | 缺少人日折算制度 | 追问换算依据。明确每人日按 8 小时后可复算 |
| 客户审批已放行，随后提出合同外免费加项 | 已解除的阻塞和新增需求分开处理 | 保留范围变更，移除原来的等待 |

## 从输入到结论

1. [用途识别](../../scripts/next_wave/enterprise_purpose.py)先区分界面操作、术语解释、查报表与业务复盘。已审定的本地修正和用户排除项优先。
2. [数量解析](../../scripts/next_wave/enterprise_quantity_flow.py)将单位、分母、倍数、实际、获批和冲减分开绑定。允许在整句里后置唯一预算。区分批准后调整、合计、已含明细、累计值与退款。金额、单位和原始题面不拼入返回的核算步骤。
3. [数量代数](../../scripts/next_wave/enterprise_quantity.py)用分数精确计算。乘法须消去对应单位，加减使用同一量纲。汇率与人日折算需要题内依据。支持[两段阶梯费率和半年计费](../../scripts/next_wave/enterprise_tariff_units.py)。单位冲突、缺失依据及尚未结清的关键分项阻止直接比较。用户明确声称相同但只给一个共用数值时，标注未独立复算。
4. [跨句判断](../../scripts/next_wave/enterprise_discourse.py)在**本次提交的文本内**跟踪提供方、资源和条件状态。某一方已放行，不会自动清空另一方尚未提供的凭据。岗位估算与实际结算分开判断。
5. [检索入口](../../scripts/next_wave/enterprise_structured.py)对结构未覆盖的表达保留旧版专用解析路径。新代数层可以独立测试，中文关系抽取仍使用词典和规则。模型、跨项目共享及 MemOS 均非运行必需。未增加外部模型调用，未启用自动执行。

## 首次评测和回放

基线为 `889af2c`。在独立出题任务返回文件摘要后，先提交 `e7634a9` 冻结引擎，校验四个文件 SHA-256，确保长度、标签结构及题面与旧集无精确重复，再从产品检索入口评分。题库和该引擎指纹保存在 `8a4a925`。同一次对照的新旧引擎在不同 Python 进程中执行，使用完全相同的输入、角色、许可样本和评分程序。此前测试使用的合成口语结构仍可能相似。

| 指标 | 旧版 20.0 α6 | 首次 20.1 α1 | 首次判定 | 修复后 α3 已见回放 |
|---|---:|---:|---|---:|
| 复杂预算 | 42/60 | 40/60 | 未达到 85% | 60/60 |
| 多意图完整匹配 | 48/60 | 50/60 | 未达到 85% | 60/60 |
| 明确问题上的错误追问 | 19/100 | 18/100 | 未低于 10% | 0/100 |
| 非业务误报 | 1/100 | 1/100 | 低于 3% | 0/100 |
| 跨项目正例召回 | 38/40 | 38/40 | 达到 80% | 40/40 |
| 不应判持平却判为持平 | 0/40 | 0/40 | 本组未观察到 | 0/40 |
| 必须追问时有追问 | 17/20 | 16/20 | 仍有遗漏 | 20/20 |
| 非业务具体用途正确 | 85/100 | 85/100 | 诊断项 | 86/100 |
| 跨项目反例误命中 | 3/20 | 3/20 | 诊断项 | 0/20 |

首次共有 3 题从错到对、3 题从对到错。预算题有 20 道相等、20 道不同、20 道信息不足。相等题首次只答对 9 道，8 道要求补充。问题集中在分段费率、同一组人多次投入、补批以及计划后置。多意图以标签集合完全一致评分，不评估解释质量。明确问题由 40 道可算预算题与 60 道多意图题构成，指标存在交集。无关问题即使具体用途识别错误，只要没有返回业务标签，仍计入成功拦截。

解封后 `d114284` 处理分段、语序、指代和用途，后续版本修正交付岗位漏估、生产演练和查询改口。全部 280 道题已进入开发回放，**目前没有一份未见成绩证明修复后的版本达到全部目标**。跨项目正例在关闭共享时已命中 40/40。独立建议器单独运行是 27/40，此轮没有证据表明开启共享增加召回。

## 最终修订后再看未见表达

[单独的 100 题近邻诊断](contrast.md)在 `af4fb17` 冻结后出题，从未用于修改产品。数量题从 7/60 提高到 9/60，覆盖范围扩大到履约、库存、回款和服务量。44 道未进入比较，4 道输入拒绝。去掉出题残留符号未改变正确数。交接原句 18/20，追加条件后只有 2/20。两类问题分别只有 2/20 个家族全对。

高分的公式测试无法回答新表达能否稳定触发核算。下一步应先把“该比较哪两个对象”和“补充一句后仍有哪些事项有效”做成独立可测的判断，再扩展算式和样本。当前不建议将产品用于自动确认持平、自动改签或代替人工审批。

## 工程核验

- 旧题 1,540 道从 1,481 提升至 1,504。原 19 条均恢复，另多答对 4 条，相对 α6 无新增退化或误持平。仍有 36 道与参考分类不一致。另五批共 1,400 道原开发题，逐条对照无新增退化。
- 10 个旧公式的 400 个变体全部通过。新增 12 个家族的 576 个变体全部通过，包含单价前后换序、账期、汇率、工时、税费、冲减与微小差额。不能把同一公式换数字视为独立表达。
- 代码快照 `af4fb17` 的历史隔离回归共 3,878 项，覆盖 169 个套件、691 个已关联研发目标。包括离线数据库及文档测试，不等同于主工作台所有组件的生产验收。
- HTTP 280 次的标签、比较、指引和事件全部与函数输出一致。匿名请求 401，外部成员 403。桌面 Chromium 1360 和触控模拟 WebKit 320 在有、无授权复盘两类状态下共 48 次页面检查。没有发现横向溢出或缺失值。WebKit 模拟不能代替实体设备。
- [同岗练习](roles.md)中，销售和交付的模拟角色各自独立完成 23/32，另有 7 次按需求助和 2 次正确跳过。没有真人参与，不能由此推导组织收益。

## 如何复核

采用[原有隔离环境](../structured-wave/README.md)和项目虚拟环境。以下命令从仓库根目录运行，要求 Git 包含旧提交。按需指定已有虚拟环境的 Python。

```bash
set -eu
B="$PWD/backend/.venv311/bin/python"
N=scripts/next_wave
OUT=$(mktemp -d)
export PYTHONPATH="$PWD/backend:$PWD/backend/tests:$PWD/scripts:$PWD/$N:$PWD"
export AF_ENTERPRISE_TEST=1 DATABASE_URL=sqlite://
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export COMMERCIAL_TEAM_MODE=false LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
export LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED AF_LIVE_TED COMMERCIAL_TEST_POSTGRES_URL
mkdir "$OUT/base" "$OUT/blind"
git archive 889af2c "$N" | tar -xf - -C "$OUT/base"
git archive 8a4a925 "$N" | tar -xf - -C "$OUT/blind"
ln -s "$PWD/backend" "$OUT/blind/backend"
export AF_BASE_PYTHONPATH="$OUT/base/$N"
"$B" "$OUT/blind/$N/enterprise_quantity_trial.py" quantity > "$OUT/first-independent.json"
for batch in quantity history first second third final holdout
do
  "$B" "$N/enterprise_quantity_trial.py" "$batch" > "$OUT/$batch.json"
done
"$B" "$N/enterprise_number_properties.py" > "$OUT/properties.json"
"$B" "$N/enterprise_quantity_variants.py" > "$OUT/variants.json"
"$B" "$N/enterprise_role_pairs.py" > "$OUT/roles.json"
"$B" "$N/enterprise_structured_http.py" quantity > "$OUT/http.json"
```

完整历史套件另需测试用 PostgreSQL 与本机文档识别工具，复用[上一阶段隔离回归](../structured-wave/README.md)。本轮未连接线上租户、CRM、财务、真实办公桌面或公众号，也未执行生产负载或真实新人试用。

## 下一道验收

继续使用新出题人和未见项目表达，冻结后一次性验收。优先测试同一数值跨主体、含税与未税、多种费率叠加、相似简称、多次修订、部分退款和未知起止日期。单独评分是否选对用途、追问是否切中缺口、每个金额是否归属正确，保留“无法判断”这一选择。实际团队的独立完成率、误操作和学习成本须用授权同岗对照记录验证。
