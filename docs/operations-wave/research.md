# 本批取舍与验证方法

[上一批边界](../field-wave/README.md) · [逐项目标](plan.md)

## 将不同产品解决的问题分开

- [Salesforce 工作队列](https://help.salesforce.com/s/articleView?id=sales.hvs_user_intro.htm&language=en_US&type=5)把销售的电话、邮件、任务按优先级组织在一起，[Gong 项目看板](https://help.gong.io/docs/how-to-create-deal-boards)则按使用者关注的成交日、续约日和风险信号形成不同视图。Anti-FOMO 的销售与服务人员共用一个项目，所以下一步要能直接切换到具体项目与岗位环节，并区分经办和复核。验证时让同一人分别承担两种责任。
- [Dynamics 365 商机评分](https://learn.microsoft.com/en-us/dynamics365/sales/work-predictive-opportunity-scoring)展示影响因素，[Gainsight 续约评分](https://support.gainsight.com/v1/docs/data-science-scores-in-renewal-center)使用多种活动和反馈信号。本地缺少足够的历史成交与流失标签，不生成未经校准的概率。售前比较客户条件及缺失证据，服务岗单独核验使用量、有效采纳、服务故障和周期口径。把维持现状与缩减范围作为有效备选。
- [飞书功能更新](https://www.feishu.cn/hc/zh-CN/articles/360043073734-%E9%A3%9E%E4%B9%A6%E5%8A%9F%E8%83%BD%E5%8F%98%E5%8C%96%E8%B7%AF%E5%BE%84)展示关联数据、表单及多端查看的结合。本轮在已有项目上提供直接跳转、筛选和会话回看。到期按读取时刻计算，不增加桌面操作、定时任务或对外通知。

## 本地模型的故障影响谁

- [Open WebUI 的知识库选择讨论](https://github.com/open-webui/open-webui/issues/32845)表明用户对自动检索的预期存在分歧。[Dify 的检索说明](https://docs.dify.ai/en/cloud/use-dify/nodes/knowledge-retrieval)将元数据约束用于缩小检索范围。涉及不同客户时先按当前授权筛选，再让操作者指定发送给本地排序的条目。验证空选择、撤权、冲突条目和过期摘要。
- [Dify 的重排超时反馈](https://github.com/langgenius/dify/issues/30871)及 [Ollama 队列说明](https://github.com/ollama/ollama/blob/main/docs/faq.mdx)提示模型调用可能拉长整个工作流。让模型只调整候选次序，超时继续展示规则结果。按 [Ollama 结构化输出](https://docs.ollama.com/capabilities/structured-outputs)约束编号，并再次核实编号、重复及范围。分开报告格式正确、选对和越权。
- 公开文档用于选择设计方向，社区反馈是个案。没有同一批付费客户的跨产品试验，不能由这些材料推定赢单率、效率收益或竞品优劣。

## 验收顺序

每个目标用 Python 验证业务判断或恢复不变量，跨岗部分通过合成账号和隔离数据库调用实际路由。浏览器覆盖新增页面在明暗主题、窄屏、刷新与换岗时的实际操作。对新增公开数据入口核对原始返回和不完整输入，避免把接口不可达记为零条商机。最后从实际提交重新应用差异并比较文件树。
