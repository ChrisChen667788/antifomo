# 第 301–400 项 · 逐项验收索引

[交付与边界](README.md) · [原定目标](plan.md) · [测试与截图摘要](checks.json)

每行是一个研发目标。下列行为测试在本机通过，链接指向实际命令、断言与负例。多个目标共用同一候选程序。测试数按实际运行用例统计，包含参数组合。

## [订阅雷达](sourcing.md)

模块提交 `e027d4b`，工作台联动与验收工具提交 `8caad81`。

|编号|目标版本|功能|通过的检查|测试入口|
|---:|---|---|---|---|
|301|9.0.0|主题订阅|按多词权重记录主题并评估匹配|[900_topics_and_minimum](../../scripts/next_wave/test_enterprise_sourcing.py#L107)|
|302|9.1.0|采购分类|支持 CPV 前缀与分类边界|[901_cpv_prefix_not_double_counted](../../scripts/next_wave/test_enterprise_sourcing.py#L118)|
|303|9.2.0|地区与渠道|区分国家、渠道及未匹配项|[902_territories_and_channels_must_both_match](../../scripts/next_wave/test_enterprise_sourcing.py#L125)|
|304|9.3.0|排除条件|明确排除词和未入选原因|[903_exclusion_wins](../../scripts/next_wave/test_enterprise_sourcing.py#L131)|
|305|9.4.0|订阅版本|暂停和恢复时保留历史条件|[904_pause_no_mutation_on_stale_edit](../../scripts/next_wave/test_enterprise_sourcing.py#L137)|
|306|9.5.0|英国公告|规范化 Find a Tender 的 OCDS 条目|[905_uk_lots_do_not_mix_codes](../../scripts/next_wave/test_enterprise_sourcing.py#L157)|
|307|9.6.0|欧盟公告|规范化 TED 搜索结果|[906_ted_notice_level_deadline_and_total](../../scripts/next_wave/test_enterprise_sourcing.py#L172)|
|308|9.7.0|受控抓取|仅允许预设公开采购接口|[907_safe_request_target](../../scripts/next_wave/test_enterprise_sourcing.py#L205)|
|309|9.8.0|时间窗口|处理含时区边界和跨日窗口|[908_day_window_edges](../../scripts/next_wave/test_enterprise_sourcing.py#L218)|
|310|9.9.0|续页|使用对应渠道游标继续读取|[909_cursor_not_echoed_by_provider](../../scripts/next_wave/test_enterprise_sourcing.py#L227)|
|311|9.10.0|抓取预算|限制页数和单页字节|[910_page_and_bytes_caps](../../scripts/next_wave/test_enterprise_sourcing.py#L238)|
|312|9.11.0|失败续跑|保留最后一个成功检查点|[911_interrupted_page_resume](../../scripts/next_wave/test_enterprise_sourcing.py#L249)|
|313|9.12.0|批次复用|相同批次重试不重复入库|[912_repeat_is_not_a_new_revision](../../scripts/next_wave/test_enterprise_sourcing.py#L269)|
|314|9.13.0|异常行|隔离坏行并保留可处理行|[913_row_level_quarantine](../../scripts/next_wave/test_enterprise_sourcing.py#L281)|
|315|9.14.0|公告合并|按业务主键去重|[914_same_item_multiple_batches](../../scripts/next_wave/test_enterprise_sourcing.py#L287)|
|316|9.15.0|修订顺序|不让较旧修订覆盖新快照|[915_latest_wins_and_same_time_conflict_is_held](../../scripts/next_wave/test_enterprise_sourcing.py#L295)|
|317|9.16.0|取消状态|取消后停止使用已交接公告|[916_process_cancellation_covers_all_lots](../../scripts/next_wave/test_enterprise_sourcing.py#L307)|
|318|9.17.0|来源回查|定位正文并保留来源指纹|[917_quote_does_not_match_changed_version](../../scripts/next_wave/test_enterprise_sourcing.py#L316)|
|319|9.18.0|截止排队|临期和过期分开处理|[918_sort_urgent_and_hold_expired](../../scripts/next_wave/test_enterprise_sourcing.py#L334)|
|320|9.19.0|人工纠偏|保留漏选补录和误报标注|[919_human_override_can_promote_excluded_item](../../scripts/next_wave/test_enterprise_sourcing.py#L359)|
|321|9.20.0|抽样效果|单列已标注样本的误报与漏报|[920_confusion_and_sampling](../../scripts/next_wave/test_enterprise_sourcing.py#L367)|
|322|9.21.0|筛选成本|在明确假设下测算工时|[921_cost_not_live_roi](../../scripts/next_wave/test_enterprise_sourcing.py#L383)|
|323|9.22.0|独立核准|转交前由另一名成员核准|[922_independent_signoff](../../scripts/next_wave/test_enterprise_sourcing.py#L398)|
|324|9.23.0|撤回与重授|停止使用失效的旧交接|[923_revoke_and_regrant_no_automatic_reuse](../../scripts/next_wave/test_enterprise_sourcing.py#L418)|
|325|9.24.0|转入商机|按当前授权转入，支持核对转交历史|[924_pursuit_payload_after_deadline_remains_historical](../../scripts/next_wave/test_enterprise_sourcing.py#L429)|

## [竞标策略](strategy.md)

模块提交 `a5a2cdf`，工作台联动与验收工具提交 `8caad81`。

|编号|目标版本|功能|通过的检查|测试入口|
|---:|---|---|---|---|
|326|9.25.0|策略立案|从商机资格转入或单独建案|[925_start_requires_current_source_and_owner](../../scripts/next_wave/test_enterprise_strategy.py#L136)|
|327|9.26.0|签收关联|只引用匹配商机的有效应标承诺|[926_response_binding_never_crosses_sources](../../scripts/next_wave/test_enterprise_strategy.py#L148)|
|328|9.27.0|替代选项|比较自家、竞争者和维持现状|[927_stay_and_unique_alternatives](../../scripts/next_wave/test_enterprise_strategy.py#L183)|
|329|9.28.0|买方标准|校验权重之和及必要条件|[928_criteria_exact_partition](../../scripts/next_wave/test_enterprise_strategy.py#L195)|
|330|9.29.0|证据台账|按出处保存逐字摘录|[929_sources_require_contiguous_excerpt](../../scripts/next_wave/test_enterprise_strategy.py#L205)|
|331|9.30.0|证据时效|撤回和过期时重算结论|[930_timed_or_revoked_source_stops_score](../../scripts/next_wave/test_enterprise_strategy.py#L220)|
|332|9.31.0|决策人地图|区分影响力、角色及态度|[931_decision_map_exposes_unknown_stance](../../scripts/next_wave/test_enterprise_strategy.py#L236)|
|333|9.32.0|决策路径|识别引荐链循环和待访人|[932_introduction_path_is_acyclic](../../scripts/next_wave/test_enterprise_strategy.py#L251)|
|334|9.33.0|逐项评价|推测不能替代事实|[933_verified_only_or_explicit_guess](../../scripts/next_wave/test_enterprise_strategy.py#L267)|
|335|9.34.0|同口径比较|上下界及必过门槛分列|[934_mandatory_gate_and_interval_stable_after_key_sort](../../scripts/next_wave/test_enterprise_strategy.py#L277)|
|336|9.35.0|情景试算|改权重不污染原始方案|[935_counterfactual_weights_cannot_write_through](../../scripts/next_wave/test_enterprise_strategy.py#L294)|
|337|9.36.0|逆风压力|展示最强替代方案与差距|[936_pressure_compares_only_eligible_competitors](../../scripts/next_wave/test_enterprise_strategy.py#L305)|
|338|9.37.0|缺口优先级|门槛和影响权重决定先后|[937_gaps_mandatory_first_even_when_weight_lower](../../scripts/next_wave/test_enterprise_strategy.py#L317)|
|339|9.38.0|客户异议|关联买方人物与评审条件|[938_objection_grounded_in_buyer_and_criterion](../../scripts/next_wave/test_enterprise_strategy.py#L324)|
|340|9.39.0|回应草案|按有依据的事实准备回应|[939_reply_requires_proof_and_scope_limit](../../scripts/next_wave/test_enterprise_strategy.py#L331)|
|341|9.40.0|异人挑战|独立反问、退修和核实|[940_peer_challenge_must_match_current_reply](../../scripts/next_wave/test_enterprise_strategy.py#L345)|
|342|9.41.0|会前演练|提示未证问题与禁止承诺|[941_coaching_identifies_unsupported_promises](../../scripts/next_wave/test_enterprise_strategy.py#L357)|
|343|9.42.0|策略派工|关联负责人、期限及依据|[942_named_followup_deadline_and_authority](../../scripts/next_wave/test_enterprise_strategy.py#L365)|
|344|9.43.0|行动回执|本人完成并单列逾期|[943_overdue_result_is_attributable_once](../../scripts/next_wave/test_enterprise_strategy.py#L388)|
|345|9.44.0|策略冻结|缺项拦截和版本锁定|[944_submission_seals_input](../../scripts/next_wave/test_enterprise_strategy.py#L407)|
|346|9.45.0|复核决策|禁止自批并支持退回|[945_review_return_and_resubmit](../../scripts/next_wave/test_enterprise_strategy.py#L415)|
|347|9.46.0|会前简报|仅导出有效核准版本|[946_brief_contains_only_approved_current_strategy](../../scripts/next_wave/test_enterprise_strategy.py#L428)|
|348|9.47.0|变更接续|留存撤回和修订历史|[947_reopen_preserves_prior_stamp_and_stops_export](../../scripts/next_wave/test_enterprise_strategy.py#L442)|
|349|9.48.0|赢输归因|核对真实结果、胜方和凭据|[948_result_checks_winner_and_new_proof](../../scripts/next_wave/test_enterprise_strategy.py#L451)|
|350|9.49.0|复盘回测|由他人核实偏差与教训|[949_retrospective_keeps_original_forecast](../../scripts/next_wave/test_enterprise_strategy.py#L464)|

## [客户成功](success.md)

模块提交 `6a175d6`，工作台联动与验收工具提交 `8caad81`。

|编号|目标版本|功能|通过的检查|测试入口|
|---:|---|---|---|---|
|351|10.0.0|履约承接|只接受生效的履约复盘|[1000_live_fulfilment_required](../../scripts/next_wave/test_enterprise_success.py#L132)|
|352|10.1.0|独立成案|限定服务期和席位|[1001_service_period_and_seats](../../scripts/next_wave/test_enterprise_success.py#L150)|
|353|10.2.0|双岗责任|区分计划负责人和独立评审|[1002_independent_review_assignment](../../scripts/next_wave/test_enterprise_success.py#L166)|
|354|10.3.0|客户目标|明确节时、服务和采纳门槛|[1003_usage_threshold_and_repeated_proof](../../scripts/next_wave/test_enterprise_success.py#L174)|
|355|10.4.0|价值基线|核实样本量、总工时及凭据|[1004_baseline_precedes_contract](../../scripts/next_wave/test_enterprise_success.py#L184)|
|356|10.5.0|观察窗口|检查期间先后与统计范围|[1005_observation_dates_and_repair](../../scripts/next_wave/test_enterprise_success.py#L200)|
|357|10.6.0|席位使用|计算活跃率和闲置量|[1006_adoption_cannot_exceed_contract](../../scripts/next_wave/test_enterprise_success.py#L212)|
|358|10.7.0|核心用量|区分登录和有效使用|[1007_core_use_is_not_login](../../scripts/next_wave/test_enterprise_success.py#L219)|
|359|10.8.0|服务质量|核对达标和严重故障|[1008_failed_service_and_critical_incidents](../../scripts/next_wave/test_enterprise_success.py#L228)|
|360|10.9.0|比较前提|口径、期间与样本不符时阻断|[1009_comparability_and_rejection](../../scripts/next_wave/test_enterprise_success.py#L236)|
|361|10.10.0|客户价值|按业务量校准工时变化|[1010_normalized_gain_and_loss](../../scripts/next_wave/test_enterprise_success.py#L253)|
|362|10.11.0|健康解释|风险分级并列明原因|[1011_health_uses_thresholds_not_rounded_display](../../scripts/next_wave/test_enterprise_success.py#L261)|
|363|10.12.0|观察时效|过期及缺失不支持正向判断|[1012_incomplete_and_stale_data](../../scripts/next_wave/test_enterprise_success.py#L269)|
|364|10.13.0|续约倒排|按通知期计算里程碑|[1013_notification_schedule](../../scripts/next_wave/test_enterprise_success.py#L278)|
|365|10.14.0|续约执行|各节点核对凭据和逾期状态|[1014_sequence_and_late_milestones](../../scripts/next_wave/test_enterprise_success.py#L286)|
|366|10.15.0|流失干预|确定责任、期限和纠偏措施|[1015_intervention_assignee_and_due](../../scripts/next_wave/test_enterprise_success.py#L295)|
|367|10.16.0|干预复验|异人验收，支持退回重做|[1016_independent_retest_and_repair](../../scripts/next_wave/test_enterprise_success.py#L305)|
|368|10.17.0|扩容资格|按采纳、质量和价值门槛核对|[1017_expansion_gate](../../scripts/next_wave/test_enterprise_success.py#L318)|
|369|10.18.0|扩容试算|扣除剩余可用席位|[1018_deduct_unused_seats](../../scripts/next_wave/test_enterprise_success.py#L326)|
|370|10.19.0|续约情景|比较保留、缩减、扩容或退出|[1019_scenarios_constrain_counts](../../scripts/next_wave/test_enterprise_success.py#L339)|
|371|10.20.0|客户回顾|汇集周期、证据和下一步|[1020_customer_review_grounded_metrics](../../scripts/next_wave/test_enterprise_success.py#L355)|
|372|10.21.0|回顾核准|双人退修和核准|[1021_return_and_stale_signature](../../scripts/next_wave/test_enterprise_success.py#L365)|
|373|10.22.0|回顾交付|导出可核对的客户摘要|[1022_export_scoped_personal_fields_and_no_writes](../../scripts/next_wave/test_enterprise_success.py#L378)|
|374|10.23.0|失效追踪|上游、权限或数据变更后停用旧结论|[1023_changed_grants_and_approval_revocation](../../scripts/next_wave/test_enterprise_success.py#L396)|
|375|10.24.0|下一周期|封存已核准结果后新建|[1024_renewal_history_and_new_baseline](../../scripts/next_wave/test_enterprise_success.py#L413)|

## [行动台、本机评测与恢复](actions.md)

模块提交 `8caad81`，工作台联动与验收工具提交 `8caad81`。

|编号|目标版本|功能|通过的检查|测试入口|
|---:|---|---|---|---|
|376|10.25.0|授权项目集|只读聚合同空间同区域可见项目，不回传原始凭据|[1025_scope_and_revoked_receipt](../../scripts/next_wave/test_enterprise_actions.py#L65)<br>[1025_authorized_queue](../../scripts/next_wave/test_enterprise_operations_team.py#L136)|
|377|10.26.0|跨阶段缺口|以服务端最新状态定位未完成流程|[1026_server_derived_stages](../../scripts/next_wave/test_enterprise_actions.py#L75)|
|378|10.27.0|今日优先级|先逾期再临期，展示每项理由及剩余时间|[1027_due_order_exact_boundary](../../scripts/next_wave/test_enterprise_actions.py#L83)|
|379|10.28.0|组合视图|按本人、状态、项目关键词筛选并记住本次会话|[1028_filters_on_public_read_model](../../scripts/next_wave/test_enterprise_actions.py#L97)|
|380|10.29.0|项目跳转|直接打开获准项目模块并支持返回，清除已断开会话|[1029_no_remote_edit](../../scripts/next_wave/test_enterprise_actions.py#L110)|
|381|10.30.0|行动派发|绑定具体业务版本、执行人和独立复核人|[1030_delegate_separation](../../scripts/next_wave/test_enterprise_actions.py#L123)|
|382|10.31.0|认领退回|仅受派者可认领或退回并填写原因|[1031_return_and_reassign](../../scripts/next_wave/test_enterprise_actions.py#L137)|
|383|10.32.0|延期申请|申请人不能自批，未批准不改变到期日|[1032_defer_not_self_approved](../../scripts/next_wave/test_enterprise_actions.py#L151)|
|384|10.33.0|逾期升级|只升级未办结且已过期任务并防止重复|[1033_escalate_once](../../scripts/next_wave/test_enterprise_actions.py#L165)|
|385|10.34.0|办理凭据|核对结果摘要、完成说明和执行人|[1034_completion_proof](../../scripts/next_wave/test_enterprise_actions.py#L174)|
|386|10.35.0|独立验收|复核人验收或退修，保留重交历史|[1035_resubmit_and_independent_acceptance](../../scripts/next_wave/test_enterprise_actions.py#L185)|
|387|10.36.0|依据失效|上游变化或成员重授后停止旧任务，显式重建|[1036_explicit_rebase](../../scripts/next_wave/test_enterprise_actions.py#L200)|
|388|10.37.0|交班摘要|导出本人可见未办结行动，避免导出原始凭据|[1037_handover_is_personal](../../scripts/next_wave/test_enterprise_actions.py#L233)|
|389|10.38.0|变更复核|核对行动历史和乐观锁版本，拒绝过期操作|[1038_version_and_history](../../scripts/next_wave/test_enterprise_actions.py#L241)|
|390|10.39.0|负荷分布|按责任人区分积压、逾期和待验收|[1039_workload](../../scripts/next_wave/test_enterprise_actions.py#L249)|
|391|10.40.0|最小上下文|仅显式选择的核准引文进入本地排序，预算覆盖查询|[1040_explicit_and_bound](../../scripts/next_wave/test_enterprise_actions.py#L268)<br>[1040_http_selection_uses_current_pack](../../scripts/next_wave/test_enterprise_operations_team.py#L200)|
|392|10.41.0|本机模型适配|限定回环与已固定的本机权重，未配置不调用|[1041_disabled_and_bad_pin](../../scripts/next_wave/test_enterprise_actions.py#L323)|
|393|10.42.0|结构化输出|只接收已授权编号，拒绝越界或夹带新内容|[1042_strict_answer](../../scripts/next_wave/test_enterprise_actions.py#L332)|
|394|10.43.0|故障回退|超时、无效响应、队列占满时保留规则顺序|[1043_bounded_worker_and_fallback](../../scripts/next_wave/test_enterprise_actions.py#L356)|
|395|10.44.0|四岗位对照|冻结新题，比较本地规则和模型重排，含无依据题|[1044_control_set](../../scripts/next_wave/test_enterprise_actions.py#L369)|
|396|10.45.0|准入报告|分离有效率、命中、错用和时延，未达标不自动启用|[1045_report_no_silent_pass](../../scripts/next_wave/test_enterprise_actions.py#L376)|
|397|10.46.0|多代备份|V9、V10 全模块纳入，旧端拒绝遗漏新版记录|[1046_reader_pin_exact_shape_and_latest_records](../../scripts/next_wave/test_enterprise_operations_upgrade.py#L44)|
|398|10.47.0|往返迁移|逐跳落库并回退，非空新增模块拒绝有损回退|[1047_rehearse_each_hop_and_refuse_loss](../../scripts/next_wave/test_enterprise_operations_upgrade.py#L87)|
|399|10.48.0|跨岗全链|从公告、策略、应标、交付延伸到业务回顾与行动|[1048_operations_flow](../../scripts/next_wave/test_enterprise_operations_team.py#L16)|
|400|10.49.0|终版一致性|从清单核对测试映射、版本和独立恢复结果|[1049_version_map_restore_and_refusal](../../scripts/next_wave/test_enterprise_operations_check.py#L9)|
