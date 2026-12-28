# 4.24–4.25 · 已审经验与原文混合检索试验

[独立试验](../../scripts/next_wave/retrieval_trial.py) 使用真实登录、一次性迁移数据库和原生应用服务。运行只创建临时合成团队、两个项目、两份 PDF、一个本地静态词向量文件，不要求生产凭据或客户材料。脚本不接受外部输入。默认工作台检索行为保持原样。

```bash
P=backend/.venv311/bin/python
"$P" -I -B scripts/next_wave/retrieval_trial.py
DATABASE_URL=sqlite:// COMMERCIAL_TEAM_MODE=false WECHAT_AGENT_AUTO_START=false \
WECHAT_URL_SEARCH_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false \
RESEARCH_JOB_WORKER_ENABLED=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock \
LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
"$P" -B -m pytest -q scripts/next_wave/test_retrieval_trial.py -p no:cacheprovider
```

## 哪些经验可以使用

源项目的销售提交经验，由另一位主管审核。方法草稿再由独立主管发布，限制地区、阶段、岗位和受众。试验取原生 `commercial_wave_coach.pool` 仍能查看的已发布方法，与目标项目 `commercial_v4_methods.view` 返回的授权建议按方法 ID、版本、岗位取交集。这比只要求目标项目授权更严格，普通新人未必有权读源项目，因此不能把本次增量直接视作新人可用收益。

从 `commercial_wave_evidence.snapshot` 读取标包 A 的 12 页合成原文。另有单独的 B 包用于检验不跨包。原生查询、融合排序和评分均使用 `app.review.find`。在返回前用新会话重读项目、证据、岗位、方法和本地模型摘要。评分期间发生方法撤回则拒绝整次结果，不继续使用旧提示。

- 关键词逐字匹配，关闭人工别名。
- 语义通道实际加载原生静态表并计算归一化向量，阈值 0.8。词表为人工构造的 12 维合成数据，未运行 BGE 或外部模型。
- 经验通道要求目标条款与已审方法的交接及复核字段至少共享两个词，才允许使用该方法适用条件和提问中的提示词检索。每条命中给出方法摘要与共有词。经验仅定位条款，不能充当原文事实。
- 融合采用原生倒数排名融合，逐条保留页码、引用、通道、匹配依据和融合分。答案标签只供评分，不用于写入命中提示。

## 17 道保留题实测

同一组题和标签分别给四路评分。Hit@5 统计有至少一条正确引用进入前五的题数。多答案题另按全部 26 条标注引用计算微平均召回率。

| 通道 | 前五命中题数 | Hit@5 | 正确引用数 / 26 |
| --- | --- | --- | --- |
| 关键词 | 7 | 41.2% | 11 |
| 语义 | 5 | 29.4% | 5 |
| 岗位经验 | 4 | 23.5% | 8 |
| 三路融合 | 13 | 76.5% | 21 |

无有效经验时融合命中 10 题，关闭向量保留经验时为 11 题。草稿、其他地区、非受众账号、主管撤岗、主管重新授权及源公告修订六种情形下，经验通道命中均为 0。空间外账号返回 403。四道无关或跨标包对照均无命中。

例如查询 `funding`，第 1 页同时获得语义和经验支持，第 2 页只有经验支持。查询「验收」时，第 3 页同时谈发票与验收，平均向量的相似度约为 0.707，低于阈值而漏召。应另用未曝光的自然语言题做阈值验证，并逐段比较长材料中的多主题干扰。本次仅覆盖一个销售角色、一条已审方法及短查询。人工构造的词表、样本和保留题不构成独立盲测或真实业务收益证明。

[回归测试](../../scripts/next_wave/test_retrieval_trial.py) 还会更改词向量文件字节并在评分中途撤回已发布方法，验证两种情况下都不会返回原结果。
