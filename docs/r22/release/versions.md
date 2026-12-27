# 2.253–2.302 · 逐版核验

以下按业务任务列出集成候选中的后端用例。每个版本均有直接对应的通过记录。参数化用例按实际执行次数计入，名称只列一次。各模块还有前端交互测试，见[验收说明](README.md)。

## [投标核对](../bids/README.md)

| 版本 | 本版交付 | 通过数 | 后端用例 |
| --- | --- | ---: | --- |
| 2.253 | 比对英国公告 | 3 | `test_253_change_needs_new_channels_link`<br>`test_253_manifest_does_not_expose_attachment_urls`<br>`test_253_probe_rate_limit_and_retry` |
| 2.254 | 核清标包 | 1 | `test_254_opaque_lot_requires_original_match` |
| 2.255 | 材料定版 | 2 | `test_255_atomic_replacement_and_retry`<br>`test_255_signal_anchor_checks_characters_and_page` |
| 2.256 | 定位到行 | 1 | `test_256_exact_offsets_and_controls` |
| 2.257 | 检查覆盖 | 1 | `test_257_entire_matrix_coverage` |
| 2.258 | 分工与催办 | 2 | `test_258_assignment_ownership_and_deadline`<br>`test_258_bulk_assign_is_scoped_to_open_hint` |
| 2.259 | 证据响应 | 1 | `test_259_proof_expiration_blocks_existing_decision` |
| 2.260 | 澄清 | 1 | `test_260_clarification_reopens_and_prohibits_late_questions` |
| 2.261 | 偏差 | 1 | `test_261_variance_and_separation` |
| 2.262 | 独立复核 | 1 | `test_262_reviewer_cannot_approve_own_or_reuse_authority` |
| 2.263 | 标包决策 | 1 | `test_263_lot_isolation_and_reopening` |
| 2.264 | 交接 | 2 | `test_264_internal_bundle_and_access`<br>`test_264_source_change_hides_packet_and_old_text` |

## [客户推进](../deals/README.md)

| 版本 | 本版交付 | 通过数 | 后端用例 |
| --- | --- | ---: | --- |
| 2.265 | 核对业务发起人、预算、技术、安全、采购、法务六个席位，保存代称、态度和原文依据 | 1 | `test_265_seat_reference_access_and_retry` |
| 2.266 | 选择直接接触或经另一席位引荐，检查可达路径 | 1 | `test_266_route_cycles_and_single_thread` |
| 2.267 | 记录样本量、指标口径、当前值与目标 | 1 | `test_267_units_and_goal_direction` |
| 2.268 | 一条行动同时列我方工作、客户安排、对接席位、期限和可选前置行动 | 1 | `test_268_dependency_window` |
| 2.269 | 责任人或负责人记录客户回执编号、结果或阻塞情况 | 2 | `test_269_customer_receipt_and_owner`<br>`test_269_replacing_contact_invalidates_receipt_and_dependents` |
| 2.270 | 带原因改期，核对历次日期和负责人 | 1 | `test_270_replan_deadlines_and_next_action` |
| 2.271 | 对维持现状、客户自建或其他供应商中的一项做同口径实测对照，填写反例和限制 | 1 | `test_271_comparison_negative_result` |
| 2.272 | 另一名售前或负责人复核对照结果 | 1 | `test_272_challenge_and_supersession` |
| 2.273 | 由销售选择「跟踪 / 争取 / 内部承诺」和预计成交时间 | 1 | `test_273_issued_terms_required_for_commit` |
| 2.274 | 另一名负责人复核销售预测，退回时写明质询依据 | 1 | `test_274_forecast_slip_and_role_revocation` |
| 2.275 | 仅在实际商机赢单或丢单后选择原因、说明根据与下次改进动作 | 1 | `test_275_actual_outcome_and_source_replacement` |
| 2.276 | 受权团队查看其他已结项目的分类计数和适用追问 | 1 | `test_276_redacted_reuse_with_current_review` |

## [验收与服务](../service/README.md)

