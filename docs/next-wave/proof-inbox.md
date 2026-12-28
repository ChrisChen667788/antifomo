# 3.23 证明到期站内待办

## 业务操作

1. 经理在原有「标书核对」中试算延期影响，核实新截止、开标和履约日期。原试算接口继续只读。
2. 在本地 V3 候选服务中读取目标标包，再由经理明确确认这组日期。系统重新检查原卷、证明链、责任人及复核结果，为因本次延期新产生的失效风险逐条生成站内待办。责任人取自有效的页码分工，调用方不能指定收件人。
3. 责任人读取本人待办，可看到分卷、页码、行号、缺失节点及新日期。例如原证明覆盖至 2027 年 1 月 15 日，履约延至 16 日后，提醒同时指出履约日和连续覆盖缺口。证明覆盖至履约日当天仍有效。
4. 责任人确认已收到提醒，经理重新读取可看到签收时间。签收只代表收到通知。续证、补件及独立复核仍在原业务流程完成。

未分工、材料原先已有缺口、未经独立复核的条款计入经理的 `manual`，避免误报为延期导致的过期。经理需返回原卷处理。项目或证明资料变更后，旧提醒停止展示，经理端 `stale` 提示重新核对。当前按项目卷册修订统一失效，其他标包的更新也可能要求重算。

## 本地接口

[路由](../../scripts/next_wave/proof_inbox.py)供隔离 FastAPI 试用。向 `POST /api/commercial/opportunities/{oid}/review-lab/proof-inbox` 提交 JSON。使用真实测试团队会话，不通过链接或请求字段传递身份。所有请求必须指定精确标包。

| action | 传入字段 | 结果 |
|---|---|---|
| list | lot | 授权范围内的 items、stamp、revision、can_notify。经理可查该包当前签收情况，其他岗位仅看本人。 |
| notify | lot、stamp、revision、idempotency_key、confirmed=true、dates | 经理确认新的延期方案后整批写入。dates 包含 deadline、opening、performance，格式为 YYYY-MM-DD。截止必须推迟，开标和履约不允许提前，三个节点不得倒置。 |
| ack | lot、stamp、revision、idempotency_key、confirmed=true、notice | 仅对应责任人可以签收。读取该条 acknowledged_at 核对结果。 |

写入使用最近一次 list 返回的版本字段。重试相同命令时沿用同一个幂等键。更改日期后旧通知号和签收状态停止生效。冲突返回 409，请重读。身份、来源或标包不可用时终止操作。收件人没有相应标包权限，或跨包证明链包含其不可读的内容时，整批停止。读取、签收和重放均复查权限。

通知内容不含证明正文及证书编号。工作记录单独持久化，不改投标业务日期，不调用邮件、办公软件、外部消息或定时服务。未接入主服务、生产账号、自动公告监听或前端通知中心。

## 验收

[隔离测试](../../scripts/next_wave/proof_inbox_acceptance.py)以迁移后的临时 SQLite 库、原生登录凭据、合成 PDF 及固定业务时钟运行，独立挂载路由，不启动监听。覆盖正常签收、跨账号代签、重复提交、超期和撤回授权、变更日期、跨包证明链、旧来源、证明撤销及项目来源权限收紧。

在仓库根目录执行以下命令。

```sh
env WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false AF_TEST_CLONE_SCHEMA=1 PYTHONDONTWRITEBYTECODE=1 LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false DATABASE_URL=sqlite:// PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider --tb=short scripts/next_wave/proof_inbox_acceptance.py
```
