# R3-M1 2.14 商业业务合同

日期：2026-10-30。依据本地 `commercial_business` 的模型、Pydantic schema、服务和 API。本文描述已落地接口与行为，不代表远端发布、业务成效或真实客户验收。运行与验收入口见 [启动手册](quickstart-and-uat.md) 和 [开发进度](development-progress.json)。

## 1. 责任边界与数据

可信登录产生 `Principal`，KnowledgeSpace 是团队权限边界。来源读取通过 `commercial_intelligence.get_signal`，检查来源 owner/space 范围、当前访问状态和证据修订。业务记录不通过裸 Collector ID 读取跨空间内容。

| 模型 | 职责与历史 |
|---|---|
| `CommercialAccount` | 稳定客户 UUID、强标识或名称候选、父子关系、来源信号、候选旧 slug、当前合并指向与 revision |
| `CommercialAccountMerge` | 人工合并理由、actor、目标、当时 source revision；保留撤销人、时间和理由 |
| `CommercialOpportunity` | 从线索人工接受的稳定商机，保存 owner、阶段、下一步、跟进期限与 revision |
| `CommercialStageEvent` | 接受线索、阶段变化与人工动作更新的追加事件，保存理由、证据和动作快照 |
| `CommercialAction` | 每次接受/更新下一步的独立动作快照，详情标出最新一条；本版不是独立任务看板或自动消息服务 |
| `CommercialAssessment` | 原始人工诊断、规则结果、组织配置 revision 与完整权重快照；追加保存，不覆盖过去诊断 |
| `CommercialProcurementDeadline` | 具体公告和证据绑定的截止原文、UTC 时间、类型及替代关系；旧记录保持可追溯 |

0045 迁移对 StageEvent、Action、Assessment 安装数据库级 append-only 更新/删除保护。商机当前字段、合并撤销和截止替代仍通过受控事务更新；这些可变表不宣称全表 append-only。来源、草稿和记忆各自的历史与审阅合同见对应文档。

## 2. API 和角色

下表路径统一加 `/api/commercial`。读取仍受来源权限约束；最低角色不等于可读所有空间资料。列表返回裸数组，客户/商机最多读取最新 200 条，没有 cursor 分页合同。

| 方法与路径 | 最低角色 / 附加限制 | 请求与返回 |
|---|---|---|
| `GET /spaces/{space_id}/assignees` | reviewer | 当前空间活动 reviewer/editor/owner 的 `{user_id,name,role}[]`；不开放成员管理接口 |
| `GET /accounts?space_id=…`、`GET /accounts/{id}` | viewer | 客户及可读关系/合并历史 |
| `POST /accounts` | reviewer | `space_id,name,idempotency_key`；可选 `signal_ids`、强标识对、`parent_id,legacy_slug`；返回客户 |
| `POST /accounts/{id}/merge` | editor | `target_id,expected_revision,reason,idempotency_key`；返回合并记录 |
| `POST /account-merges/{id}/undo` | editor | `{reason}`；返回保留原记录的撤销结果 |
| `GET /opportunities?space_id=…`、`GET /opportunities/{id}` | viewer | 商机、阶段历史、动作快照、最新诊断 |
| `POST /opportunities` | reviewer | `space_id,account_id,signal_id,title,owner_id,next_action,reason,idempotency_key`；可选含时区 `deadline` |
| `PATCH /opportunities/{id}` | reviewer 且为当前 owner；editor 可代改 | `expected_revision` 加 `owner_id / next_action / deadline` 中至少一项；不能清空 owner 或动作 |
| `POST /opportunities/{id}/stage` | reviewer 且必须是当前商机 owner | `expected_revision,stage,reason,exit_evidence,idempotency_key` |
| `GET /opportunities/{id}/assessments` | viewer | 诊断历史及当前 stale 状态 |
| `POST /opportunities/{id}/assessments` | reviewer | 人工诊断输入；保存规则结果并增加商机 revision，不改 owner/下一步 |
| `POST /opportunities/{id}/assessments/{assessment_id}/replay` | viewer | 用保存的权重与输入回放规则；返回两份摘要、matches、stale、结果，`external_calls=0` |
| `GET /opportunities/{id}/procurement` | viewer | 公告阶段、采购主体、项目/包、原文预算、截止状态和待补项 |
| `POST /opportunities/{id}/procurement/deadlines` | reviewer | 创建明确截止或 unknown；可指定被替代的截止 ID |
| `GET /today?space_id=…` | viewer | 可行动、待补证、有限探索、已结束四组，附规则版本 |

写入采用 revision 条件更新或幂等键。旧 revision、同 key 不同内容、并发冲突返回 409；缺少证据或不满足业务约束返回 422；未认证 401、当前权限拒绝 403、不可定位记录 404。不要把 409 当作直接覆盖的许可，应重新读取、核对变化后再次提交。

