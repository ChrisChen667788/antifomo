# 5.5 伙伴离职后的本地会话回收

## 验证对象

一名专用伙伴员工在两个客户端登录。组织管理员确认离职后，原有伙伴邀请立即失效，但此前建立的本地登录会话仍可能用于访问账户页。空间实际所有者先预览影响，再明确确认，实验服务在同一事务内停用该专用登录凭据、撤销未回收会话并写入带执行人和时间的记录。保留成员关系和既往审计信息。

此服务只接受本次演练程序新建的合成账号。后端使用内存 SQLite 和独立 FastAPI 测试客户端，不启动监听。没有外部身份服务、企业 SSO、真实伙伴或生产数据库操作。主办方应用即使挂载路由，缺少绑定的实验环境也会拒绝执行。

## 保护条件

- 登录会话必须有效，发起人必须是当前空间实际所有者且在目标组织内有效。客户端只能指定组织和成员，不能填入目标登录账号。
- 组织必须已正式确认停用。比对停用前后最近的成员版本，检查岗位、身份核验、身份代次、目录标识、邀请与所属伙伴企业。单纯提交待审名单不能触发回收。
- 只允许与本轮内存数据库绑定、通过 `LocalLab.provision` 创建的全新账户。既有账户、文件数据库与其他数据库连接均拒绝。没有 HTTP 注册实验账号入口。
- 成员仅有该空间的 reviewer 成员关系，身份代次不能变化。原生登录凭据具有默认岗位，测试显式拒绝内置销售岗，并分配伙伴岗。组织与各项目不能有普通业务岗、其他企业身份或代岗。检查工作记录和指向用户的数据库外键，存在其他所有权、业务关联或无法确认的情况即中止。保守检查可能阻断只剩历史关联的账号。
- 预览绑定当前所有者会话、组织修订、离职身份与全部未撤销会话。出现新登录、身份变化或授权新增须重查。回收后的相同命令不能重复执行。预览的 sessions 为未撤销记录数，可能含已自然过期的会话。

## 隔离接口

[实现](../../scripts/next_wave/partner_departure.py)导出 `router`。仅供主办方隔离应用挂载。内存测试夹具创建 `LocalLab(db)` 并绑定到 `app.state.partner_departure_lab`。复现请使用下方测试命令。

对 `POST /api/commercial/spaces/{space_id}/review-lab/partner-departure` 依次提交两次 JSON 请求。二者均携带经服务端验证的所有者登录会话，并指定 `organization` 和 `member`。

| 操作 | 请求字段 | 返回 |
|---|---|---|
| 预览 | action=preview | stamp、sessions、local_only |
| 回收 | action=revoke、上步 stamp、confirmed=true、唯一 idempotency_key | disabled、revoked_sessions、local_only |

无授权或实验环境不符返回 403，条件不满足或已变化返回 409，未登录返回 401。不可将该候选逻辑直接用于真实租户。外部账号生命周期与跨节点并发不在本次验收范围。

## 复现

[场景测试](../../scripts/next_wave/partner_departure_acceptance.py)将 pytest 临时团队的已迁移数据库复制进独立内存引擎。通过原生认证接口登录，复核组织目录、岗位变化、业务权限与账号状态。运行时不会读取默认工作库。

```sh
env WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false AF_TEST_CLONE_SCHEMA=1 PYTHONDONTWRITEBYTECODE=1 LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false DATABASE_URL=sqlite:// PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider --tb=short scripts/next_wave/partner_departure_acceptance.py
```
