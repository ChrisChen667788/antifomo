# 第 401–500 项开发与验收映射

每行对应一个工程目标和一个主测试。运行结果、附加测试及生产边界见[本轮说明](README.md)。

|序号|目标版本|功能|验收条件|回归入口|
|---:|---|---|---|---|
|401|11.0.0|独立计划|空间负责人以未来目标日立案，重复新建被拒绝|[test_1100_owner_starts_standalone](../../scripts/next_wave/test_enterprise_mutual.py#L130)|
|402|11.1.0|商机承接|核对商机版本、负责人与截止时刻，来源变化停止交接|[test_1101_only_current_qualified_owner_can_import](../../scripts/next_wave/test_enterprise_mutual.py#L139)|
|403|11.2.0|业务目标|记录指标、目标分钟和月业务量，已有样本时锁定指标口径|[test_1102_goal_in_existing_units](../../scripts/next_wave/test_enterprise_mutual.py#L150)|
|404|11.3.0|分期基线|按实际样本量汇总，拒绝日期重叠和重复依据，支持纠偏移除|[test_1103_weighted_baseline_and_overlap_guard](../../scripts/next_wave/test_enterprise_mutual.py#L158)|
|405|11.4.0|年度节时估算|从原始总分钟计算，按月业务量估算年节时，不计作实绩|[test_1104_estimate_uses_observed_minutes_without_rounding](../../scripts/next_wave/test_enterprise_mutual.py#L179)|
|406|11.5.0|客户岗位清单|分列决策与协作岗位，拦截归一化重名和未定义角色|[test_1105_buyer_functions_not_placeholder_names](../../scripts/next_wave/test_enterprise_mutual.py#L192)|
|407|11.6.0|客户工作日历|使用指定时区的日期，跳过周末与明确停工日，限制商机截止|[test_1106_holidays_and_timezones](../../scripts/next_wave/test_enterprise_mutual.py#L199)|
|408|11.7.0|双边责任|里程碑同时要求有效我方成员、客户岗位、产出和工期|[test_1107_assignable_milestone_has_both_sides](../../scripts/next_wave/test_enterprise_mutual.py#L217)|
|409|11.8.0|前置依赖|检查间接环和缺失节点，有下游引用时禁止删除|[test_1108_reject_indirect_cycle_and_dangling_edges](../../scripts/next_wave/test_enterprise_mutual.py#L236)|
|410|11.9.0|并行路径|多项前置以最后完成日为准，识别所有决定排期的任务|[test_1109_parallel_predecessors_use_latest_finish](../../scripts/next_wave/test_enterprise_mutual.py#L245)|
|411|11.10.0|目标倒排|从决策日反推每项最晚开工日及可用机动天数|[test_1110_reverse_deadlines_and_slack](../../scripts/next_wave/test_enterprise_mutual.py#L254)|
|412|11.11.0|人员冲突|标记同一负责人重叠日期，改派或串行后才能确认|[test_1111_person_conflicts_stop_confirmation](../../scripts/next_wave/test_enterprise_mutual.py#L269)|
|413|11.12.0|滑期试算|显示完工日期变化、受影响节点和冲突，不改变原记录|[test_1112_what_if_has_no_side_effects](../../scripts/next_wave/test_enterprise_mutual.py#L277)|
|414|11.13.0|正式重排|登记等待原因并传播到后续任务，超出决策窗口拦截|[test_1113_rescheduling_propagates_to_successors](../../scripts/next_wave/test_enterprise_mutual.py#L285)|
|415|11.14.0|障碍处理|未解除的障碍阻断确认，处理后保留原原因及解决办法|[test_1114_block_and_resolution_record](../../scripts/next_wave/test_enterprise_mutual.py#L297)|
|416|11.15.0|客户依据|定位、摘录和有效期绑定当前修订，到期禁止送审|[test_1115_limited_client_acknowledgement](../../scripts/next_wave/test_enterprise_mutual.py#L305)|
|417|11.16.0|修订失效|重排后原确认转入历史，不能复用旧定位|[test_1116_revision_invalidates_ack_and_remembers_why](../../scripts/next_wave/test_enterprise_mutual.py#L314)|
|418|11.17.0|冻结送审|缺确认不得提交，送审后禁止暗改责任和排期|[test_1117_freeze_prevents_silent_changes](../../scripts/next_wave/test_enterprise_mutual.py#L323)|
|419|11.18.0|独立核准|校验版本与复核人，禁止自批和沿用旧摘要|[test_1118_dual_review_checks_stamp](../../scripts/next_wave/test_enterprise_mutual.py#L331)|
|420|11.19.0|退回重议|保留返工理由和原确认，重新取得客户依据后再送审|[test_1119_return_requires_fresh_confirmation](../../scripts/next_wave/test_enterprise_mutual.py#L339)|
|421|11.20.0|试点交接|仅有效核准计划开放指标与目标，交接单不携带客户纪要|[test_1120_minimal_pilot_handoff_only_after_live_review](../../scripts/next_wave/test_enterprise_mutual.py#L349)|
|422|11.21.0|里程碑执行|仅负责人按前置顺序登记结果，拒绝跨步骤重复凭据|[test_1121_owner_only_completion_in_dependency_order](../../scripts/next_wave/test_enterprise_mutual.py#L361)|
|423|11.22.0|撤回接续|撤回立即阻断下游，已登记结果转入前轮历史|[test_1122_revoke_removes_projection_and_old_proofs](../../scripts/next_wave/test_enterprise_mutual.py#L373)|
|424|11.23.0|时效与授权|复核人重新授权、计划到期或项目变更均停止继续引用|[test_1123_role_change_and_expiry_fail_closed](../../scripts/next_wave/test_enterprise_mutual.py#L383)|
|425|11.24.0|归档重建|保留归档摘要，新轮次不能继承旧核准或套用旧纪要|[test_1124_archive_preserves_summary_and_starts_new_round](../../scripts/next_wave/test_enterprise_mutual.py#L396)|
|426|11.25.0|承接行动计划|从当前已核准版本读取项目名及目标，伪造或陈旧引用无法立项|[test_1125_plan_stamp_and_server_title](../../scripts/next_wave/test_enterprise_pilot.py#L153)|
|427|11.26.0|独立验证章程|无上游也能登记问题、验证范围、不保证事项与截止时间|[test_1126_standalone_scope_and_deadline](../../scripts/next_wave/test_enterprise_pilot.py#L162)|
|428|11.27.0|双岗指定|绑定执行人和不同的项目复核人，排除无权限账号|[test_1127_distinct_authorized_people](../../scripts/next_wave/test_enterprise_pilot.py#L185)|
|429|11.28.0|数据使用登记|仅接收合成或脱敏样本声明，检查依据、用途与授权有效期|[test_1128_usage_window_and_proof](../../scripts/next_wave/test_enterprise_pilot.py#L193)|
|430|11.29.0|可比环境|分别登记基线和候选版本、硬件及负载条件，拒绝同版自比|[test_1129_comparable_environment](../../scripts/next_wave/test_enterprise_pilot.py#L207)|
|431|11.30.0|分层样本册|预登记匿名样本编号，各场景互斥并支持删除错误分组|[test_1130_disjoint_strata_and_remove](../../scripts/next_wave/test_enterprise_pilot.py#L214)|
|432|11.31.0|业务底线|每层设命中率及关键程度，高风险层逐题保护基线成功项|[test_1131_critical_regressions_cannot_be_offset_by_other_gains](../../scripts/next_wave/test_enterprise_pilot.py#L223)|
|433|11.32.0|全局验收门槛|限定整体成功率、净提升、P95 与费用上限并核对范围|[test_1132_limits_strict_budget_and_percentage](../../scripts/next_wave/test_enterprise_pilot.py#L233)|
|434|11.33.0|方案预检|逐项定位缺失条件，样本不足无法送审|[test_1133_submission_requires_data_and_samples](../../scripts/next_wave/test_enterprise_pilot.py#L241)|
|435|11.34.0|协议冻结|送审后不能改变指标和题目，核准时校验方案指纹|[test_1134_frozen_protocol_and_replay](../../scripts/next_wave/test_enterprise_pilot.py#L259)|
|436|11.35.0|会审退修|仅指定复核人可通过或附原因退回，修订后旧回执不能放行|[test_1135_assessor_returns_and_amended_protocol](../../scripts/next_wave/test_enterprise_pilot.py#L271)|
|437|11.36.0|配对批量录入|按匿名编号粘贴双方案测试表，整批校验后才入账|[test_1136_atomic_pair_import_and_tab_separation](../../scripts/next_wave/test_enterprise_pilot.py#L284)|
|438|11.37.0|证据对齐|核对完整题集、唯一行及记录出处，整批失配保留原状态|[test_1137_batch_completeness_and_attestation](../../scripts/next_wave/test_enterprise_pilot.py#L297)|
|439|11.38.0|异常计分|超时和无效输出进入总分母，列明异常类型与数量|[test_1138_invalid_and_timeout_in_denominator](../../scripts/next_wave/test_enterprise_pilot.py#L311)|
|440|11.39.0|业务净增益|计算逐题胜负、净提升和反向退步，临界值用整数判别|[test_1139_paired_gain_without_rounding](../../scripts/next_wave/test_enterprise_pilot.py#L322)|
|441|11.40.0|尾部时延|按最近秩计算双方案 P95，统计全部请求并核查绝对门槛|[test_1140_nearest_rank_tail_includes_failures](../../scripts/next_wave/test_enterprise_pilot.py#L329)|
|442|11.41.0|试验成本|核对两组费用、每次成功成本和预算差额，零成功不做除法|[test_1141_cost_per_pass_budget_and_zero_denominator](../../scripts/next_wave/test_enterprise_pilot.py#L342)|
|443|11.42.0|例外排查|按场景和风险列出失败编号、回退项与门槛原因，可定位原记录|[test_1142_forensic_triage_and_group_breakdown](../../scripts/next_wave/test_enterprise_pilot.py#L349)|
|444|11.43.0|重测申请|执行人提交归因、修改及新版本，经异人核准才可开新轮|[test_1143_independent_retest_request](../../scripts/next_wave/test_enterprise_pilot.py#L357)|
|445|11.44.0|防挑样复测|固定原有基线与完整样本，核对批次，保留首轮与各轮差异|[test_1144_preserve_baseline_reject_cherry_picking](../../scripts/next_wave/test_enterprise_pilot.py#L371)|
|446|11.45.0|带边界的结论|不达标只允许停止，达标仍可停止，记录限制和后续行动|[test_1145_block_transfer_allow_no_go](../../scripts/next_wave/test_enterprise_pilot.py#L387)|
|447|11.46.0|结果复核|以当前结论摘要异人复核，支持退回，停止结论无交接资格|[test_1146_verdict_and_resubmission](../../scripts/next_wave/test_enterprise_pilot.py#L397)|
|448|11.47.0|交付交接|仅当前有效通过项可交接，下载摘要不含逐题数据及原始凭据|[test_1147_handoff_minimizes_raw_records](../../scripts/next_wave/test_enterprise_pilot.py#L410)|
|449|11.48.0|上游失效|重算角色授权、项目版本、数据时效与上游核准，失效时停用详情和交接|[test_1148_invalidate_stale_authority_and_data](../../scripts/next_wave/test_enterprise_pilot.py#L425)|
|450|11.49.0|撤销和重开|保留撤销原因、历史指纹及轮次，重复立案不得复用撤销前的交接|[test_1149_archive_and_restart_keep_fingerprints_distinct](../../scripts/next_wave/test_enterprise_pilot.py#L446)|
|451|12.0.0|验证成果接管|仅按当前已核准 PoC 的印记及标题建案，也可独立启动|[test_1200_pilot_link_and_independent_path](../../scripts/next_wave/test_enterprise_rollout.py#L189)|
|452|12.1.0|双岗责任|空间负责人建案，执行人与复核人分离且须有本项目有效权限|[test_1201_separate_operators_from_service_reviewers](../../scripts/next_wave/test_enterprise_rollout.py#L201)|
|453|12.2.0|分批覆盖|连续分配站点范围，检查重复批名、总量上限和未分配数量|[test_1202_allocate_consecutive_site_intervals](../../scripts/next_wave/test_enterprise_rollout.py#L221)|
|454|12.3.0|回滚预案|指定目标版、恢复版、步骤和时限，改变预案须重新演练|[test_1203_changing_fallback_requires_another_drill](../../scripts/next_wave/test_enterprise_rollout.py#L235)|
|455|12.4.0|就绪清单|逐项核查环境、监测和备份，未就绪阻断会签|[test_1204_readiness_reference_and_negative_result](../../scripts/next_wave/test_enterprise_rollout.py#L248)|
|456|12.5.0|培训缺口|跟踪应训人数与实操合格人数，缺额时不能提交|[test_1205_practical_training_gaps](../../scripts/next_wave/test_enterprise_rollout.py#L260)|
|457|12.6.0|禁改期|已排窗口与禁改区间双向查重，允许边界首尾相接|[test_1206_blackouts_exclude_both_directions](../../scripts/next_wave/test_enterprise_rollout.py#L270)|
|458|12.7.0|跨时区排窗|按统一时刻核对各批的先后与重叠，拒绝缺少时区的输入|[test_1207_conflicts_compare_instants_not_strings](../../scripts/next_wave/test_enterprise_rollout.py#L283)|
|459|12.8.0|改期失效|修改已批准的窗口作废原放行，旧快照不得复用|[test_1208_shift_invalidates_previously_reviewed_snapshot](../../scripts/next_wave/test_enterprise_rollout.py#L295)|
|460|12.9.0|灰度标准|设置观察秒数、最低请求量、失败率上限和 P95 延迟上限|[test_1209_measurement_limits_are_bounded](../../scripts/next_wave/test_enterprise_rollout.py#L311)|
|461|12.10.0|恢复演练|核对恢复用时、演练结果和对应的预案，不达标须重做|[test_1210_rehearsal_needs_success_and_recovery_objective](../../scripts/next_wave/test_enterprise_rollout.py#L327)|
|462|12.11.0|放行前检查|列出未完成事项，覆盖范围齐套、排窗足够才生成复核快照|[test_1211_readiness_blocks_uncovered_sites_and_short_window](../../scripts/next_wave/test_enterprise_rollout.py#L338)|
|463|12.12.0|独立放行|仅指定复核人可批准或退回当前快照，保留退修理由|[test_1212_release_is_independent_and_can_be_returned](../../scripts/next_wave/test_enterprise_rollout.py#L353)|
|464|12.13.0|批次顺序|仅执行人可在窗口内记录开始，前序未验收拦截后批|[test_1213_only_operator_in_window_after_prior_acceptance](../../scripts/next_wave/test_enterprise_rollout.py#L366)|
|465|12.14.0|使用量与观察期|使用不足或未到观察期不通过，超时锁定恢复路径|[test_1214_active_traffic_and_soak_are_both_required](../../scripts/next_wave/test_enterprise_rollout.py#L385)|
|466|12.15.0|指标熔断|失败率按整数比较，失败率或 P95 超限立即停止|[test_1215_stop_on_error_or_latency_even_with_thin_traffic](../../scripts/next_wave/test_enterprise_rollout.py#L399)|
|467|12.16.0|人工叫停|执行人、负责人或复核人可登记人工异常，停止旧观测继续放行|[test_1216_manual_emergency_stop_prevents_accept](../../scripts/next_wave/test_enterprise_rollout.py#L410)|
|468|12.17.0|恢复登记|按已批恢复版本记录耗时和实际凭证，超出目标单列|[test_1217_record_rollback_without_hiding_overdue_result](../../scripts/next_wave/test_enterprise_rollout.py#L420)|
|469|12.18.0|异常复验|独立核查恢复结果，未恢复退回，原执行人不能自批|[test_1218_independent_recovery_confirmation](../../scripts/next_wave/test_enterprise_rollout.py#L429)|
|470|12.19.0|重启隔离|复验后建立新尝试，旧证据归档且不得复用于新一轮|[test_1219_restart_preserves_prior_attempt_but_requires_fresh_proofs](../../scripts/next_wave/test_enterprise_rollout.py#L441)|
|471|12.20.0|批次验收|绑定最近达标观测进行异人验收，退回须重做观测|[test_1220_acceptance_requires_latest_observation_and_new_evidence](../../scripts/next_wave/test_enterprise_rollout.py#L461)|
|472|12.21.0|暴露范围|区分已验收、待复验、仍处风险中的站点及下一批阻塞原因|[test_1221_exposure_counts_across_two_batches](../../scripts/next_wave/test_enterprise_rollout.py#L478)|
|473|12.22.0|值班交班|全部站点通过后方可提交值班安排、未结责任及交接清单|[test_1222_only_all_accepted_batches_can_hand_over](../../scripts/next_wave/test_enterprise_rollout.py#L500)|
|474|12.23.0|服务签收|接收人退回或签收当前清单，签收后可导出最小化内部摘要|[test_1223_service_receipt_is_scoped_and_read_only](../../scripts/next_wave/test_enterprise_rollout.py#L512)|
|475|12.24.0|撤回与失效|撤回、上游变更或人员重授使交接不可引用，停用后允许重新核实建案|[test_1224_upstream_or_grant_drift_stops_handoff](../../scripts/next_wave/test_enterprise_rollout.py#L526)|
|476|12.25.0|商机预测申报|验证币种、金额、概率、成交日与预测期末，锁定序列币种|[test_1225_period_currency_and_explicit_contract](../../scripts/next_wave/test_enterprise_outlook.py#L68)|
|477|12.26.0|证据定位与时效|保存出处并逐字校验摘录，过期不得用于预测或复核|[test_1226_expiry_and_quotes](../../scripts/next_wave/test_enterprise_outlook.py#L83)|
|478|12.27.0|加权管道|按整数基点计算，半分进位，排除布尔值和越界金额|[test_1227_weighted_half_cent_is_never_float](../../scripts/next_wave/test_enterprise_outlook.py#L97)|
|479|12.28.0|按阶段核实|争取需有效客户计划，承诺需承接该计划的 PoC，已启动上线时须同时绑定该 PoC 的有效交接|[test_1228_stages_and_withdrawal](../../scripts/next_wave/test_enterprise_outlook.py#L105)|
|480|12.29.0|独立复核|禁止本人批准，锁定当前提案，重查授权与证据|[test_1229_review_preconditions](../../scripts/next_wave/test_enterprise_outlook.py#L130)|
|481|12.30.0|退修接续|留存退回理由和旧记录，改稿不覆盖历史结论|[test_1230_rework_retains_history](../../scripts/next_wave/test_enterprise_outlook.py#L142)|
|482|12.31.0|过期重报|依据与人员授权变化后旧结论停止进入预测，重新提交才能恢复|[test_1231_regrant_does_not_revive_old_call](../../scripts/next_wave/test_enterprise_outlook.py#L153)|
|483|12.32.0|期间变动桥|将上期加权额到本期的变动拆为金额、概率和跨期影响，守恒核算|[test_1232_changes_reconcile_to_prior_window](../../scripts/next_wave/test_enterprise_outlook.py#L165)|
|484|12.33.0|连续滑期|识别连续推迟、累计天数、提前或持平后清零|[test_1233_slips_not_counting_held_dates](../../scripts/next_wave/test_enterprise_outlook.py#L182)|
|485|12.34.0|赢输双人记账|实名登记赢单或失单与结果凭据，另一人独立核对或退回|[test_1234_result_requires_author_plus_peer_and_realistic_day](../../scripts/next_wave/test_enterprise_outlook.py#L189)|
|486|12.35.0|期末命中|区分延期赢单、按期赢单与失单，冻结结果并计算有符号偏差|[test_1235_late_win_is_zero_at_cutoff](../../scripts/next_wave/test_enterprise_outlook.py#L208)|
|487|12.36.0|授权组合视图|限同区域可读项目，剔除异币、异期、过期与待审，截断时明确提示|[test_1236_peer_filter_and_partial_scope](../../scripts/next_wave/test_enterprise_outlook.py#L222)|
|488|12.37.0|预测误差复盘|以核准结果计算 Brier 与加权绝对百分比误差，零分母不伪造比率|[test_1237_calibration_zero_truth_and_weighting](../../scripts/next_wave/test_enterprise_outlook.py#L241)|
|489|12.38.0|单笔失守压力|剔除最高未结加权额后重算目标缺口，区分已实绩和剩余管道|[test_1238_pressure_only_removes_largest_open_deal](../../scripts/next_wave/test_enterprise_outlook.py#L253)|
|490|12.39.0|经营例会摘录|仅导出同口径汇总，排除项目名、凭据、原文和人员信息|[test_1239_report_contains_no_raw_notes_or_identity](../../scripts/next_wave/test_enterprise_outlook.py#L268)|
|491|12.40.0|双语风险问答|从核准记录定位风险来源，中英关键词查询，无依据不返回答案|[test_1240_intent_and_abstention](../../scripts/next_wave/test_enterprise_outlook.py#L291)|
|492|12.41.0|最小化模型输入|只传显式选择的风险模板，校验版本、候选数量及双向字节预算|[test_1241_controlled_prompts_and_budget](../../scripts/next_wave/test_enterprise_outlook.py#L306)|
|493|12.42.0|换序一致性|本地模型正序和倒序各选一次，首选不一致或回执不完整则回退|[test_1242_reverse_order_stability_and_no_cooldown_on_disagreement](../../scripts/next_wave/test_enterprise_outlook.py#L331)|
|494|12.43.0|复查期间撤权|模型等待时不持有写锁，返回前重新检查上游、记录和授权|[test_1243_outlook_revoked_while_worker_runs](../../scripts/next_wave/test_enterprise_assurance_team.py#L145)|
|495|12.44.0|本机对照与准入|固定中英问题，分列有效率、位置偏差、错误和时延，保持人工判断|[test_1244_frozen_queries_and_position_bias_accounting](../../scripts/next_wave/test_enterprise_outlook.py#L355)|
|496|12.45.0|行动台延伸|新阶段可派单，依据变化后重建，旧工作台拒绝误改新阶段任务|[test_1245_new_task_stages_coexist_with_legacy](../../scripts/next_wave/test_enterprise_assurance_team.py#L114)|
|497|12.46.0|两代数据包|完整保存四类新业务记录及附件，缺模块或低代读取时拒绝|[test_1246_new_modules_restore_data_and_are_mandatory](../../scripts/next_wave/test_enterprise_assurance_upgrade.py#L23)|
|498|12.47.0|恢复与防丢失|在独立库逐跳回退到 V10，拒绝丢弃新修订|[test_1247_v10_roundtrip_and_reject_edited_reversion](../../scripts/next_wave/test_enterprise_assurance_upgrade.py#L58)|
|499|12.48.0|多岗联动|客户计划、技术验证、分批上线与经营预测串联，撤回源头后停止下游引用|[test_1248_plan_to_delivery_and_revocation](../../scripts/next_wave/test_enterprise_assurance_team.py#L110)|
|500|12.49.0|逐项目标验收|逐一绑定真实测试、检查回执与备份往返，拒绝缺失或跳过|[test_1249_evidence_must_be_complete_and_current](../../scripts/next_wave/test_enterprise_assurance_check.py#L10)|