## 3. 客户主体与接受线索

名称相同不自动归并。`uscc` 输入规范化为 `cn_uscc`；任何强标识必须与所引用信号中已解析的强主体标识一致。当前来源解析对中国统一社会信用代码校验 checksum；schema 接受 `registration/official_uri` 并不代表已有来源适配器能核验这些标识。不满足时可省略强标识，先创建名称候选。

同空间相同强标识复用已有客户。集团/子公司用 parent 关系分开；祖先和后代禁止合并，不同强标识禁止合并。人工合并仅修改 source 的指向并追加历史，不重写商机原来的 account UUID。撤销要求 source 仍处于该次合并的 revision/目标，否则返回冲突。涉及撤权来源的合并理由和关联 ID 不会通过另一个可读客户泄漏。

`legacy_slug` 只保存为 `candidate_unmigrated` 别名，不自动导入旧报告，不把旧 slug 变成已确认客户。旧库和报告保留，但团队可见性需要独立迁移与授权。

接受线索必须指定可处理商机的活动空间成员、理由和下一步。`(space_id, signal_id, account_id)` 相同的再次接受返回原商机；新标题或新幂等键不会借此覆盖人工字段。创建写入 `lead` 和接受事件。来源反馈的 `not_relevant / research_only / needs_evidence` 等保留不接受/暂缓原因，具体反馈权限和回执见 [来源合同](intelligence-contract.md)。

## 4. 阶段与动作

正常顺序为 `lead → discovery → qualified → solution → proposal → won`，也可从未关闭阶段明确转 `lost`。不支持跳阶段或自动重开已 won/lost 的商机。所有变化都要求当前 owner、非空理由、至少一条当前有效原文引用和匹配的 revision。

| 进入阶段 | 当前诊断中必须为 yes 的额外条件 |
|---|---|
| discovery | `pain_value`：业务问题与价值 |
| qualified | `pain_value, stakeholder_path, timing`：价值、推进路径、时机 |
| solution | `pain_value, data_authorized, capability_fit`：价值、数据授权、已批准能力适配 |
| proposal | `pain_value, capability_fit, stakeholder_path`：价值、能力与推进路径 |
| won / lost | 本版没有额外字段规则；仍要求 owner、理由和当前引用。是否签署合同、是否满足丢单原因由负责人核实，不是自动合同语义校验 |

owner/下一步/跟进期限修改追加 Action 和同阶段事件，不覆盖历史。商机跟进期限与招标截止是不同字段。日期必须有时区，保存为 UTC；前端显示按运行端时区转换。模型或规则仅提出路线和问题，不能直接调用阶段确认替代负责人。

## 5. 证据和人工诊断

每个 `EvidenceRef` 包含 `signal_id,revision_id,span_id,quote`；quote 必须逐字包含在该信号当前 revision 的指定 span 中，且来源与商机同空间并可读。来源改版返回 409，错误引用返回 422。引用检查证明文字出处和访问范围，不能单凭字符串包含关系证明人的业务解释正确。

诊断请求包含 `expected_revision,idempotency_key,problem,problem_type`，可补 `value_baseline,current_process,one_off,facts,capability_review_id,memory_mode`。场景为 knowledge、automation、document、analytics、migration、process。事实判断维度如下：

| key | 人工判断含义 |
|---|---|
| pain_value | 业务痛点与价值是否明确 |
| timing | 购买/变化触发是否明确 |
| data_ready | 数据质量和范围是否就绪 |
| data_authorized | 数据使用是否已授权 |
| interface_ready | 接口与实施条件是否就绪 |
| capability_fit | 组织已批准的能力是否适配 |
| stakeholder_path | 负责人及推进路径是否明确 |
| qualification | 所需资格是否确认满足 |
| multi_step | 是否确有多步骤编排需求 |
| hardware_only | 范围是否仅为硬件 |

每项值为 yes/no/unknown，yes 和 no 都必须带原文证据；无证据时保留 unknown。输出标记为 `human_interpretation_with_source_quotes`。`capability_fit=yes` 还要求同空间当前有效的 `kind=capability` 草稿审阅，用途为 internal 或 customer_facing，且该项 span 不与客户数据/接口可行性的 span 重复，避免同证据双重计分。能力声明文字或记忆命中不能替代批准。

当前 `diagnose` 是确定性规则函数，不在后台让模型自动从文章判断需求。始终保留现有系统/流程比较基线；analytics 给出 BI/数据治理，migration/process 给出流程、规则或迁移服务；knowledge/document/automation 在数据质量或授权尚未确认时先补基础条件。数据条件满足后，knowledge 形成 RAG 候选，document 形成文档/视觉候选；automation 仅在接口与多步骤需要均为 yes 时形成 Agent 候选，否则保留规则流程。一次性任务不因非重复而排除。

