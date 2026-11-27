# 2.12 工程验收记录

日期：2026-10-30。设计：R3-M1。工作分支：`codex/r3-commercial-212-214`。

## 结论与边界

六项工作包通过本次工程门禁，允许依赖项进入 2.13 开发。验收使用隔离 SQLite、临时 PostgreSQL 16 容器及合成账号，没有迁移用户现有数据库、连接付费模型或发布远端版本。软件包版本号暂保留历史 `2.9.5`；这里的 2.12 指开发里程碑，不表示 GitHub release。

R3-M1 明确了运行时迁移边界：团队来源研究使用新的 CommercialRun + SQL LangGraph checkpoint，冻结任务和回执复用已有 TaskEnvelope。旧 ResearchWorkflowEngine/ResearchJob 保留演示兼容；未迁移入口在 team mode 拒绝。不能把新运行时测试归到旧队列。所有自动只读放行明确标记系统策略，不伪造人工批准。

## 工作包与证据

| 工作包 | 实现及验证 |
|---|---|
| R2-212-01 | 组织/主题配置 schema、版本历史、CAS、同 key 幂等、默认待配置、三主题合成模板、Memmy/MemOS/promotion 开关默认关闭；能力范围文字不等于能力批准 |
| R2-212-02 | 口令哈希、会话撤销、真实 Principal、逐次 KnowledgeSpace ACL；跨空间、伪造 actor、撤权缓存和旧入口旁路负例；前端内存 token |
| R2-212-03 | 复用 TaskEnvelope/TaskReceipt；冻结摘要、预算、read-only 工具效果、旧 API 团队边界、未知结果 reconcile |
| R2-212-04 | 实际 LangGraph SQL saver、业务阶段 checkpoint、原子 claim/lease/fence、跨进程 kill/restart、取消及预算保留测试 |
| R2-212-05 | 人工草稿与历史、审阅绑定 revision/digest/purpose、接受/退回/拒绝、旧审阅失效、运行/成本/取消界面；审阅不授权外部发送 |
| R2-212-06 | 从空库与 0041 升级、预建表安全接纳、保留历史回退后重升、SQLite backup/restore 全表 hash 一致、PostgreSQL 全迁移、CI、60 条待标注样本骨架 |

## 已运行检查

- 最终后端身份/工作区/运行时及旧迁移修复集：49 passed；独立最新迁移集：3 passed，包含 PostgreSQL 16、SQLite、预建表和回退重升。
- 全前端：31 个文件、77 tests passed；ESLint、TypeScript、Next production build 通过；现有三个 Node 检查组 4 + 4 + 10 passed。
- 完整后端首次回归：858 passed、6 failed、1 skipped。6 项均为新增迁移后的旧迁移测试目标/预建表兼容问题，已修复并在上述定向集重跑通过。整套回归会在 2.14 集成冻结后再次执行，不把本记录写成一次全绿运行。
- `scripts/commercial_foundation_e2e.mjs` 真实 Chrome + HTTP 后端：9 个具名检查通过、0 page errors。覆盖登录、配置 revision、草稿、接受审阅、新版本使旧审阅失效、token 不落持久存储、成员/运行页面、退出清空。已检查合成截图可读性。
- 历史 SQLite `now()` 默认与 PostgreSQL 超长约束名兼容问题已修复；已有 SQLite 文件通过连接级兼容函数保留可写性；团队模式要求显式迁移，不自动 create_all。

本阶段没有真实销售/SA 人工业务验收，也没有证明 MemOS/Memmy 带来效果提升。60 条清单是样本骨架，不是 60 条已通过业务金标。

## 2.14 集成后的复验补充

上述计数是 2.12 阶段快照。最终集成已完成非微信总回归、SQLite/PostgreSQL 0045 迁移及合成浏览器复验，结果见 [2.13–2.14 验收记录](acceptance-2.14.md)；不再保留“整套回归待执行”的当前状态。后续所有版本遵守用户的微信测试暂缓要求，排除项不能计为通过。样本总清单已有 50 个合成工程样本和 10 个后续竞争能力待填位置，均未代替真实销售/SA 标注。
