# 3.7、3.8、3.10、3.24 · 从项目原始记录核对变化

[候选接口](../../scripts/next_wave/review_delta.py) 仅作只读复核。需要原应用签发的有效团队会话、已迁移的独立开发库，以及项目和对应岗位权限。没有发送、写回、承诺批准或自动改价动作。默认工作台的会前清单、销售回访和投标预览保持原有行为。

V3 候选服务统一入口为 `POST /api/commercial/opportunities/{oid}/review-lab/delta`。所有请求均用原生 Bearer 会话。请求示例用占位符表示业务标识。返回中的 digest 用于核对本次结果，不能取代登录凭据。

## 17 / 18 · 会议准备与会后复核

1. 会前发 `{"action":"meeting","role":"sales"}`，保存返回的 revision。销售用 sales，售前用 sa，经理用 manager。个人只看本人当前岗位可查的行动，经理可切换查阅三个岗位。问题取自客户决策链的已登记行动，按岗位补充预算决策、技术验收或授权追问。按截止排序，仅展示未解决或仍需复核的事项。
2. 在现有客户决策链中登记答复、预约或授权调整。会后发 `{"action":"meeting","role":"sales","before":12,"expected":15}`。before 是上次记录的真实决策链修订。expected 可省略，提供时必须是当前修订。
3. changes 按同一行动对照两版责任人、客户、授权、标包、截止、依赖与任务范围。有效回执给出原始引用、段落、字符位置与意见。wording 列出两段文字的增删改和字符偏移。回执撤回、授权失效或证据位置不符时不重现旧引文。原信号版本或客户绑定改变需重新核对。旧状态按当前权限重算，不能复原用户曾经拥有的读取权。

此处处理原生决策链的行动和回执，不从未登记的会议录音推断承诺。没有两段均可复读的原文时 wording 为 null，不能解释为无变化。formal_commitment 固定为 false。

## 20 · 按失单原因核算销售预测偏差

空间负责人发送 `{"action":"losses","additional_projects":["<同空间的商机 UUID>"]}`。当前路径中的项目自动计入，加上附加项目最多 50 项，不允许重复。每项都需当前可见、可读结项证据和同一空间的所有者权限。

核对预测冻结修订、失单阶段事件、零实际收入与已登记结果。使用失单事件的原因，不用销售复盘备注覆盖原因。只合并大小写和连续空格归一后完全相同的原因，各币种独立累计。sources 保留商机、结项事件、预测时点及修订，金额以原币整数分表示。未失单或缺少锁定预测、结果的项目列入 uncounted。证据失效或用户失去权限时拒绝整批读取，避免把不完整部分合计当作整个选区的结果。

## 34 · 按原始条款核对正式答疑

提交 `{"action":"clarifications","lot":"A","bid_id":"<标包 UUID>"}`，可带 expected 指定响应书修订。沿用响应书中的原子条款、问题与正式答复绑定，检查当前可见标包和来源修订。返回条款、原行与问题 ID、变更前后引文和原文差异。没有有效答复、条款已退休或需重新定位时返回 needs_review，不推断技术要求已改变。

仅对每侧有一个明确、可识别且同币种的数值计算答复减原文。支持人民币元、万元及 CNY、USD、EUR、GBP 常见前缀。跨币种、多个数字、带符号调整或格式不明时不报差额。技术差异以文字增删改呈现，未作合同语义判定。未绑定到原生问题的编号共现仍由默认工作台供人工核对。

## 隔离复现

```sh
PYTHONPATH=backend:backend/tests:scripts/next_wave DATABASE_URL=sqlite:// \
  AF_TEST_CLONE_SCHEMA=1 WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
  LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false RESEARCH_JOB_WORKER_ENABLED=false \
  PENDING_ITEM_RECOVERY_ENABLED=false backend/.venv311/bin/python -B -m pytest -q \
  -p no:cacheprovider scripts/next_wave/review_delta_acceptance.py
```

[验收脚本](../../scripts/next_wave/review_delta_acceptance.py) 使用新建迁移后的 SQLite、应用真实登录和进程内 HTTP。示例数据均为合成记录。四笔失单中，两笔 EUR 预算取消合计偏差 −12,002 分，另两笔 CNY 因原因不同分开计入。采购限价从 12,000 元调整为 11,000.25 元，差额 −99,975 分。未测试生产库、真实客户及原生工作台页面操作。
