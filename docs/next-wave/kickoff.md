# 从交付启动到失败复验

适用于销售、售前向交付交接签发范围，交付负责人和指定验收人复核执行条件。工具在本机读取 3.29–3.30 的七文件归档核查结果与补充计划，只生成待办、工时与复验交接单。它不会替用户接收项目、批准变更、发起签章或向客户发送材料。

## 可运行的同题演练

在仓库根目录执行。演练全部使用合成标识、假设工时和模拟证据摘要。

```sh
PY=backend/.venv311/bin/python
APP=scripts/next_wave/kickoff.py
for CASE in blocked exception cycle failed corrected changed rechecked
do
  "$PY" "$APP" example "$CASE"
done
```

|场景|应观察的结果|
|---|---|
|blocked|缺验收人、先决条件与例外估时，不允许进入启动复核|
|exception|合同外工作 75 分钟，等待重新确认，未混入原计划|
|cycle|第 1、3 项互为前置，返回闭环行号，不给出可执行日期|
|failed|启动条件齐备，验收步骤 2 失败，复验只列第 2 步|
|corrected|第 2 步附新证据通过，第 1 步证据不变，允许交人工复核|
|changed|第 1 步当前证据被替换，仅第 1 步需要重测|
|rechecked|第 1 步完成新一轮验证，沿用第 2 步未变证据|

用临时目录检验从失败、纠正到证据变化后的连续交接。以下命令仅生成演练数据。

```sh
D=$(mktemp -d)
PY=backend/.venv311/bin/python
APP=scripts/next_wave/kickoff.py
"$PY" "$APP" example failed --part release > "$D/release.json"
"$PY" "$APP" example failed --part scope > "$D/scope.json"
"$PY" - "$D" "$APP" <<'PYTHON'
import json, pathlib, subprocess, sys
root=pathlib.Path(sys.argv[1])
app=[sys.executable,sys.argv[2]]
scope=json.loads((root/"scope.json").read_text())
args=[v for k,x in scope.items() for v in ("--"+k,x)]
previous=[]
for case in ("failed","corrected","changed","rechecked"):
    plan=root/(case+".json")
    plan.write_bytes(subprocess.check_output(app+["example",case,"--part","plan"]))
    cmd=app+["review","--release",str(root/"release.json"),"--plan",str(plan),*args,*previous]
    report=root/(case+"-report.json")
    report.write_bytes(subprocess.check_output(cmd))
    output=json.loads(report.read_text())
    print(case, output["acceptance"]["cards"][0]["retest_rows"],output["retest_handoff_reviewable"])
    previous=["--previous",str(report)]
PYTHON
```

预期依次为 `[2] False`、`[] True`、`[1] False`、`[] True`。所有阶段的 `automatic_acceptance` 和 `delivery_allowed` 都是 `false`。

## 实际输入

将 [release_archive.py](../../scripts/next_wave/release_archive.py) 已核验的完整 JSON 输出另存到受控目录。`--expected` 使用签发时独立保留的 `snapshot`，不能用事后临时计算的值冒充原记录。用 `example failed --part plan` 查看可直接修改的结构。真实项目不可沿用示例证据或 ID。

```sh
backend/.venv311/bin/python scripts/next_wave/kickoff.py review \
  --release "$RELEASE_JSON" --plan "$PLAN_JSON" --space "$SPACE_UUID" \
  --project "$PROJECT_UUID" --lot "$LOT_CODE" --expected "$SNAPSHOT_DIGEST"
```

后续复验追加 `--previous "$LAST_REPORT_JSON"`，传入上次保留的报告。源归档仅有签发依据与范围摘要，空间、商机和标包仍须由有权人员核实。核查时将它们与计划逐项比对，并绑定进确认、测试版本和交接摘要。摘要不是电子签名，无法证明离线文件确实来自有权用户。每份输入限 12 MiB。

### 3.31 启动会待办

填写不同的交付负责人和验收人。每个冻结的范围章节至少一条已核实的先决条件，且填写的条件全部须有证明摘要、核验人和不晚于采集时点的核验时间。撤销、待定、无证明或缺责任人均阻断。通过仅表示可供人工启动评审。业务人员仍需确认是否漏列先决条件。

### 3.32 合同外请求

每次请求独立计算 `basis`，绑定请求摘要、提交人、估时、排除条款和交付上下文。首次缺少工时返回 `estimate_required`，未知与零分开。填写工时后由独立验收人核实并登记凭证、时间、最新 `basis` 和决定。变更估时须重核。拒绝的额外请求不计入合同工时，同意变更也必须重新冻结合同条件。此处不记录真实账户授权。

### 3.33 依赖网络

每项任务指定范围章节、连续自然分钟和前置项 ID。返回源行号、依赖行、最早和最晚启动时间、余量与最早完工时刻。按 UTC 计算后转换至指定地区时区。演练中前两项并行 45、60 分钟，末项再用 60 分钟，共 165 分钟工作量，最短历时 120 分钟。负余量和环路阻断。未纳入班表、节假日、资源互斥或实际人员容量。

### 3.34 测试卡

按冻结验收章节配置环境摘要、顺序步骤、操作摘要和期望结果摘要。首次用空的 `attempts` 取得卡片 `version`。实测后登记版本、独立测试与核验人员、运行时间及每步结果，核验人须对应当前验收人。环境、步骤、人员或冻结内容变化后旧版结果不能沿用。此工具核查记录，不运行用户测试脚本。

### 3.35 失败复验交接

每次尝试使用上次返回的 `next_number` 和 `previous`。只提交重测步骤的新结果及新证明。以受控材料的最新摘要填入 `current_proofs`。失败、材料缺失或变化分别返回原因，未变化且同版本的通过项可沿用。提供上次报告后会检查历史链、卡片是否消失和待复验项。仅改回原摘要不足以解除上次已经发现的异常。若遗漏历史报告，工具无法独立发现完整尾段被删除。当前不读取原始证明、检测造假或代替现场验收。

## 验证

```sh
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_kickoff.py
cd backend
AF_KICKOFF_EXPORT_TEST=1 AF_ARCHIVE_EXPORT_TEST=1 DATABASE_URL=sqlite:///:memory: WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false .venv311/bin/python -B -m pytest -q ../scripts/next_wave/test_kickoff_export.py
```

35 项单元与命令行测试通过。另 1 项集成测试使用隔离迁移库和真实应用交付包接口，恢复归档后读取其冻结范围，核实缺少验收人时会重新阻断。输入是合成业务材料，PDF 使用测试替身，未验收真实办公软件分页或客户交付。
