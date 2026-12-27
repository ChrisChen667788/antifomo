# 受控工具协议与本地草案

6.0–6.9 的本地演练。只计算权限、可见输入、证据核对、草案和复核记录。入口不会导入插件、执行声明的 runner、申请网络连接、审批、签发或写入项目。沿用[原有审阅任务](../../backend/app/services/commercial_harness.py)和[证据二代地址](references.md)。现有线上服务仍需另外部署协议与权限策略。

## 转换和回退

将以下 JSON 保存到本机，用 `backend/.venv311/bin/python scripts/next_wave/guarded.py convert legacy.json` 生成清单。旧插件必须另附明确授权声明，不能自行推断权限。只允许 template、langgraph、pydantic_ai 三种运行器代号。版本需为三段非负整数。

```json
{
  "plugin": {"name":"bid-review","version":"1.0.0","runner":"langgraph","task":"qualification"},
  "declaration": {
    "permissions":["evidence.read","draft.create"],
    "required":["price"],"optional":["term","owner"],
    "dependencies":[],"human_confirmation":true
  }
}
```

保留返回的 manifest 和 fingerprint。将这两个字段单独保存后交给 rollback 可还原旧版描述。若清单已改动则拒绝。回退不会重新启用缺少权限声明的调用。其他命令只接受 af.tool.2。访前准备、资格核验、合同、签发准备、对客沟通分别使用 visit_preparation、qualification、contract、issue、customer。任何主体都不能传入 approve、sign 或 send。

## 试跑与恢复

将命令中的 convert 换为 preview、draft、resume、history 或 review。以下是输入字段，完整合成数据见 [test_guarded.py](../../scripts/next_wave/test_guarded.py) 的 sample()。

1. 公共字段为 manifest、grant、at。at 是模拟执行时刻，时间都带时区。grant 包含 space_id、project_id、lot、project_revision（快照摘要）、tool（清单 fingerprint）、subject（调用者代号）、actor（human 或 model）、observed_at、expires_at、fields、permissions、limit。权限快照不能早于模拟时刻五分钟，过期或 revoked 一律拒绝。
2. preview 增加 context 字串字段表与可选 remove 列表。输出仅含清单与授权交集内的字段。不能删必需项。若插件声明 network.request，必须附具体依赖代号 dependencies。授权默认 offline，离线或目的地不在授权列表时仅列出依赖并阻断，明确允许后也只做本地预演。
3. draft 另附 projects 及 evidence。每项证据含 field、address、start、end，使用同一标包当前登记簿和 Unicode 码点半开区间。必须精确匹配输入。无引用字段进入 follow_up，不显示为确认事实。返回的 checkpoint 保存工具版本、引用地址、区间、结果摘要、上一步链接与整体校验值。草案含获准查看的值，需按原材料权限保管。
4. limit 例如 `{"calls":10,"milliseconds":5000,"memory_mb":512}`。分别约束本次流程的证据核对条数、累计执行毫秒数和当前 Python 进程峰值驻留内存。超限不交付局部草案。计时不含加载输入和用户暂停，使用单调时钟。内存由本机 resource 读取，属于协作式限制，不能隔离外部插件。恢复会重查先前引用。
5. stop_after 允许逐步暂停。resume 需要原输入、checkpoint、更晚且仍有效的 grant 与当前登记簿。重核空间、人员、清单、字段、授权、项目状态、全部已核证据。撤权、摘要变化或旧引用撤回时拒绝继续。完成的检查点不可再次恢复。
6. history 仅传公共字段和 checkpoint。退役时在 grant 指定 retired，允许原授权人员查看历史步骤，标记项目版本漂移，新请求返回 native_fallback。由原生工作台另行处理，不会自动转发。
7. review 另附 correction，包含链中 link、reviewer、note 和 kind。misquote、calculation、authority、stale 分别建议重选原文、复算、交回责任人和刷新依据。模型不能登记人工结论。人类复核者若查看另一调用者的结果，需在新授权中显式指定 review_subject。纠错记录指向原始校验值，不改写历史或批准草案。

离线输入由调用方提供。工具无法验证身份、授权文件真实性、时钟或线上撤权是否已同步。摘要只用于发现错配与误改。正式接入仍须由原服务读取身份、权限、最新项目和原件，并通过独立人工审批路径。

运行 `PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_guarded.py` 可复核本地流程。演练使用合成登记簿，三种预算分别测试，超时使用注入的单调时钟。
