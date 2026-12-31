# 第 901–950 项开发与验收映射

每项对应一个研发目标和一个主测试。运行结果与试用范围见[本轮说明](README.md)。

[交接解析](../../scripts/next_wave/enterprise_obligations23.py)按分句提取经办岗位、业务对象和前置条件。[任务记录](../../scripts/next_wave/enterprise_obligations23_state.py)只在本次请求内更新。报价和估算共用工作量估算标签。工单编号和材料名只用于匹配，不写入界面证据。证据最多返回 32 条，保留任务类型、岗位、初始分句、最近分句、状态和条件类别。

只按明确的岗位视角筛选。无法唯一归属的回执不会批量销项。无法识别的经办人显示为未指定。词表和分句规则仍可能漏掉陌生对象或隐含指代。合成题验证覆盖所列情形，不能代替实际项目的交接签收。

|序号|目标版本|功能|验收条件|回归入口|
|---:|---|---|---|---|
|901|23.0.0|分项归属|同岗两项测算分别保留首次分句和当前状态|[test_2300_owner_per_object](../../scripts/next_wave/test_enterprise_obligations23.py#L25)|
|902|23.1.0|转出岗匹配|同一任务由两岗独立承担时仅移交指定岗的记录|[test_2301_source_scoped_move](../../scripts/next_wave/test_enterprise_obligations23.py#L36)|
|903|23.2.0|转交歧义|两岗各有同类待办时无来源的单项转交不覆盖双方|[test_2302_unqualified_transfer](../../scripts/next_wave/test_enterprise_obligations23.py#L44)|
|904|23.3.0|整批转交|明确全部转交时保留每项独立的起始位置|[test_2303_aggregate_move](../../scripts/next_wave/test_enterprise_obligations23.py#L50)|
|905|23.4.0|过期转交|第二次转交的发起岗已失去该任务时保留首次接手人|[test_2304_stale_sender](../../scripts/next_wave/test_enterprise_obligations23.py#L59)|
|906|23.5.0|附条件改派|条件与后续结果分句都不能直接改变当前经办人|[test_2305_hypothetical_assignment](../../scripts/next_wave/test_enterprise_obligations23.py#L66)|
|907|23.6.0|拒绝接手|明确拒绝转交后继续保留原岗位和原分句|[test_2306_transfer_refusal](../../scripts/next_wave/test_enterprise_obligations23.py#L73)|
|908|23.7.0|外部转回|外部接管期间从内部待办移除，转回指定岗时恢复|[test_2307_external_takeback](../../scripts/next_wave/test_enterprise_obligations23.py#L80)|
|909|23.8.0|本人接回|只在明确交给本人时才用查看岗位解析接手人|[test_2308_speaker_assignment](../../scripts/next_wave/test_enterprise_obligations23.py#L90)|
|910|23.9.0|联合岗位视角|只看两岗时保留两岗任务并排除第三岗|[test_2309_joint_focus](../../scripts/next_wave/test_enterprise_obligations23.py#L98)|
|911|23.10.0|重新询价|暂停后重新索价恢复估价，增购意向不推定免费扩项|[test_2310_quote_without_scope](../../scripts/next_wave/test_enterprise_obligations23.py#L104)|
|912|23.11.0|旧表重算|沿用历史报价底稿和按新规模核价可在同一分句成立|[test_2311_reprice_existing_sheet](../../scripts/next_wave/test_enterprise_obligations23.py#L111)|
|913|23.12.0|报价材料|索取旧报价模板不产生新的计价任务|[test_2312_asset_only](../../scripts/next_wave/test_enterprise_obligations23.py#L118)|
|914|23.13.0|已交稿后追版|交稿和拒绝新版本结束原测算，明确重报可恢复|[test_2313_quote_after_closure](../../scripts/next_wave/test_enterprise_obligations23.py#L125)|
|915|23.14.0|交稿与派工|把测算交给某岗负责仍待测算，提交结果才结项|[test_2314_price_assignment_is_not_receipt](../../scripts/next_wave/test_enterprise_obligations23.py#L132)|
|916|23.15.0|预计交稿|未来的提交承诺不关闭已分配的报价|[test_2315_no_optimistic_promise](../../scripts/next_wave/test_enterprise_obligations23.py#L139)|
|917|23.16.0|询价单独撤销|撤销报价后仍保留明确要求整理的历史材料|[test_2316_cancel_quote_only](../../scripts/next_wave/test_enterprise_obligations23.py#L146)|
|918|23.17.0|部分换新|同岗同时复用两种材料，重写其中一份不影响另一份|[test_2317_replace_one_asset](../../scripts/next_wave/test_enterprise_obligations23.py#L152)|
|919|23.18.0|底稿停用|取消旧材料沿用不撤销另行安排的报价|[test_2318_cancel_reuse_without_quote](../../scripts/next_wave/test_enterprise_obligations23.py#L159)|
|920|23.19.0|计价前提|续服估价、旧清单和未确认数量三项并存|[test_2319_costed_service_and_gate](../../scripts/next_wave/test_enterprise_obligations23.py#L165)|
|921|23.20.0|撤销撤回|明确取消刚才的撤回决定时按原任务恢复|[test_2320_undo_withdrawal](../../scripts/next_wave/test_enterprise_obligations23.py#L172)|
|922|23.21.0|否定撤销|并未取消撤回时不得恢复增项|[test_2321_no_double_negative](../../scripts/next_wave/test_enterprise_obligations23.py#L185)|
|923|23.22.0|新老工作并存|重新坚持赠送的功能与原有功能故障分别保留|[test_2322_scope_and_existing_bug](../../scripts/next_wave/test_enterprise_obligations23.py#L192)|
|924|23.23.0|清单纠偏|复核发现原清单已有该项时只保留真实故障|[test_2323_covered_after_review](../../scripts/next_wave/test_enterprise_obligations23.py#L200)|
|925|23.24.0|回归合同|按合同原数量执行后撤掉多出的免费任务|[test_2324_original_limits](../../scripts/next_wave/test_enterprise_obligations23.py#L206)|
|926|23.25.0|付费改签|双方确认另行付费后不把已解决争议列为未决增项|[test_2325_paid_addendum](../../scripts/next_wave/test_enterprise_obligations23.py#L213)|
|927|23.26.0|专属测算|只为新增项安排的估算随增项撤回而结束|[test_2326_exclusive_costing](../../scripts/next_wave/test_enterprise_obligations23.py#L221)|
|928|23.27.0|独立测算|主项目工时不随另一项合同外任务撤回|[test_2327_independent_costing](../../scripts/next_wave/test_enterprise_obligations23.py#L228)|
|929|23.28.0|重启边界|恢复项目运行不重开已暂停的报价或已取消的加项|[test_2328_project_restart](../../scripts/next_wave/test_enterprise_obligations23.py#L235)|
|930|23.29.0|分别取消|两项增补只撤销其中一项，证据定位在仍有效的对象|[test_2329_distinct_changes](../../scripts/next_wave/test_enterprise_obligations23.py#L242)|
|931|23.30.0|并发故障|同组两项修复同时开展时只关闭已修好的故障|[test_2330_parallel_defects](../../scripts/next_wave/test_enterprise_obligations23.py#L250)|
|932|23.31.0|工单编号|同类工单按编号核销，两个编号均不出现在证据里|[test_2331_defect_id](../../scripts/next_wave/test_enterprise_obligations23.py#L258)|
|933|23.32.0|不明确的修复回执|无对象的单项完成不能批量核销并行故障|[test_2332_ambiguous_completion](../../scripts/next_wave/test_enterprise_obligations23.py#L265)|
|934|23.33.0|全部修复|明确全量修复时逐项关闭并指向共同结果分句|[test_2333_all_repairs_complete](../../scripts/next_wave/test_enterprise_obligations23.py#L272)|
|935|23.34.0|复验后复发|只重开明确复发的故障并保留原责任岗|[test_2334_recurrence_after_verification](../../scripts/next_wave/test_enterprise_obligations23.py#L282)|
|936|23.35.0|待复验|故障修复后复验被阻塞，复验和缺失的资料同时保留|[test_2335_verification_blocked](../../scripts/next_wave/test_enterprise_obligations23.py#L289)|
|937|23.36.0|补交后验证|复验确认漏项已补齐时解除返工任务|[test_2336_verified_remediation](../../scripts/next_wave/test_enterprise_obligations23.py#L296)|
|938|23.37.0|估算修复工时|仅测算修复工时不直接给估算人派修复任务|[test_2337_repair_cost_only](../../scripts/next_wave/test_enterprise_obligations23.py#L303)|
|939|23.38.0|修毕后新需求|故障已修好后仍独立识别新的免费要求及其工时|[test_2338_closed_bug_new_terms](../../scripts/next_wave/test_enterprise_obligations23.py#L310)|
|940|23.39.0|复验交接|已分派的复验转交后只有新经办岗保留该项|[test_2339_separate_retest_owner](../../scripts/next_wave/test_enterprise_obligations23.py#L316)|
|941|23.40.0|供应方隔离|同一账号由两方提供，指定一方的回执只消除该项|[test_2340_supplier_disambiguation](../../scripts/next_wave/test_enterprise_obligations23.py#L324)|
|942|23.41.0|回执歧义|同物不同来源时只有材料名的回执不自动解除所有条件|[test_2341_ambiguous_receipt](../../scripts/next_wave/test_enterprise_obligations23.py#L332)|
|943|23.42.0|部分到件|部分材料到达时不将整批标为齐备|[test_2342_incomplete_receipt](../../scripts/next_wave/test_enterprise_obligations23.py#L339)|
|944|23.43.0|门槛与事实|拿到后才能开始不算已收到，后续实际收到才解除|[test_2343_conditional_receipt](../../scripts/next_wave/test_enterprise_obligations23.py#L346)|
|945|23.44.0|授权失效|已开通后又失效的权限重新进入待办并保留跟进人|[test_2344_access_revocation](../../scripts/next_wave/test_enterprise_obligations23.py#L353)|
|946|23.45.0|催办转交|调换催办人不等于收到材料，原提供方仍可解除阻塞|[test_2345_followup_owner](../../scripts/next_wave/test_enterprise_obligations23.py#L367)|
|947|23.46.0|可替代凭据|任选一种时单项满足即可，要求两项时仍缺第二份|[test_2346_either_not_all](../../scripts/next_wave/test_enterprise_obligations23.py#L376)|
|948|23.47.0|单项豁免|取消一个材料门槛后另一材料的等待仍有效|[test_2347_waive_specific_gate](../../scripts/next_wave/test_enterprise_obligations23.py#L386)|
|949|23.48.0|解阻与结项分离|数量确认仅解除外部条件，报价仍待经办岗完成|[test_2348_quote_and_gate_lifecycle](../../scripts/next_wave/test_enterprise_obligations23.py#L393)|
|950|23.49.0|人工与项目优先|项目正例、人工选定、复核排除和受保护的拒绝均不可反转|[test_2349_protected_decisions](../../scripts/next_wave/test_enterprise_obligations23.py#L400)|
