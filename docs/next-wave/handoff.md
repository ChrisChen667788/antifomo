# 代岗交接与重复联系核对

服务负责人交出三张工单，接班人只接其中两张、退回另一张，随后归还一张。主管需要知道每条的责任人，还要避免代岗结束后继续办理。另一种场景是销售和售前都已就同一验收主题联系客户，交付再次联系前应先核对已有回执。

两个离线检查都只读显式提供的脱敏 JSON，不启动业务服务、不联系客户、不授予权限、不代替正式交接。输出用输入行序号定位，责任人仅标为原负责人或接收人。所有结果均带 `authorization: false`。

## 复现合成样例

在仓库根目录执行。只有以下示例命令将合成数据写到临时目录。检查程序不写业务记录。

```bash
PY=backend/.venv311/bin/python
CLI=scripts/next_wave/handoff.py
D=$(mktemp -d)
for part in snapshot journal contacts
do
    "$PY" -B "$CLI" example "$part" > "$D/$part"
done
SPACE=00000000-0000-0000-0000-000000000001
PROJECT=00000000-0000-0000-0000-000000000002
"$PY" -B "$CLI" handoff --space "$SPACE" --project "$PROJECT" \
    --snapshot "$D/snapshot" --journal "$D/journal" --simulate-at 2026-04-15T11:30:00Z
"$PY" -B "$CLI" handoff --space "$SPACE" --project "$PROJECT" \
    --snapshot "$D/snapshot" --journal "$D/journal" --simulate-at 2026-04-15T12:00:00Z
"$PY" -B "$CLI" contacts --space "$SPACE" --project "$PROJECT" \
    --snapshot "$D/contacts" --hours 48 --simulate-at 2026-04-15T11:30:00Z
```

第一条交接核对依次得到已归还、已退回、已接收。第二条到期时第三张工单仍保留接收人责任，继续办理被阻止，等待原负责人明确收回。第三条识别 2 条已有对客证据、1 条内部记录，提示跨岗位重叠及交付再次联系前复核。退出码 0 表示本批无需额外核对，1 表示有待核事项，2 表示输入或范围不符。正常检查去掉模拟时刻，使用本机当前 UTC 时间。

## 从获授权的数据生成输入

沿用样例结构。每个文件最多 12 MiB，所有人员、项目、工单、客户、主题和版本标记使用一致的随机 UUID 映射。禁止加入姓名、电话、邮件正文、签名、工单原文或自由文本理由。映射表独立保管。工具没有自动导出或后台同步功能。

**交接快照**沿用 [人员岗位](../../backend/app/services/commercial_people.py) 的成员版本、岗位更新、项目限定和授权时段，使用原生岗位类型。只保留 `users` 的 `persona` 与 `pin`。从[服务工单](../../backend/app/services/commercial_portfolio_site.py)提取在交接中的 `owner`、`revision` 与 `offer`，去除备注。明确岗位来源 `via`，代岗还需固定对应的岗位更新版本。工作台简略成员列表缺少版本字段，不能替代此快照。

**逐条登记**由授权操作人在外部脱敏日记 `journal.entries` 按时间追加，每行记录工单、操作人、时间、预期版本、唯一请求号、动作与理由码。成功后该工单版本加一。重复请求只计一次，同号不同内容拒绝复算。单行操作错误不改变其他工单。

| 动作 | 责任与理由 |
| --- | --- |
| `accept`、`return` | 到期前由指定接收人分别登记接收或退回。未接收时原负责人继续负责。退回必填理由，如 `missing_evidence` |
| `progress` | 仅检查接收后继续办理的资格。代岗有效期含开始、不含结束，成员版本、岗位版本或授权人资格失效则阻止 |
| `hand_back` | 接收后在有效代岗期内逐条归还，须填理由，如 `handoff_complete`。要求原负责人仍有直接岗位 |
| `reclaim` | 接收人资格失效后，原负责人可用 `coverage_ended` 显式收回。到期不会静默换人 |

**联系记录**使用[交付回执](../../backend/app/services/commercial_delivery.py)中的确认时间、独立核验状态、凭据摘要、提交人、核验人及版本。另补充经组织核准的客户和主题代号、当前版本、岗位与对客范围。电话和会议需提供相同结构的独立核验资料。跨项目核对时对每个获准项目重复传入 `--project`。按实际接触时间回看 1 至 720 小时，按客户与主题精确归组，每个岗位仅列最近一行。相同摘要重复证据去重，撤销覆盖旧记录。内部动作、草稿、失败、待核、自核和过期版本不触发提醒。

## 验证边界

`backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_handoff.py -p no:cacheprovider` 通过 50 项合成测试。另在内存隔离环境对照原生 `commercial_people.effective` 的 128 组代岗条件，结果一致。离线规则额外固定岗位来源，无法自动感知快照之后的调岗或撤权。需要重新导出并以服务端实时鉴权为准。客户主题依赖显式映射，回执只能证明有过相关接触，不能断言客户被打扰或同意后续沟通。
