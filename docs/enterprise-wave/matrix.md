# 从 5.9.0 到 6.8.0 的 50 个交付目标

顺序、版本及原验收条件沿用[原计划](../next-wave/README.md)。所有行均有本地实现与通过的隔离用例。测试链接定位到该项的首个用例，相关参数化用例计入同一次专项回归。5.47.0 另有[禁网安装与首访实测](offline.md)。

这些目标合并交付到[候选操作台](README.md)。各领域提交还需配合 30fdfca 的集成层使用。下表不代表生产验收、正式版本或外部服务已开通。见[回执摘要](checks.json)。

|编号|目标|功能|计划验收条件|已验证的行为及限制|用例入口|实现提交|
|---:|---|---|---|---|---|---|
|110|5.9.0|跨企业纠纷处理|冻结争议版本并保留复核和解决记录|伙伴按标包冻结已审 PDF。主办方提出保留或更换，伙伴复核一致后解冻。支持随时撤回|[伙伴](../../scripts/next_wave/test_partner_files.py#L203)|c434787|
|111|5.10.0|客户主数据映射|组织合并后别名与外部 ID 可追溯|外部编号沿合并路径可查，历史收入留在原合同|[专项](../../scripts/next_wave/test_enterprise_crm.py#L51)|f33690a|
|112|5.11.0|CRM 差异预检|字段缺失、类型变化和多值覆盖逐项提示|对照缺失字段、类型变化和多值风险，样本值不进入业务记录|[专项](../../scripts/next_wave/test_enterprise_crm.py#L76)|f33690a|
|113|5.12.0|只读联调向导|显示连接范围及脱敏样本，拒绝写权限探测|仅允许列明的只读查询，拒绝密钥、额外权限及错误区域|[专项](../../scripts/next_wave/test_enterprise_crm.py#L100)|f33690a|
|114|5.13.0|增量游标恢复|中断重读同一页不重复生成商机|按页核对游标与内容，重读同页不增加商机|[专项](../../scripts/next_wave/test_enterprise_crm.py#L119)|f33690a|
|115|5.14.0|外部删除隔离|CRM 删除不会直接抹除已签发材料|隔离外部删除并保留签发关联，过时的提案无法继续|[专项](../../scripts/next_wave/test_enterprise_crm.py#L146)|f33690a|
|116|5.15.0|双向同步提案|按字段提交变更预览，未经确认无写入|明确更新方向和修订，由另一名责任人核对，不触发外写|[专项](../../scripts/next_wave/test_enterprise_crm.py#L166)|f33690a|
|117|5.16.0|冲突责任矩阵|按客户归属找到双边数据责任人|双边各指定活跃编辑，重新授予角色后必须重分配|[专项](../../scripts/next_wave/test_enterprise_crm.py#L197)|f33690a|
|118|5.17.0|回写重试确认|连接中断后先查真实结果再决定是否重试|按项目查只读 SQLite 回执镜像。导出副本无法决定重发，未接第三方租户|[专项](../../scripts/next_wave/test_enterprise_crm.py#L218)|f33690a|
|119|5.18.0|客户去重工作台|关联企业保留独立合同和历史收入|复核关联企业和疑似重复档案，修订后重新核对|[专项](../../scripts/next_wave/test_enterprise_crm.py#L281)|f33690a|
|120|5.19.0|管道差异账|逐阶段比对最终数量、金额和漏同步记录|按阶段与原币分别核对，揭示金额相抵下的缺失记录|[专项](../../scripts/next_wave/test_enterprise_crm.py#L295)|f33690a|
|121|5.20.0|按授权报价|超折扣、低毛利及超周期分别送审|报价提交时固定授权规则和送审路径，校验阈值边界与重复产品|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L58)|f33690a|
|122|5.21.0|会签规则模拟|新规则只作用于模拟订单，可导出变化|模拟规则在订单副本上运行，可下载会签项变化|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L87)|f33690a|
|123|5.22.0|承诺条款红线|超出标准服务范围自动转交指定会签人|非标服务进入指定复核人队列，撤权后不得沿用结论|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L107)|f33690a|
|124|5.23.0|合同变更差额|变更前后数量、金额和交付日期逐项对应|从保存的前版回读对照，拒绝过期版本|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L136)|f33690a|
|125|5.24.0|里程碑开票条件|部分验收按已确认比例分配，超额暂停|按累计比例扣减已开金额，额度边界只提供试算|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L156)|f33690a|
|126|5.25.0|银行流水复核队列|只读结果可交接给另一人核对凭证|分离交接与复核身份，重新指派后旧权限失效|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L186)|f33690a|
|127|5.26.0|分笔到账匹配|同币种多笔到账可核算未清金额但不自动过账|分笔累计原币未清金额，超额进入待处理|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L223)|f33690a|
|128|5.27.0|跨币种折算审阅|汇率来源、时点、费用分离显示|保留汇率依据、来源时间和费用，不跨币种抵消|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L242)|f33690a|
|129|5.28.0|退款与冲正追溯|每笔冲正回链原始流水，合计不得超过原额|验证原流水、币种和累计冲正上限，拒绝错链|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L257)|f33690a|
|130|5.29.0|账期关账检查|关账前输出未确认、跨期及重复流水|汇总未确认、跨期、重复与余额异常，不执行关账|[专项](../../scripts/next_wave/test_enterprise_commerce.py#L280)|f33690a|
|131|5.30.0|售前支持排期|技能和可用工时联合匹配，超时无人接单升级|按技能、负载和可用窗口匹配，由本人接单，超时显示升级|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L56)|02f5ba3|
|132|5.31.0|项目资源冲突|并行项目分配超过上限显示具体冲突时间|定位超额重叠的具体时间段，其他项目使用脱敏忙时|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L78)|02f5ba3|
|133|5.32.0|交付计划模拟|资源调整后对比基线工期和关键里程碑|调整资源后比较基线与里程碑，标记缺失的前置条件|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L95)|02f5ba3|
|134|5.33.0|服务成本归因|人日、差旅和外包成本均可追至项目及期间|按月追溯项目人工、差旅和外包费用，限制工时边界|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L115)|02f5ba3|
|135|5.34.0|变更毛利推演|独立比较原合同、待签变更和最终确认口径|独立核对变更依据，分开呈现未签与已确认的收益|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L142)|02f5ba3|
|136|5.35.0|客户成功健康度|分开呈现验收、故障和使用反馈依据|拆分验收、事件和反馈证据，独立复核后使用|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L183)|02f5ba3|
|137|5.36.0|续费协作分工|商务、服务和交付共享到期前责任清单|分配三岗责任，依据改变后必须重新确认|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L198)|02f5ba3|
|138|5.37.0|增购建议校验|仅基于已核业务缺口生成，排除未授权材料|核验缺口、有效期限与授权状态，撤权即停止推荐|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L217)|02f5ba3|
|139|5.38.0|组织收益对照|按相同规模和人员资历匹配试点项目|按规模与人员资历登记可比项目，防止覆盖配对。仅合成观测|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L235)|02f5ba3|
|140|5.39.0|收益敏感性分析|改变缺测及人工成本假设后展示上下界|缺测和工时成本变化下重算收益区间，不修改历史观测|[专项](../../scripts/next_wave/test_enterprise_capacity.py#L262)|02f5ba3|
|141|5.40.0|租户数据导出|每个导出包可独立核对来源和附件|核验授权空间的商机来源、五类候选记录及登记附件，不含主系统全库|[专项](../../scripts/next_wave/test_enterprise_ops.py#L90)|02f5ba3|
|142|5.41.0|恢复时间演练|按数据规模记录恢复时长与实际缺口|写入新 SQLite 库并逐项回读，两轮均定位到预置差异|[专项](../../scripts/next_wave/test_enterprise_ops.py#L182)|02f5ba3|
|143|5.42.0|分区只读切换|维护期间可查已授权资料，所有写入明确拒绝|项目分区切换为只读后，允许查询与演练，拦截候选业务变更|[专项](../../scripts/next_wave/test_enterprise_ops.py#L218)|02f5ba3|
|144|5.43.0|消息积压预警|按优先级显示等待时长和重试积压|按优先级显示等待、重试与告警，需主动查询|[专项](../../scripts/next_wave/test_enterprise_ops.py#L237)|02f5ba3|
|145|5.44.0|长任务失联处理|节点租约过期后单次接管，不重复提交|并发领取一人成功、一人冲突，旧租约无法提交|[专项](../../scripts/next_wave/test_enterprise_ops.py#L259)|02f5ba3|
|146|5.45.0|任务权限继承检查|提交与执行之间撤权必须终止任务|创建、领取和提交时重检岗位、授权版本及文档摘要|[专项](../../scripts/next_wave/test_enterprise_ops.py#L303)|02f5ba3|
|147|5.46.0|操作日志脱敏|错误与诊断中排除文档原文和个人标识|诊断仅记录限定的状态码和计数，业务备份仍含原文|[专项](../../scripts/next_wave/test_enterprise_ops.py#L329)|02f5ba3|
|148|5.47.0|离线安装清单|断网安装后可完成首访至交付全流程|断网安装 79 个依赖，首访重试后仅留一个售前任务，交付及首响均成功|[专项](../../scripts/next_wave/test_enterprise_offline.py#L133)|891237b|
|149|5.48.0|多区域部署演练|不同区域的文档检索和日志互不可读|SG 与 GB 逻辑分区拒绝互读文档与日志，未做跨机房实测|[专项](../../scripts/next_wave/test_enterprise_ops.py#L356)|02f5ba3|
|150|5.49.0|自动化动作兼容检查|盘点旧插件的参数、读写权限与人工确认点|只盘点旧工具清单、参数与权限，禁止旧接口执行|[专项](../../scripts/next_wave/test_enterprise_tools.py#L70)|30fdfca|
|151|6.0.0|受控工具协议二代|废弃未声明权限的调用，提供原插件转换与回退|管理员转换和回退，拒绝未声明的字段与权限|[专项](../../scripts/next_wave/test_enterprise_tools.py#L84)|30fdfca|
|152|6.1.0|工具输入预览|只展示授权字段，可删除非必要上下文|删除可选字段后，预览与后续草稿均不携带该字段|[专项](../../scripts/next_wave/test_enterprise_tools.py#L120)|30fdfca|
|153|6.2.0|操作预算控制|超时、次数及本机内存分别限流|分别校验时长、次数及进程内存读数，恢复时不重置次数|[专项](../../scripts/next_wave/test_enterprise_tools.py#L144)|30fdfca|
|154|6.3.0|外部访问声明|离线模式默认拒绝外部发送并列出依赖|展示外部依赖并默认离线阻断，无外部调用|[专项](../../scripts/next_wave/test_enterprise_tools.py#L175)|30fdfca|
|155|6.4.0|无副作用试跑|涉及合同、签发和对客动作只生成草案|合同、签发和客户操作均停留在待复核草稿|[专项](../../scripts/next_wave/test_enterprise_tools.py#L192)|30fdfca|
|156|6.5.0|中断恢复检查|恢复前重读权限与最新项目状态|重新读取身份、来源、版本及授权。工具重装不能复活旧任务|[专项](../../scripts/next_wave/test_enterprise_tools.py#L206)|30fdfca|
|157|6.6.0|子任务证据链|每一步结果可回到原始证据及工具版本|逐步追溯字段原文位置和工具版本，来源变化时隐藏过期片段|[专项](../../scripts/next_wave/test_enterprise_tools.py#L248)|30fdfca|
|158|6.7.0|人工审批边界|模型无法充当审批人或签发人|由其他管理员以登录身份复核，拒绝自审与冒名，不赋予签发权|[专项](../../scripts/next_wave/test_enterprise_tools.py#L279)|30fdfca|
|159|6.8.0|错误建议复盘|按误引、错算、越权和过时分类纠正|误引、错算、越权和过时分别留存纠正动作与原摘要|[专项](../../scripts/next_wave/test_enterprise_tools.py#L307)|30fdfca|
