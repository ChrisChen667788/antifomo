# 5.7 伙伴附件交付实验

销售团队对同一标包的外发文件换版时，伙伴需要重新签收。主办方可以核对当前版本的签收状态，伙伴只能领取明确分配给自己的附件。此实验挂在 [V5 候选工厂](../../scripts/next_wave/team_candidate.py) 的两个隔离应用上，默认没有任何可交付文件，不改主服务和线上数据库。

## 授权与文件范围

`create_app(5, audience="host")` 供原绑定的发起经理使用，`create_app(5)` 供受邀伙伴使用。二者应共享同一隔离测试数据库及同一份管理员线下审核清单。由受控装载程序在两端分别配置下列映射，不能由上传请求提供、自动信任首次上传或按企业名称匹配。

```python
app.state.partner_pdf_pins = {
    (str(project_uuid), str(invitation_uuid), "A"): frozenset({approved_sha256_hex})
}
```

每次操作检查有效登录、空间与项目权限、组织、目录身份、邀请、协议期限、标包、当前 `af.partner.2` 双方绑定与读取权限。只有原发起经理可以交付或撤回，仅指定伙伴可以下载或签收。即使给出正确链接，其他伙伴、审阅人、主办经理仍不能从访客入口代领。清单撤销后伙伴不能继续下载或签收，发起经理仍能撤件。

仅允许 256 KiB 以内的经批准静态 PDF 1.x。只校验字节摘要、文件边界及部分风险标记，不调用 PDF 解析、渲染、解压或外部服务。标记过滤可能误拒，不能代替上游审查、恶意软件检测及内容净化。清单中的 SHA-256 必须来自事先审核过的字节。

## 调用顺序

双方使用独立登录会话，向各自应用发送 `POST /api/commercial/opportunities/{oid}/review-lab/partner-pdf/{invite}`。所有 JSON 传入精确的 `lot` 和 `action`。写操作另需当前 `revision` 与唯一 `idempotency_key`。并行写冲突后重新读取状态，重试同一命令返回最新可见状态。

|操作|调用方|输入及响应|
|---|---|---|
|status|双方|返回当前 revision 和文件元数据，未交付时 file 为空。无正文或签收凭据。|
|upload|发起经理|提交 reviewed=true 和规范 Base64 的 pdf。换版沿用操作，版本递增，旧链接、旧签收与旧凭据失效。|
|open|受邀伙伴|提交 file 内的 link、version、sha256。返回禁止缓存的 application/pdf 附件和本版 X-Partner-Receipt 响应头。|
|ack|受邀伙伴|先比对下载字节与摘要，明确确认后提交上述三项、confirmed=true 和响应头中的 receipt。|
|withdraw|发起经理|提交上述三项文件标识。撤回后再次打开或签收失败。|

签收证明持有该版本的响应凭据且该账号作了确认，无法证明人员已完整阅读。撤回阻断后续访问，无法收回对方已下载的副本。隔离库用有版本的工作记录存储合成小文件与签收状态，历史修订仍包含旧字节。生产部署前需解决加密存储、历史保留和删除、审计及密钥管理。禁止在访问日志中记录正文、响应凭据或登录令牌。

## 离线验收

在仓库根目录使用后端测试环境。测试通过真实登录接口创建合成账号会话、迁移临时 SQLite 库，以内存 HTTP 客户端访问两个候选应用，不开放监听。未测试外部企业网络、真实客户资料、前端及生产吞吐。

```sh
env WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false AF_TEST_CLONE_SCHEMA=1 PYTHONDONTWRITEBYTECODE=1 LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false DATABASE_URL=sqlite:// PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave AF_PARTNER_FILES_TEST=1 backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider --tb=short scripts/next_wave/test_partner_files.py
```

[测试用例](../../scripts/next_wave/test_partner_files.py)覆盖两版 PDF 逐字节下载、换版与签收重试、旧凭据、并发旧修订、撤件、域与标包越权、清单回收、邀请到期、绑定撤销、人员停用和风险文件拒绝。
