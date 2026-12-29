# 逐版本核对 · 第 201–300 项

[使用与验收](README.md) · [开发前计划](plan.md) · [隔离验证摘要](checks.json)

100 个目标对应 116 个已执行的专项用例。下面按测试函数定位，参数化用例分别计数。提交列指业务实现，工作台集成见 `c649d8b`。各行均为本地候选，未独立发版。


## 商机 · 7.0.0 至 7.24.0

|编号|版本|业务任务|验证关注点|实现|测试位置|通过数|
|---:|---|---|---|---|---|---:|
|201|7.0.0|公告批次入库|批次重放不新增，坏行整体拒绝|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L118](../../scripts/next_wave/test_enterprise_pursuit.py#L118)|1|
|202|7.1.0|可信公告源|核准域名，撤回后停用相应来源|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L138](../../scripts/next_wave/test_enterprise_pursuit.py#L138)|1|
|203|7.2.0|原文定位|保存字符范围并回读，错位拒绝|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L162](../../scripts/next_wave/test_enterprise_pursuit.py#L162)|1|
|204|7.3.0|采购人别名|同主体归并，跨主体冲突阻断|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L182](../../scripts/next_wave/test_enterprise_pursuit.py#L182)|1|
|205|7.4.0|转发与分包|识别转发且同项目不同包不合并|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L198](../../scripts/next_wave/test_enterprise_pursuit.py#L198)|1|
|206|7.5.0|更正追踪|校验修订先后，重审旧依据|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L213](../../scripts/next_wave/test_enterprise_pursuit.py#L213)|1|
|207|7.6.0|公告撤回|保留历史并阻断新交接|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L235](../../scripts/next_wave/test_enterprise_pursuit.py#L235)|1|
|208|7.7.0|截止时间窗|时区对齐后计算剩余时间|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L248](../../scripts/next_wave/test_enterprise_pursuit.py#L248)|1|
|209|7.8.0|行业与地区|分别限定赛道和服务地区|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L262](../../scripts/next_wave/test_enterprise_pursuit.py#L262)|1|
|210|7.9.0|订阅条件|配置必需词、加分项和排除词|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L272](../../scripts/next_wave/test_enterprise_pursuit.py#L272)|1|
|211|7.10.0|匹配解释|显示命中贡献和未纳入原因|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L298](../../scripts/next_wave/test_enterprise_pursuit.py#L298) · [L530](../../scripts/next_wave/test_enterprise_pursuit.py#L530)|2|
|212|7.11.0|误报与漏报反馈|人工复核，支持补选|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L309](../../scripts/next_wave/test_enterprise_pursuit.py#L309) · [L542](../../scripts/next_wave/test_enterprise_pursuit.py#L542)|2|
|213|7.12.0|规则对照|同批标签下比较误报和漏报|[16badcd](../../scripts/next_wave/enterprise_pursuit_feed.py)|[L325](../../scripts/next_wave/test_enterprise_pursuit.py#L325)|1|
|214|7.13.0|指派责任人|变更负责人时收回旧权限|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L346](../../scripts/next_wave/test_enterprise_pursuit.py#L346)|1|
|215|7.14.0|认领退回|本人接单，退回须有原因|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L359](../../scripts/next_wave/test_enterprise_pursuit.py#L359)|1|
|216|7.15.0|逾期升级|超时升级且不重复派发|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L375](../../scripts/next_wave/test_enterprise_pursuit.py#L375) · [L569](../../scripts/next_wave/test_enterprise_pursuit.py#L569)|2|
|217|7.16.0|跟进行动|记录计划、日期与办理结果|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L391](../../scripts/next_wave/test_enterprise_pursuit.py#L391)|1|
|218|7.17.0|决策角色|核实业务、技术、采购角色依据|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L401](../../scripts/next_wave/test_enterprise_pursuit.py#L401)|1|
|219|7.18.0|决策分歧|保留冲突及解决依据|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L412](../../scripts/next_wave/test_enterprise_pursuit.py#L412)|1|
|220|7.19.0|首访提纲|按缺项生成澄清问题|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L448](../../scripts/next_wave/test_enterprise_pursuit.py#L448)|1|
|221|7.20.0|回答记录|核实答复来源和未确认事项|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L457](../../scripts/next_wave/test_enterprise_pursuit.py#L457) · [L610](../../scripts/next_wave/test_enterprise_pursuit.py#L610)|2|
|222|7.21.0|承诺边界|阻止越权或无依据承诺进入申请|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L468](../../scripts/next_wave/test_enterprise_pursuit.py#L468)|1|
|223|7.22.0|资格核对|逐项检查需求、决策、预算、期限与准入|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L478](../../scripts/next_wave/test_enterprise_pursuit.py#L478)|1|
|224|7.23.0|应标复审|独立审核和退回补正|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L494](../../scripts/next_wave/test_enterprise_pursuit.py#L494) · [L598](../../scripts/next_wave/test_enterprise_pursuit.py#L598)|2|
|225|7.24.0|转入应标|绑定标包、负责人、授权与现行版本|[16badcd](../../scripts/next_wave/enterprise_pursuit.py)|[L510](../../scripts/next_wave/test_enterprise_pursuit.py#L510) · [L552](../../scripts/next_wave/test_enterprise_pursuit.py#L552)|2|

## 应标 · 7.25.0 至 7.49.0

|编号|版本|业务任务|验证关注点|实现|测试位置|通过数|
|---:|---|---|---|---|---|---:|
|226|7.25.0|商机转入|绑定上游有效商机，区分独立项目|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L138](../../scripts/next_wave/test_enterprise_response.py#L138)|1|
|227|7.26.0|参投会审|非本人复核准入清单|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L152](../../scripts/next_wave/test_enterprise_response.py#L152)|1|
|228|7.27.0|标包划分|分包维护截止时间和金额上限|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L161](../../scripts/next_wave/test_enterprise_response.py#L161) · [L463](../../scripts/next_wave/test_enterprise_response.py#L463)|2|
|229|7.28.0|原文登记|核对页码、摘要和条文|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L174](../../scripts/next_wave/test_enterprise_response.py#L174)|1|
|230|7.29.0|条款拆分|区分强制、评分和说明，引用原句|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L182](../../scripts/next_wave/test_enterprise_response.py#L182)|1|
|231|7.30.0|合规矩阵|逐包汇总覆盖率与阻断项|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L193](../../scripts/next_wave/test_enterprise_response.py#L193)|1|
|232|7.31.0|撰写与复核分工|撤权后不得继续原任务|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L205](../../scripts/next_wave/test_enterprise_response.py#L205)|1|
|233|7.32.0|证明台账|登记证明编号、有效期及材料依据|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L216](../../scripts/next_wave/test_enterprise_response.py#L216)|1|
|234|7.33.0|证明关联|阻止跨包串用，过期重新检查|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L224](../../scripts/next_wave/test_enterprise_response.py#L224)|1|
|235|7.34.0|投标澄清|明确责任与关闭依据|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L236](../../scripts/next_wave/test_enterprise_response.py#L236)|1|
|236|7.35.0|补遗局部重审|精确定位受影响条款|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L250](../../scripts/next_wave/test_enterprise_response.py#L250)|1|
|237|7.36.0|应答草稿|保留版本，拒绝旧版覆盖|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L262](../../scripts/next_wave/test_enterprise_response.py#L262)|1|
|238|7.37.0|原文比对|核对证明和条款快照|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L271](../../scripts/next_wave/test_enterprise_response.py#L271)|1|
|239|7.38.0|意见返工|填退回理由，返工后再审|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L280](../../scripts/next_wave/test_enterprise_response.py#L280)|1|
|240|7.39.0|偏离申请|明确替代方案及例外|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L294](../../scripts/next_wave/test_enterprise_response.py#L294)|1|
|241|7.40.0|承诺清单|绑定责任、范围|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L308](../../scripts/next_wave/test_enterprise_response.py#L308)|1|
|242|7.41.0|承诺授权|复核后方可使用，撤权阻断|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L317](../../scripts/next_wave/test_enterprise_response.py#L317)|1|
|243|7.42.0|分项报价|校验币种和金额限制|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L325](../../scripts/next_wave/test_enterprise_response.py#L325)|1|
|244|7.43.0|价格会签|改价使原复核失效|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L339](../../scripts/next_wave/test_enterprise_response.py#L339)|1|
|245|7.44.0|分包截止提示|按时区判断，过期阻断|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L349](../../scripts/next_wave/test_enterprise_response.py#L349) · [L421](../../scripts/next_wave/test_enterprise_response.py#L421) · [L497](../../scripts/next_wave/test_enterprise_response.py#L497)|3|
|246|7.45.0|组卷冻结|绑定条款、承诺和价格版本|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L360](../../scripts/next_wave/test_enterprise_response.py#L360)|1|
|247|7.46.0|双人放行|两人分开操作，签前重新检查|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L371](../../scripts/next_wave/test_enterprise_response.py#L371)|1|
|248|7.47.0|内部移交清单|仅允许当前有效成果导出|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L383](../../scripts/next_wave/test_enterprise_response.py#L383)|1|
|249|7.48.0|交付签收|指定接收人核对才可转交|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L396](../../scripts/next_wave/test_enterprise_response.py#L396)|1|
|250|7.49.0|撤回放行|停止下游引用，保留审计|[c1035ae](../../scripts/next_wave/enterprise_response.py)|[L411](../../scripts/next_wave/test_enterprise_response.py#L411)|1|

## 履约 · 8.0.0 至 8.24.0

|编号|版本|业务任务|验证关注点|实现|测试位置|通过数|
|---:|---|---|---|---|---|---:|
|251|8.0.0|承诺接管|核对上游来源及失效状态|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L85](../../scripts/next_wave/test_enterprise_fulfil.py#L85)|1|
|252|8.1.0|交付对口人|验证履约和服务岗位授权|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L108](../../scripts/next_wave/test_enterprise_fulfil.py#L108)|1|
|253|8.2.0|材料清点|按承诺核对凭据、责任和期限|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L119](../../scripts/next_wave/test_enterprise_fulfil.py#L119)|1|
|254|8.3.0|拒收退回|仅缺项返回原岗|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L138](../../scripts/next_wave/test_enterprise_fulfil.py#L138)|1|
|255|8.4.0|补件再送|保留原件与复核轮次|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L148](../../scripts/next_wave/test_enterprise_fulfil.py#L148)|1|
|256|8.5.0|交付基线|接收方独立锁定有效材料|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L160](../../scripts/next_wave/test_enterprise_fulfil.py#L160)|1|
|257|8.6.0|逐项验收|结果与承诺、复验依据关联|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L171](../../scripts/next_wave/test_enterprise_fulfil.py#L171)|1|
|258|8.7.0|验收异议|拒绝项指定返修，独立核销|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L181](../../scripts/next_wave/test_enterprise_fulfil.py#L181)|1|
|259|8.8.0|变更拟议|对比范围、工期和成本|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L199](../../scripts/next_wave/test_enterprise_fulfil.py#L199)|1|
|260|8.9.0|变更会签|双岗确认，仅受影响项失效|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L211](../../scripts/next_wave/test_enterprise_fulfil.py#L211)|1|
|261|8.10.0|客户验收|未完成或存在变更不放行|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L226](../../scripts/next_wave/test_enterprise_fulfil.py#L226)|1|
|262|8.11.0|服务日历|保留时区、工作周和休息日|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L238](../../scripts/next_wave/test_enterprise_fulfil.py#L238)|1|
|263|8.12.0|工单时限|按等级推算首响与恢复期限|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L263](../../scripts/next_wave/test_enterprise_fulfil.py#L263)|1|
|264|8.13.0|首响记录|及时、超期分开呈现|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L274](../../scripts/next_wave/test_enterprise_fulfil.py#L274)|1|
|265|8.14.0|等待客户|凭据与暂停上限约束|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L286](../../scripts/next_wave/test_enterprise_fulfil.py#L286)|1|
|266|8.15.0|恢复计时|扣除营业时间内的有效等待|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L302](../../scripts/next_wave/test_enterprise_fulfil.py#L302)|1|
|267|8.16.0|超时升级|触线才允许派发，避免重复|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L317](../../scripts/next_wave/test_enterprise_fulfil.py#L317)|1|
|268|8.17.0|跨班交接|交接内容由接班人员复核|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L331](../../scripts/next_wave/test_enterprise_fulfil.py#L331)|1|
|269|8.18.0|修复与复验|区分修复、复测与退回|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L350](../../scripts/next_wave/test_enterprise_fulfil.py#L350)|1|
|270|8.19.0|客户确认|客户凭据和独立确认缺一不可|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L362](../../scripts/next_wave/test_enterprise_fulfil.py#L362)|1|
|271|8.20.0|工单重开|同案复发另起计时周期|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L371](../../scripts/next_wave/test_enterprise_fulfil.py#L371)|1|
|272|8.21.0|履约复盘|区分超时、等待与返修|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L382](../../scripts/next_wave/test_enterprise_fulfil.py#L382)|1|
|273|8.22.0|经验提炼|从已闭环事实归纳经验|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L402](../../scripts/next_wave/test_enterprise_fulfil.py#L402)|1|
|274|8.23.0|经验准入|经独立复核才能进入经验库|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L411](../../scripts/next_wave/test_enterprise_fulfil.py#L411)|1|
|275|8.24.0|经验撤回|重开、权限变化或撤回即停止复用|[60ac1f5](../../scripts/next_wave/enterprise_fulfil.py)|[L426](../../scripts/next_wave/test_enterprise_fulfil.py#L426)|1|

## 经验 · 8.25.0 至 8.49.0

|编号|版本|业务任务|验证关注点|实现|测试位置|通过数|
|---:|---|---|---|---|---|---:|
|276|8.25.0|履约经验采纳|由当前项目已复核履约快照生成经验候选|[b684749](../../scripts/next_wave/enterprise_library.py)|[L64](../../scripts/next_wave/test_enterprise_library.py#L64)|1|
|277|8.26.0|自主摘录|手工来源须准确匹配引文和字符位置|[b684749](../../scripts/next_wave/enterprise_library.py)|[L87](../../scripts/next_wave/test_enterprise_library.py#L87)|1|
|278|8.27.0|发布前检查|识别敏感标识、不可见文本及可疑指令|[b684749](../../scripts/next_wave/enterprise_library.py)|[L106](../../scripts/next_wave/test_enterprise_library.py#L106)|5|
|279|8.28.0|内容改版|保留已审旧版和待审新版，拒绝并发覆盖|[b684749](../../scripts/next_wave/enterprise_library.py)|[L110](../../scripts/next_wave/test_enterprise_library.py#L110)|1|
|280|8.29.0|经验会审|经另一位项目成员复核才能发布，可退修|[b684749](../../scripts/next_wave/enterprise_library.py)|[L128](../../scripts/next_wave/test_enterprise_library.py#L128)|1|
|281|8.30.0|撤回与时效|逐次复查来源、到期、授权与撤回|[b684749](../../scripts/next_wave/enterprise_library.py)|[L138](../../scripts/next_wave/test_enterprise_library.py#L138) · [L426](../../scripts/next_wave/test_enterprise_library.py#L426)|2|
|282|8.31.0|跨项目借鉴|仅同空间、同区域、同时有权的项目间按需读取已核内容|[b684749](../../scripts/next_wave/enterprise_library.py)|[L146](../../scripts/next_wave/test_enterprise_library.py#L146)|1|
|283|8.32.0|口语检索|以中英文术语、词频与短语匹配联合排序并解释命中|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L169](../../scripts/next_wave/test_enterprise_library.py#L169)|1|
|284|8.33.0|精确检索|保留带引号的必需短语与排除词|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L175](../../scripts/next_wave/test_enterprise_library.py#L175)|1|
|285|8.34.0|岗位场景|按行业和岗位过滤，切换不混用建议|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L186](../../scripts/next_wave/test_enterprise_library.py#L186)|1|
|286|8.35.0|冲突处理|相反结论并列展示，不合并成肯定建议|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L194](../../scripts/next_wave/test_enterprise_library.py#L194) · [L446](../../scripts/next_wave/test_enterprise_library.py#L446)|2|
|287|8.36.0|原文回查|定位当前有效来源片段，失效链接拒绝复用|[b684749](../../scripts/next_wave/enterprise_library.py)|[L206](../../scripts/next_wave/test_enterprise_library.py#L206)|1|
|288|8.37.0|引用到行动|保存本人下一步及所依据的确切版本，过期阻断|[b684749](../../scripts/next_wave/enterprise_library.py)|[L214](../../scripts/next_wave/test_enterprise_library.py#L214)|1|
|289|8.38.0|采纳效果|记录有帮助或不适用的原因和可验证结果|[b684749](../../scripts/next_wave/enterprise_library.py)|[L222](../../scripts/next_wave/test_enterprise_library.py#L222)|1|
|290|8.39.0|复审队列|按负反馈、即将过期、失效出处列出待复核项|[b684749](../../scripts/next_wave/enterprise_library.py)|[L232](../../scripts/next_wave/test_enterprise_library.py#L232)|1|
|291|8.40.0|检索诊断|冻结同题正负例，对照字面匹配和增强检索，单列错用率|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L243](../../scripts/next_wave/test_enterprise_library.py#L243)|1|
|292|8.41.0|上下文预算|限定请求字节、引用数量和输出预留，整条舍弃不过度截断|[b684749](../../scripts/next_wave/enterprise_recall.py)|[L252](../../scripts/next_wave/test_enterprise_library.py#L252)|1|
|293|8.42.0|真实回执核对|对本地实验回执按来源指纹校验，保留失败与实际样本量|[b684749](../../scripts/next_wave/enterprise_quality.py)|[L289](../../scripts/next_wave/test_enterprise_library.py#L289)|1|
|294|8.43.0|拥塞保护|排队上限、熔断与恢复试探，超时返回规则结果|[b684749](../../scripts/next_wave/enterprise_quality.py)|[L302](../../scripts/next_wave/test_enterprise_library.py#L302) · [L468](../../scripts/next_wave/test_enterprise_library.py#L468)|2|
|295|8.44.0|候选输出复核|拒绝越界字段、无效引用和不受支持的承诺|[b684749](../../scripts/next_wave/enterprise_quality.py)|[L334](../../scripts/next_wave/test_enterprise_library.py#L334)|1|
|296|8.45.0|模型对照准入|长短样本分开比较规则收益、关键漏项和延时，禁止自动签发|[b684749](../../scripts/next_wave/enterprise_quality.py)|[L348](../../scripts/next_wave/test_enterprise_library.py#L348)|1|
|297|8.46.0|项目进度|汇合各环节当前状态和下一步，直接定位项目模块|[c649d8b](../../scripts/next_wave/enterprise_chain.py)|[L357](../../scripts/next_wave/test_enterprise_library.py#L357)|1|
|298|8.47.0|跨阶段复查|前置变动时终止旧交接，授权重授不恢复旧状态|[b684749](../../scripts/next_wave/enterprise_chain.py)|[L367](../../scripts/next_wave/test_enterprise_library.py#L367)|1|
|299|8.48.0|分代备份|新模块纳入分区，旧端拒绝丢失新版内容|[b684749](../../scripts/next_wave/enterprise_ops.py)|[L386](../../scripts/next_wave/test_enterprise_library.py#L386)|1|
|300|8.49.0|逐代恢复演练|从旧分区逐级转换、落库和回退，拒绝覆盖新增记录|[b684749](../../scripts/next_wave/enterprise_upgrade.py)|[L405](../../scripts/next_wave/test_enterprise_library.py#L405)|1|
