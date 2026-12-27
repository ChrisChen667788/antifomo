# 沉默商机与销售预测复盘

这两个只读工具接收已获授权的本地导出文件。可用范围取决于导出时的账号和项目权限。工具不使用登录令牌、不连接数据库、不发送邮件，不会改动商机或自动分配任务。离线文件不能感知后续撤权，使用前须重新确认权限。仅在受控目录保存材料，勿提交导出原件。每个 JSON 输入最多 12 MiB，拒绝重复字段和符号链接。文件、时间或授权范围不合规时命令退出码为 2，错误不回显原始内容。

## 沉默商机回访

适用于销售晨会。使用同一时点的空间负责人商机组合和已核实接触台账。先按待回访清单核实，再决定是否联系客户。

- 商机文件取自 `GET /api/commercial/spaces/{space_id}/portfolio/pipeline` 的返回 JSON。该接口没有返回空间标识，必须用授权范围内完整的项目标识逐个传入 `--project`，与文件中的集合严格一致。采集时间必须含时区并匹配响应的上海业务日。
- 台账与 [重复联系核查](../../scripts/next_wave/handoff_audit.py) 共用 `Contacts` 契约，含 `space_id`、`rows`、`plans`。使用 `backend/.venv311/bin/python scripts/next_wave/handoff.py example contacts` 查看合成样例。须有客户接触凭证，两位不同人员分别提交与核验，且版本有效、核验时间不晚于导出。已撤销的证据全部作废。内部编辑、计划、草稿、未核实事项、服务记录不会刷新接触时间。
- 时间使用最近一次有效接触的 `confirmed_at`。按 UTC 实际经过秒数计算，输出采用 `--zone` 指定地区时区。阈值相等即进入待回访。初始小时数为线索 48、需求发现 72、确认条件 72、方案验证 120、商务提案 48。它们是可调整的试用假设，没有从历史客户行为推导。可传 `--thresholds limits.json`，如 `{"proposal":24,"solution":96}`。
- 输出按原始商机行号定位。无证据时单列 `no_verified_contact`，时长为空。已赢单与已失单进入 `closed`。不会把最近一次内部活动推断为客户回复。

在仓库根目录运行以下示例，变量指向同一批授权导出。多项目时重复传入项目参数。

```sh
backend/.venv311/bin/python scripts/next_wave/forecast_silence.py \
  --pipeline "$PIPELINE_JSON" --contacts "$CONTACTS_JSON" \
  --space "$SPACE_UUID" --project "$PROJECT_UUID" \
  --captured-at "$CAPTURED_AT" --zone Asia/Shanghai
```

## 销售预测复盘

从本空间 `GET /api/commercial/spaces/{space_id}/pilot/archive` 的授权归档中，按照 `manifest.json` 选择两份 `portfolio_checkpoint`，分别取当前负责人视图对应的 `blobs` 对象作为输入。无需将压缩包整体交给工具。基线编号与 `data.as_at` 应在判断时预先记录。命令校验输入一致性，不认证本地文件的真实性。

```sh
backend/.venv311/bin/python scripts/next_wave/forecast_review.py \
  --opening "$OPENING_JSON" --closing "$CLOSING_JSON" \
  --space "$SPACE_UUID" --baseline "$BASELINE_UUID" --cutoff "$BASELINE_AS_AT"
```

- 起点预测只读取冻结的 `facts.forecast`，不使用期末评级和金额回填。新增项目、起点已结案、缺少基线预测、期末不可见、未决等分开计数。结果须有签约或明确失单凭证。上海业务日期只精确到日，起点当天的结果无法证明先后，保守排除。
- 若结果来自起点可见的同一来源修订，即使段落不同也排除。多商机复用同一预测金额或决定段落时列入分摊不明，不重复累加。无法识别未归档的口头先验或其他系统提前泄露的结果。
- 方向命中率只计算 `likely`、`unlikely` 且结果明确的记录，无分母时为 `null`。金额按原币分别列预测、签约、预测减签约和逐笔绝对误差之和。已确认失单计签约零，已签金额缺失与币种冲突不参加金额计算。这两类可能仍有方向判断，不能把各覆盖计数相加。
- 可附加 `--reasons reasons.json`。失单原因由复核人提供，必须绑定同空间、期末快照、商机、失单证据修订与段落。允许 `price`、`budget`、`competition`、`fit`、`timing`、`procurement_cancelled`、`other`。缺省归入 `unknown_reason`，不从备注猜测原因。不同原因对偏差的贡献只作描述，不能作为因果证据。

```json
{
  "space_id": "<空间 UUID>",
  "checkpoint": "<期末快照 UUID>",
  "items": [{
    "opportunity_id": "<商机 UUID>",
    "revision_id": "<失单证据 revision_id>",
    "span_id": "<失单证据 span_id>",
    "reason": "price"
  }]
}
```

## 验收

```sh
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_forecast_silence.py scripts/next_wave/test_forecast_review.py
cd backend
AF_FORECAST_EXPORT_TEST=1 DATABASE_URL=sqlite:///:memory: WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false .venv311/bin/python -B -m pytest -q ../scripts/next_wave/test_forecast_export.py
```

单元及命令行测试覆盖时区、夏令时、时长边界、证据撤销、撤权缺失、同文修订、预测泄露、原币计算与错误脱敏。集成测试使用独立迁移的 SQLite 数据库和真实应用接口，生成两份授权快照，将新的采购结果修订作为失单依据。合成预测 80 CNY 的失单偏差为 80.00，未提交归因时列为未知原因。没有使用客户材料，未进行生产环境、实际销售节奏或长期预测准确率验收。
