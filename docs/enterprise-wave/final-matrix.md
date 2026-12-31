# 第 160 至 200 项逐版核对

[研发原表](../next-wave/README.md) · [隔离实测和待验收项](final.md) · [上一批 50 项](matrix.md)

版本列对应原计划中的交付目标。每行可进入实现、验收说明与具体用例。测试列链接到一个代表用例，测试通过只证明该项覆盖的情形。现场验证、独立软件或生产数据仍有缺口的目标单独注明。


## 工具接管

| 序号 | 开发目标 | 原验收要求 | 已实现与验证范围 | 定位 |
|---:|---|---|---|---|
| 160 | [6.9.0 · 工具退役切换](tools.md) | 停用后历史结果可查看，新请求转原生流程 | 按安装批次核对历史，原文变化即隐藏。停用后新申请重试只入一次人工队列，旧任务不能复活 | [实现](../../scripts/next_wave/enterprise_tools.py) · [用例](../../scripts/next_wave/test_enterprise_tools.py#L326) |

## 跨地区交接

| 序号 | 开发目标 | 原验收要求 | 已实现与验证范围 | 定位 |
|---:|---|---|---|---|
| 161 | [6.10.0 · 语言包校验](region.md) | 缺译或占位符不一致阻止语言包发布 | 拒绝缺键、占位符改变及全不可见译文，简单格式以外需另审 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L67) |
| 162 | [6.11.0 · 双语术语审阅](region.md) | 原文与核准译名同步保留，变更须复核 | 保留上次核准与当前双语稿，变更后须另一人复核 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L96) |
| 163 | [6.12.0 · 本地节假日窗口](region.md) | 按采购地点和工作周重新计算内部截止 | 按采购地点、当地节假日与自定义工作周回算，假日由操作者维护 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L118) |
| 164 | [6.13.0 · 跨地区营业日](region.md) | 分别列客户营业日与交付团队可用日 | 分别显示两地营业日，不将客户工作日当成团队可用日 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L139) |
| 165 | [6.14.0 · 地区金额显示](region.md) | 保留原币及小数精度，切换语言不换算 | 保留原币和小数位，切换显示不触发汇率换算 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L159) |
| 166 | [6.15.0 · 日期解析确认](region.md) | 日月次序不明时必须确认地区 | 歧义日期先存原串，确认地区前阻止发布，保留时区 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L170) |
| 167 | [6.16.0 · 本地采购术语映射](region.md) | 同义词可定位到来源分类和适用范围 | 别名返回来源和适用范围，冲突结果转人工复核 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L185) |
| 168 | [6.17.0 · 地区文档模板](region.md) | 页码、字体、编号按模板出样复验 | 四套地区样张各 90 行可读，中文 3 页，其余 2 页，限受控字体 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L209) |
| 169 | [6.18.0 · 多语种检索试验](region.md) | 同一跨语言题集分别报告召回与错误率 | 12 题中 8 题有唯一目标。中文首位 8/8，英文 7/8，留存未命中 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L230) |
| 170 | [6.19.0 · 跨境伙伴交接](region.md) | 对外版本按地区和项目收件范围生成 | 收件人及授权摘要绑定至 DOCX。示例仅交接范围内两行，无外发 | [实现](../../scripts/next_wave/enterprise_region.py) · [用例](../../scripts/next_wave/test_enterprise_region.py#L245) |

## 项目审阅

| 序号 | 开发目标 | 原验收要求 | 已实现与验证范围 | 定位 |
|---:|---|---|---|---|
| 171 | [6.20.0 · 可调分栏布局](desk.md) | 各分栏支持键盘调整并可恢复默认 | 键盘改变左右分栏并复原，保留中栏可读宽度 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L56) |
| 172 | [6.21.0 · 项目工作区快照](desk.md) | 恢复当前章节和筛选，不恢复已失效内容 | 恢复本标签的章节与筛选，依据变更不恢复旧稿和正文 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L79) |
| 173 | [6.22.0 · 长表锁列与对照](desk.md) | 横向滚动时保留责任人和行标题对应 | 锁定核查项与责任人两列，横滚检验位置，窄屏可换列表 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L92) |
| 174 | [6.23.0 · 跨模块返回路径](desk.md) | 从原文、客户和报价间往返保留焦点 | 在客户、报价、原文和清单之间返回，核验键盘焦点 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L103) |
| 175 | [6.24.0 · 并发草稿冲突](desk.md) | 按字段选择合并，冲突不静默覆盖 | 双标签旧写入返回 409，同字段人工选择，分字段合并后再保存 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L128) |
| 176 | [6.25.0 · 关系图阅读替代](desk.md) | 图谱与键盘列表展示相同节点和风险 | 关系视图与可操作列表逐项对照节点和风险 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L146) |
| 177 | [6.26.0 · 审批意见时间线](desk.md) | 按条款聚合分歧，重复意见可展开 | 按条款归并重复意见，保留各次作者、时序与原文 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L156) |
| 178 | [6.27.0 · 移动端分段阅读](desk.md) | 320 像素英文首要任务三屏可达，完整信息可展开 | 320×568 英文优先任务正常字号在两屏内，保留全文入口 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L187) |
| 179 | [6.28.0 · 动态字号适配](desk.md) | 二倍字号下无操作截断，表格提供列表入口 | 两倍字号下优先区域底部 1395 像素，两个浏览器均无操作截断 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L205) |
| 180 | [6.29.0 · 读屏器状态反馈](desk.md) | 错误、重试和完成不重复播报，焦点可恢复 | 重复操作只更新一次状态区，系统实际朗读尚待验证 | [实现](../../scripts/next_wave/enterprise_desk.py) · [用例](../../scripts/next_wave/test_enterprise_desk.py#L215) |

## 岗位练习

| 序号 | 开发目标 | 原验收要求 | 已实现与验证范围 | 定位 |
|---:|---|---|---|---|
| 181 | [6.30.0 · 岗位首周路径](coach.md) | 按销售、售前、交付和服务分别组织入门任务 | 四岗分别提供入门任务与服务端计时，不以练习代替现场 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L105) |
| 182 | [6.31.0 · 示范与独立模式](coach.md) | 切至独立任务后不再显示参考答案 | 示范与独立题分离，未提交时不下发答案 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L120) |
| 183 | [6.32.0 · 商机筛选同题试验](coach.md) | 先盲评再展示标准，记录错选与漏选 | 先判断后揭示标准，误选和漏选分别记录 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L166) |
| 184 | [6.33.0 · 标书答题同题试验](coach.md) | 以漏掉强制条件和错误承诺分别评分 | 强制条件遗漏与无依据承诺分开计分 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L176) |
| 185 | [6.34.0 · 客户会议模拟](coach.md) | 记录澄清问题覆盖与无证据承诺 | 区分已澄清要求和缺少依据的承诺 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L183) |
| 186 | [6.35.0 · 交付拒收演练](coach.md) | 缺失材料准确返回至原责任人 | 校验退回原因与补件责任人，错误路由列入复盘 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L192) |
| 187 | [6.36.0 · 服务交接演练](coach.md) | 新班次可复述影响、承诺和下次更新时间 | 分别核对影响、承诺与下次更新时间 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L201) |
| 188 | [6.37.0 · 学习曲线跟踪](coach.md) | 重复试题与首次接触分别报告变化 | 将重复练习和首次任务分开，避免熟题成绩冒充迁移效果 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L210) |
| 189 | [6.38.0 · 导师反馈质量](coach.md) | 追踪纠错后在新项目的重复错误 | 追踪导师纠错与后续新任务重复错误 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L234) |
| 190 | [6.39.0 · 匿名试点导出](coach.md) | 只导出授权汇总，小样本组不公开 | 按同意范围汇总，人数不足五人不展示，撤回后重算 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L275) |