| 版本 | 本版交付 | 通过数 | 后端用例 |
| --- | --- | ---: | --- |
| 2.277 | 对照签发承诺、赢单、接手、签字凭据、合同生效和冻结服务范围，列出缺口 | 1 | `test_277_requires_signed_release_won_and_current_freeze` |
| 2.278 | 原生正式开单，固定签发摘要、合同版本及冻结项。可人工核对并关联同合同既有工单 | 2 | `test_278_native_case_revocation_and_retry`<br>`test_278_prior_case_needs_explicit_link` |
| 2.279 | 按剩余时间排列可见工单，查看首响、处理期限和复开次数，办理响应、等待、恢复、复验、关单与复开 | 1 | `test_279_native_clocks_and_owner` |
| 2.280 | 服务岗提出升级，负责人登记接手和协调安排 | 1 | `test_280_escalation_and_separation` |
| 2.281 | 提报维护变更，记录影响风险、窗口、复验标准和回退步骤 | 1 | `test_281_change_plan_does_not_mutate_frozen_criteria` |
| 2.282 | 负责人独立批复或退回 | 1 | `test_282_no_self_approval_or_revival` |
| 2.283 | 窗口内登记实施，允许撤回未实施计划，实施后可登记回退 | 2 | `test_283_cancel_closed_window_and_reverify_delivery_revision`<br>`test_283_window_and_rollback` |
| 2.284 | 服务成员按维护计划独立登记复测，失败转入须回退状态 | 1 | `test_284_failed_test_requires_rollback_then_success` |
| 2.285 | 交付登记本次关单后的客户验收或异议 | 1 | `test_285_receipt_timing_dispute_and_reopen` |
| 2.286 | 复开后按轮次记录根因、整改、验证方法和到期时间，负责人独立验证 | 1 | `test_286_prevention_cycle_and_verification` |
| 2.287 | 按指标方向计算前后差值及相对改善幅度 | 1 | `test_287_value_measure_and_negative_outcome` |
| 2.288 | 汇总本单风险，负责人复核超时影响、补救与沟通结果，再单独复核续约依据 | 2 | `test_288_breach_still_visible_after_resolution`<br>`test_288_independent_review_and_stale_basis` |
| 2.289 | 销售接收经独立复核的本单依据，登记后续安排 | 1 | `test_289_sales_receipt_and_replay` |

## [我的待办与岗位带教](../coaching/README.md)

| 版本 | 本版交付 | 通过数 | 后端用例 |
| --- | --- | ---: | --- |
| 2.290 | 我的待办按权限合并同一项目 | 1 | `test_290_queue_scoped_deduplicated` |
| 2.291 | 识别标包风险、客户延期、单线联系、履约升级、复核和续约任务 | 5 | `test_291_bidroom_summary_and_permission`<br>`test_291_escalation_enters_worklist`<br>`test_291_independence_respected_by_inbox`<br>`test_291_real_sales_room_flags`<br>`test_291_responsibility_and_escalation` |
| 2.292 | 个人置顶、稍后处理、恢复 | 1 | `test_292_personal_focus_clock_replay_and_privacy` |
| 2.293 | 保存项目阶段、承诺、交接与回执依据 | 1 | `test_293_progress_and_readiness` |
| 2.294 | 七类岗位按项目实况练习下一步 | 6 | `test_294_live_branching` |
| 2.295 | 把判断绑定到项目原文 | 1 | `test_295_evidence_and_actor_binding` |
| 2.296 | 引用本地同岗经验 | 1 | `test_296_local_experience_is_role_filtered` |
| 2.297 | 负责人独立复核 | 1 | `test_297_manager_separation_and_review_inbox` |
| 2.298 | 退回与改写 | 1 | `test_298_revision_chain` |
| 2.299 | 根据改写情况安排回访 | 1 | `test_299_due_and_early_guard` |
| 2.300 | 失效、撤回与重新授权 | 1 | `test_300_revoked_authority_does_not_revive` |
| 2.301 | 记录跟进结果与变化字段 | 1 | `test_301_verify_recorded_delta` |
| 2.302 | 查看本人带教进展与待复核数 | 1 | `test_302_metrics_follow_withdrawal` |
