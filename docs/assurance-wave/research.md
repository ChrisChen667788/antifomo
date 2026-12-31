# 设计取舍与验证依据

从上一批的采购订阅、竞标策略、客户成功和项目行动台出发，重点解决四次交接中容易丢失的信息。下表把公开材料、据此作出的工程选择和实际检验分开。没有对第三方产品做付费账号实测，也未用厂商材料证明本产品能提升赢单率。

| 工作时刻 | 参考材料与观察 | 本轮决策与核验 |
|---|---|---|
| 销售从口头意向转到双方计划 | [Salesforce 共同计划](https://www.salesforce.com/blog/sales/mutual-action-plan/)把客户结果、里程碑和责任人放在一张计划中。[GitLab 商机推进手册](https://handbook.gitlab.com/handbook/sales/sales-operating-procedures/facilitate-the-opportunity/)说明销售与解决方案架构师如何组织技术验证。 | 让双方先确认业务目标与时限，再从目标日倒排工作日、责任人与依赖。授权或排期改变后重新取证。用同一个人负责冲突工作、纪要先到期、采购撤回分别验证。 |
| 售前决定是否继续试点 | [AWS 生成式 AI 验证方法](https://docs.aws.amazon.com/prescriptive-guidance/latest/gen-ai-lifecycle-operational-excellence/dev-architecting.html)提供从业务问题到可衡量结果的思路。| 在开始前确定基线、样本编号、失败口径、每层底线、时延和费用。总成功率相同但关键样本从通过变成失败，仍会拦截。复测须沿用原样本与基线。 |
| 从试点切换至交付 | [AWS 分批规划](https://docs.aws.amazon.com/prescriptive-guidance/latest/application-portfolio-assessment-guide/wave-planning.html)、[Azure 渐进式发布](https://learn.microsoft.com/en-us/azure/architecture/framework/operational-excellence/safe-deployments)与 [Argo Rollouts 分析](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/)涉及切换窗口、观察、回滚及未决结果。| 交付和服务共用可复查的批次记录。禁改期、零使用、故障未复核或上一批待验收时保留拦截。记录人工操作的结果，不向客户系统发命令。 |
| 管理者解释预测变动 | [Salesforce Pipeline Inspection](https://help.salesforce.com/s/articleView?id=sales.pipeline_inspection_guidelines.htm&language=en_US&type=5)提供管道检视的参照。[Dynamics 365 历史快照说明](https://learn.microsoft.com/en-us/dynamics365/sales/customize-template-apps)提示了依赖外部历史接口的维护成本。| 保存每次申报和复核。用上一期末为基准分离金额、概率、移期影响。只看当前授权，按币种和期末分别核算。过期、撤权、失联记录停止参与合计。 |
| 本地模型给风险提示排序 | [Ollama 用户反馈](https://github.com/ollama/ollama/issues/10976)是单个故障线索。[Wang 等，Large Language Models are not Fair Evaluators](https://arxiv.org/abs/2305.17926)讨论了评判次序偏差。 | 一次对照使用相同候选的正序和倒序。超时、缺项、首选变化或主题不符时保留规则结果。无论结果如何均不给模型签发权限。 |

## 怎样解释本地模型实验

本机使用 `qwen3.5:0.8b`。中英共 12 道范围内问题涉及滑期、凭据、验证、决策、金额偏差、概率依据。另有两道范围外问题。先通过词典把问题归入主题，再将固定通用问题与四条模板交给本地排序器。比较的是**主题识别后的模板排序**。题库中候选包含正确主题，模型看不到真实项目。此实验不衡量自由问答、未见问题泛化或赢单率。

| 同一组固定题 | 规则命中 | 范围外拒答 | 有效换序对 | 首选变化 | 一致且正确 | 单题最长等待 |
|---|---:|---:|---:|---:|---:|---:|
| 35 秒观察上限 | 12/12 | 2/2 | 12/12 | 12/12 | 0/12 | 14,494 ms |
| 紧接上轮的 2 秒复测 | 12/12 | 2/2 | 12/12 | 12/12 | 0/12 | 1,269 ms |

更早一次 2 秒测试出现一次超时，后续 11 题进入冷却。后一次已预热，不能据此承诺交互时延。两轮都未形成稳定排序增益。保留原生判断为默认，换序意见只作人工核对。将来替换模型，应冻结独立题集，分列冷启动与预热、允许与不允许回答的问题、稳定答错和超时比例，再决定是否启用。模型或权重摘要改变时不得沿用旧结果。

[复测方法](README.md) · [逐项功能及验收](matrix.md)