结果包含路线、原因、最多三个发现问题、未知项、优先级区间和 `delivery_commitment=false`。来源 revision、组织配置 revision 或能力批准失效会使诊断 stale；普通下一步/owner 更新不自动撤销原诊断。任何来源撤权仍先于历史查看检查，不能通过诊断或阶段历史继续读取其引用。

## 6. 可解释优先级与回放

初始权重为业务价值 25、时机 20、客户数据/实施可行性 20、组织能力适配 20、推进路径 15，可由版本化组织配置调整，五项合计 100。每维 yes 贡献 `[权重,权重]`，no 为 `[0,0]`，unknown 为 `[0,权重]`。总下界/上界分别相加，coverage 是已明确维度的权重比例。它是规则排序分，不是赢单概率或模型置信度。

可行性：通常要求数据就绪和授权；automation 还要求接口就绪。migration/process 改用接口/实施条件的判断。供给适配独立使用能力批准，未知供给不抹除客户需求。

今日队列先处理已关闭、结果/终止公告、已过期投标截止、确认不符合资格、配置排除的纯硬件项目。负责人已不可用、覆盖不足 80%、资格未知或硬件需研究/伙伴协作时进入待补证；其余可行动。可行动/补证都按 lower 降序，再按跟进日期和 ID 排序，上界不用于抬高资料最少者。有限探索从补证中按覆盖较低优先取最多两条，是同一批机会的探索视图，不重复创建商机。

Assessment 保存 `commercial_priority_v1`、权重和 profile revision。replay 使用保存的输入/权重，只比较去掉 memory 的规则结果摘要，既不重发外部查询，也不重新计费。若历史算法版本不再可用，返回冲突而不是伪造同一算法回放。

## 7. 招标期限与更正

deadline 类型为 registration、question、submission、opening。请求必须包含 `notice_signal_id,kind,raw_text,evidence,idempotency_key`，可选 `at,replaces_deadline_id`。notice 必须是采购信号，raw_text 必须出现在精确引用中。

填写 at 时，原文要明确包含年/月/日/时/分，时间须与文字对应；只有日期或“另行通知”时保持 null/unknown，不能猜为当天零点。中国本地采购时间使用 `+08:00`，其他时区须有明确原文；保存为 UTC。格式校验不是通用自然语言时间理解，无法确定时由人补证。

更正只替代同商机、同类型、仍 active 的一条旧截止；新公告必须为 correction，且两个公告的强采购主体+项目号形成相同非空 project_key、明确包号形成相同非空 package_key。未知包号不会相互匹配。旧截止标 superseded、提醒停止，新的截止保留自己的来源。

输出截止状态有 upcoming、expired、unknown、stale、superseded；仅 upcoming 的 `reminder_active=true`。来源撤权的补充截止被隐藏，不再暴露原文，也不能据剩余可见信息轻率判定 upcoming。结果/终止公告或明确过期的提交截止使整体 ended，`bid_recommendation=do_not_bid`；其他情况仍为 `needs_qualification_and_human_review`。预算保留原文口径，不转成已确认合同额。没有自动投标或外部提醒发送。

## 8. Memmy / MemOS 与共享输出

`memory_mode` 省略时默认 local（本项目已审经验），none 跳过经验，memmy/memos/both 为单次显式选择。实际 runtime 检查当前 actor、组织开关、服务端目标和来源授权；未配置可返回 local-only。Memmy 对个人上下文，MemOS 对已审阅项目/团队经验。来源和当前权限仍是事实依据，经验不填充 unknown。

`private_memory_context` 只存在本次创建诊断的响应，共享 Assessment 仅保存 mode/status/content_persisted=false，不保存私人召回正文或 ID。读取历史和规则回放不返回先前私人上下文。前端整理内部审阅草稿只复制白名单字段与证据，排除 private_memory_context。草稿审阅绑定自身 revision/digest/purpose，不能作为外部发送、报价或投标授权。

## 9. 验证范围与已知限制

可检查 [业务测试](../../backend/tests/test_commercial_business.py)、[实际 API 三例闭环](../../backend/tests/test_commercial_closed_loop.py)、[固定合成路线样本](business-route-golden.synthetic.json)、[迁移测试](../../backend/tests/test_commercial_migrations.py) 以及独立记忆、来源和权限测试。最终通过数量与浏览器回执由集成验收记录维护，本文不重复写入易漂移数字。

本轮没有建立真实采购站点 ≥95% 字段覆盖、真实客户收益、真实 MemOS/Memmy 效果提升、自动商机概率模型、完整 CRM 同步或生产 SLA。业务可用性需要真实销售/SA 按 [启动手册第 8 节的反馈模板](quickstart-and-uat.md) 复核；人工录入的事实解释、供给能力和 won/lost 结论仍须相应负责人承担确认责任。