## 离线、可靠性与现场验证

| 序号 | 开发目标 | 原验收要求 | 已实现与验证范围 | 定位 |
|---:|---|---|---|---|
| 191 | [6.40.0 · 离线端到端验收](offline.md) | 断开模型、外网和可选记忆后核心链路仍可办理 | 禁网新环境安装 79 项依赖，首访重试仅一条指派，七步业务通过 | [实现](../../scripts/next_wave/enterprise_offline.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L11) |
| 192 | [6.41.0 · 真实文档兼容矩阵](pagination.md) | 同一长标书核查各办公软件分页和目录 | 124 页、120 章、1920 段一致，故意改坏一段能定位。原生 Word 缺书签，WPS 替换字体 | [实现](../../scripts/next_wave/enterprise_pagination.py) · [用例](../../scripts/next_wave/test_enterprise_pagination.py#L8) |
| 193 | [6.42.0 · 移动设备矩阵](devices.md) | 实体手机、桌面 Safari 与系统读屏分别保留证据 | 校验证明绑定与缺件，8 项离线模拟，待三台原生设备实测 | [实现](../../scripts/next_wave/enterprise_devices.py) · [用例](../../scripts/next_wave/test_enterprise_devices.py#L80) |
| 194 | [6.43.0 · 高并发租户隔离](final.md) | 跨企业同编号项目交叉读写不得串数据 | 本地四进程八连接，256 次跨租户读和 256 次写均被阻止 | [实现](../../scripts/next_wave/enterprise_checks.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L90) |
| 195 | [6.44.0 · 数据库长事务回归](final.md) | 连续 1200 笔写入后重连核对明细和版本 | 600 页连续 1200 笔提交零失败，独立重开确认版本 1212、通过页数 600 | [实现](../../scripts/next_wave/enterprise_checks.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L98) |
| 196 | [6.45.0 · 多节点故障切换](final.md) | 模拟失联、重入和网络分区，已确认动作恰好一次 | 提交前故障、确认丢失、重入和竞选，三项业务效果各一次。网络分区为模拟 | [实现](../../scripts/next_wave/enterprise_checks.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L125) |
| 197 | [6.46.0 · 真实模型长稳验证](final.md) | 混合长短请求测等待、失败、降级和资源释放 | 固定同题长短队列，记录等待、回退、资源释放和失败。长稳门槛未通过 | [实现](../../scripts/next_wave/enterprise_soak.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L151) |
| 198 | [6.47.0 · 现场试点收口](coach.md) | 按岗位回收独立完成率、误操作和学习成本 | 24 个合成账号完成 60 次答题，撤回后可见组从四组减至三组。待真人试点 | [实现](../../scripts/next_wave/enterprise_coach.py) · [用例](../../scripts/next_wave/test_enterprise_coach.py#L325) |
| 199 | [6.48.0 · 商业价值复评](capacity.md) | 对照采集成本、线索有效率及已核实组织收益 | 351 条历史公告重放，补检增加两个有效命中及一条误报，实际回款和组织归因待核 | [实现](../../scripts/next_wave/enterprise_value.py) · [用例](../../scripts/next_wave/test_enterprise_value.py#L21) |
| 200 | [6.49.0 · 跨代升级验收](final.md) | 从受支持基线逐站迁移，验明数据、权限和回退 | 两个 SQLite 旧基线冷恢复及再升级，分区包往返保留 27 个附件。待真实跨代全库演练 | [实现](../../scripts/next_wave/enterprise_upgrade.py) · [用例](../../scripts/next_wave/test_enterprise_checks.py#L186) |
