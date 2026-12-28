# 3.29 · 签发时固定交付承诺

售前需要将每一段承诺归入交付范围、明确排除项或验收条件。签发人通过此入口确认分类，负责人随后批准三卷文件。交付人员在取得项目与标包权限后，可以核对签发时的分类和原文版本。签发或审批不会触发发送、上传或通知。

## 启用和边界

[候选入口](../../scripts/next_wave/issue_snapshot.py) 只在 [V3 隔离服务](../../scripts/next_wave/team_candidate.py) 的 `create_app(3)` 挂载。使用独立开发库并按原生应用完成迁移、登录和项目授权。**此入口会修改所连接数据库中的正式业务记录**，请勿连接生产库。默认工作台的 [投标复核](native-bid.md) 仍为只读。用旧入口签发的历史稿不补录、不推断当时分类。

```sh
# 先把 DATABASE_URL 指向空白、已迁移、允许写入的隔离库
PYTHONPATH=backend:scripts/next_wave COMMERCIAL_TEAM_MODE=true \
  WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
  backend/.venv311/bin/python -m uvicorn team_candidate:operations_app --factory --host 127.0.0.1 --port 8393
```

所有请求使用原生团队登录会话，发往 `POST /api/commercial/opportunities/{oid}/review-lab/issue-snapshot`。无匿名路径，也不接受请求体指定操作者。

## 使用顺序

1. 提交 `{}`，仅显示当前账号可见的项目标包。选定 `bid_id` 与 `lot` 后，提交 `{"action":"prepare","bid_id":"<标包 UUID>","lot":"A"}` 获取获权章节、实际修订号和正文指纹。原生标书存在阻断项时，应回到原生流程处理。不得以准备结果替代正式签发资格检查。
2. 核对每段文字。将章节 ID 放进对应组，每个章节恰好出现一次。范围和验收均必填，排除项可为空。签发人需有编辑权且未参与本稿撰写、编排等利益冲突操作。示例仅为字段示意，请使用准备结果中的真实修订、指纹和 ID。

```json
{
  "action": "sign",
  "bid_id": "<标包 UUID>",
  "lot": "A",
  "expected_revision": 12,
  "bid_revision": 11,
  "expected_sha256": "<当前正文 SHA-256>",
  "terms": {
    "scope": ["<章节一 ID>"],
    "exclusions": ["<章节二 ID>"],
    "acceptance": ["<章节三 ID>"]
  },
  "confirmed": true,
  "idempotency_key": "<本动作唯一请求键>"
}
```

3. 保留返回的 `snapshot`。在原生流程中分别完成汇总、技术和来源三卷的文件格式核读，提议人通过 `propose_release` 指明接收人及有效期。具有所有者权限的另一人再次核对清单，在同一接口提交 `action=approve_release`。保留 bid_id 和 lot，使用最新 expected_revision、bid_revision、dispatch_revision，另传签发时的 snapshot、recipient、reason、提议的 files 七项摘要（按原顺序）、confirmed=true 和一个新 idempotency_key。审批请求不接受 terms。
4. 再次 `prepare` 可核对 signed 与 approved 两份凭据。approved 关联原始签发摘要、派发审批修订、清单摘要和逐字节重组的归档摘要。登记回执与核对回执后保留原审批版本。撤回派发后不再展示该审批，撤回签发后该稿不再展示为有效签发。历史记录保留在版本库里。

## 一致性与验收

- 每次读取和重试都重查当前身份、项目、可见标包和来源。重复同一请求仅在对应有效版本返回原结果。角色不符、修订变化、过期或内容冲突需重新检查，不能仅换请求键重放。
- 先锁项目，再让原生业务写入与独立的 `wave_issue_snapshot_v1` 工作记录使用同一数据库连接和外层事务。签发与审批是两次独立人工操作，各自的业务写入与快照一起提交或回滚。审批失败不撤销先前独立成功的正文签发。
- 快照保存签发人标识、归类、章节 ID、措辞摘要、回执及版本关联。原文仍由原生标书保存。快照不复制原文、接收人或审批意见。它无法证明已实际送达或经客户确认。
- 隔离用例使用真实迁移的 SQLite、合成团队原生登录、进程内 HTTP、原生三卷转换队列及合成 PDF 渲染替身。覆盖签发与撤回重签、拒绝作者和错误标包、拒绝重复或遗漏分类、故障回滚、旧签发拒绝补录、清单错序、审批及撤回。未覆盖 PostgreSQL 多节点并发、真实排版、真实客户签收或法律效力。

```sh
PYTHONPATH=backend:backend/tests:scripts/next_wave DATABASE_URL=sqlite:// \
  AF_TEST_CLONE_SCHEMA=1 WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
  LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false RESEARCH_JOB_WORKER_ENABLED=false \
  PENDING_ITEM_RECOVERY_ENABLED=false backend/.venv311/bin/python -B -m pytest -q \
  -p no:cacheprovider scripts/next_wave/issue_snapshot_acceptance.py
```
