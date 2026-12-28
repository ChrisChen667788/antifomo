# 3.37.0 · 服务单离线接续

[候选路由](../../scripts/next_wave/escalate_team.py) 给值班队长一份可领取、可追溯的项目内接续任务。它仅在 [3 系内部候选应用](../../scripts/next_wave/team_candidate.py) 暴露。默认应用、伙伴域和其他大版本不启用。不会修改服务单主责、关闭投诉、生成财务记录或发送外部通知。

## 从当班到接续

每次都使用自己的真实登录，向 `POST /api/commercial/opportunities/{oid}/review-lab/escalate-team` 发送 JSON。所有写入带唯一的 `idempotency_key`，使用 8 至 96 位字母、数字、下划线或连字符。超时重试原封不动重发。重复请求返回当前状态，不会延长心跳。

| action | 调用人 | 除 action 和写入键以外的字段 | 结果 |
| --- | --- | --- | --- |
| configure | 空间所有者 | case_id、case_revision、expected_revision、backup、lead | 按服务单版本登记备岗和队长，首次 expected_revision 取 0，后续取 status 的 revision |
| status | 空间所有者或本单三人 | case_id | 当前 roster_id、revision、主备状态、有效秒数和任务 |
| heartbeat | 仅该单主责或备岗本人 | case_id、roster_id | 按登录会话记录服务器接收时间。建议在值班时每 30 秒调用 |
| evaluate | 空间所有者或指定队长 | case_id、roster_id | 主备都离线时创建一条 pending 任务，重复检查保留同一条 |
| inbox | 本项目有复核权限的登录者 | 无 | 只返回本人仍有资格领取的 pending 任务，不包含投诉正文 |
| acknowledge | 该任务的队长 | case_id、roster_id、task_id | 确认接续，任务变为 acknowledged。业务处理仍须在服务单另行记录 |

服务单须处于未关闭的服务流程。主责取自服务单，主备都要有当前项目有效的 service 岗，队长要有 manager 岗，三人不能重复。所有调用首先验证会话、项目、来源和复核权限。服务单修订、交付基线或成员岗位授权变化后，旧配置失效，重新授岗不会恢复旧任务。所有者可通过 status 获取重新配置所需版本。仍有效的待领取任务不能被换班操作覆盖。

## 怎样判断离线

- 从未收到的心跳记为 unknown，避免把未经观测的成员标为离线。主备任一未知或在线都不自动派单。
- 每个岗位最多保留 16 个活跃会话。任一会话心跳未满 90 秒且登录有效就在线。退出即不再计入，90 秒整视作过期。客户端不能提交身份、时间或在线结论。
- 项目写锁与工作记录版本共同约束并发。心跳与任务保存在同一单据的独立工作记录，按配置隔离。仅存带配置标识的会话摘要，不写令牌。
- 恢复在线不会抹去未领取任务。队长签收后，持续离线不会反复产生相同任务。恢复后再次双离线可发起新任务。

## 隔离复验

从仓库根目录运行 [实测脚本](../../scripts/next_wave/escalate_team_acceptance.py)。测试用临时 FastAPI 只载入本路由。登录、服务单、授权及数据库迁移均使用原生实现，时间边界通过推进测试时钟验证。

```bash
PYTHONPATH=backend:backend/tests:scripts/next_wave AF_TEST_CLONE_SCHEMA=1 \
DATABASE_URL=sqlite:// COMMERCIAL_TEAM_MODE=false WECHAT_AGENT_AUTO_START=false \
WECHAT_URL_SEARCH_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false \
RESEARCH_JOB_WORKER_ENABLED=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock \
LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/escalate_team_acceptance.py -p no:cacheprovider
```

边界仍需明确。当前依赖调用方主动发送心跳和触发检查，不安装后台任务。传输中断可能导致心跳过期，离线只表示本项目缺少有效在线信号。尚未连接值班客户端、真实人员排班或外部呼叫系统。每次心跳都写审计版本，长周期部署前应压测记录增长和数据库锁等待。
