# CRM 本地联调预览

适用 5.10–5.19。销售运营可先核对客户归属、双边差异与游标，再由已授权的原服务复核。采用[现有 CRM 只读匹配](../../backend/app/services/commercial_crm_match.py)的空间、系统、环境、外部编号和修订字段，以及[工单同步](../../backend/app/services/commercial_service_sync.py)的回执结构。工具没有网络和文件写入接口，不接收登录凭据、租户地址或写权限。所有命令输出 connected、written 均为假。

在仓库根目录运行 `backend/.venv311/bin/python scripts/next_wave/crm.py inspect sample.json`。以下仅为演练，不发送任何内容。每个命令都需要同样结构的 scope。system 为 1–48 位的系统代号，environment 只接受 loopback 或 sandbox。操作者需先确认该空间有权查看所提供资料，离线文件声明不能验证实际账户。除了 inspect 外，其他命令的结果可能含客户名称、合同编号和金额，须按原授权保存。

```json
{
  "scope":{"space_id":"b762fce2-c347-469d-8cc5-7b7ed94ae17c","system":"fixture","environment":"loopback"},
  "permissions":["account_lookup"],
  "object_type":"account",
  "expected":{"name":"text","owner":"text","quota":"number"},
  "samples":[{"object_type":"account","external_id":"a","external_revision":1,"updated_at":"2026-11-01T08:30:00Z","name":"示例单位","owner":["甲","乙"]}]
}
```

## 逐项核对

- **inspect** 只读字段形状。样例会指出 owner 多值覆盖风险及 quota 缺失，不回显样例值。允许 account_lookup 和 opportunity_lookup，object_type 分别为 account 或 opportunity。expected 支持 text、number、boolean、multi。
- **map** 接收 accounts，必需 external_id、external_revision、name、identifier_scheme、identifier_value、branch。可附 aliases、merged_into、parent 及 contracts。合同包含 id、currency、paid。只有明确声明且法人标识、分支状态与上级一致的合并链才能汇成同一索引。保留每个旧 ID 的名称、合同和历史到账，同一法人未声明合并时列为 possible_duplicates。多币种独立合计。缺失目标、循环及重复合同均拒绝。
- **pull** 接收 page，含 scope、cursor、after、changes。首游标为 start。每个变更含 external_id、external_revision、account_ref、lot_id 和 action，取 upsert 或 delete。可选 issued 按外部商机编号列出已签发材料编号。将完整输出的 state 带入下一次请求。重读相同页不产生事件，篡改同页、跳页、客户与标包漂移会被拒绝。外部删除进入 quarantine，材料索引随状态保留。checksum 用于发现不完整保存，不能证明来源可信。没有自动恢复已删除记录的路径。
- **balance** 接收 local 和 remote 两组商机。每条包含 external_id、account_ref、lot_id、stage、amount、currency。阶段名称需事先统一，钱款用非负十进制字符串，最多两位小数，币种 CNY、USD、EUR。按阶段和币种分别给出双方数量、金额及本地减外部差额。另列双边缺记录和同一外部 ID 的逐字段差异，即使总额一致也保留。
- **propose** 接收三条同一商机记录 baseline、local、remote，另附 local_revision、external_revision 和 owners。例 `"owners":{"a":{"local":"sales","remote":"ops"}}`。阶段和金额分别比较，金额与币种不可拆分。若同一字段两端同时改成不同值，列出双方责任人且不给确认码。无冲突时可用 confirmation 回填 confirm 再核对。reviewed 仅表示文件与人工选择一致，不能代替系统审批。
- **retry** 仅复核 case_status 原始请求。request 必含 request_id、space_id、external_id、field、value、expected_revision，均为字符串。若有原回执号可附 receipt_id。未查账时提示 query_original。通过授权系统按原号查得回执后附 lookup_scope 和 lookup。逐字核对原请求六个字段与完整回执号。applied 提示已入账，rejected 要求更新版本后重新审批。超时、缺失和不符均不得自动重试。无法验证离线文件是否确由外部系统签发。

## 验证边界

`test_crm.py` 检查合并图、关联公司、脱敏、字段漂移、隔离、重放、删除、确认冲突与对账。独立 `test_crm_export.py` 复用仓库的 Reader 和 Ledger 夹具，模拟在临时 SQLite 已提交一笔工单但调用方丢失响应，再按原请求查账，确认账本仍只有一笔。没有真实 SaaS 调用、真实财务或生产凭据。环境变量 AF_CRM_EXPORT_TEST=1 与 DATABASE_URL=sqlite:// 缺一时不加载该夹具。离线结果不能代替授权沙箱的分页一致性、限流、并发审批或生产验收。
