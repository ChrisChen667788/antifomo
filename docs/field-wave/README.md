# 从采购公告到服务复验 · 第 201–300 项

> [3.0.0-rc.12 复测说明](../releases/3.0.0-rc.12.md)　本页保留当时的试验数据。

[逐版核对](matrix.md) · [原定目标](plan.md) · [设计依据](research.md) · [验证数据](checks.json) · [上一批交付](../enterprise-wave/final.md)

第 200 项在 6.49.0 结束。本批增加两代工作区协议和 100 个可独立核对的研发目标。两个本地候选入口为 **7.49.0-alpha.1** 与 **8.49.0-alpha.1**。V7 面向售前及销售，V8 继承 V7 并接入履约和组织经验。公开主程序继续使用 3.0.0-rc.11。原有启动命令、LangGraph 主流程及本地经验库默认行为不变。没有发布标签、远端推送、生产迁移或新的后台任务。

## 一笔项目，四次交接

|岗位与范围|在控制台完成的工作|交给下一岗的产物|
|---|---|---|
|[销售 · 7.0–7.24](pursuit.md)|导入获准公告，核对来源、更正和重复标包。按条件筛选并标记误报漏报。领取或退回线索，逐项记录客户需求、决策人和首访缺口|有负责人、依据、期限及独立评审结果的候选项目|
|[售前与标务 · 7.25–7.49](response.md)|核实资格，逐包定位原句，关联证明，撰写答复。变更范围后复核报价，双人放行并由指定人员签收|按标包和条款定位的承诺、证明和内部签收清单|
|[交付与服务 · 8.0–8.24](fulfil.md)|验收承诺，缺项退回，按班次记录工单、整改、独立复验和客户确认。完成复盘并提交经验|可检查结果、有效期和复核责任的项目复盘|
|[知识管理员与一线岗位 · 8.25–8.49](library.md)|核实经验，选择是否共享摘录，按岗位检索并回查原文。记录采纳及不适用原因，验证模型回执、备份和恢复|可复核、可到期、可停止引用的行动依据，及离线恢复回执|

打开「商机资格」运行合成演练，再按页面上方四个阶段切换。工作区中可以单独建立应标、交付或手工摘录，便于从现有阶段接入。若要验证完整链路，应从已评审的项目转入应标，接管指定的已签收承诺，最终从履约复盘提取经验。独立摘录不能证明本轮复盘已经发布。

### 这次专门检查的业务错误

- 双人组中逾期事项交给管理员改派，唯一复核人不能成为申请人。首访可先保存已得到的一个回答，其余仍为待确认。
- 只浏览另一条线索不会切断已签收项目。投标截止后仍能履行已签收的承诺。单包延期和退出要提供依据、留下历史并重新会审。
- 撤回放行会使相关履约移交及派生经验停止使用。其他独立摘录继续可用。账户重授不自动恢复旧复核。
- 新增相反依据会阻断既有行动和新反馈。即使排除词或结果上限将相反条目移出命中列表，仍可核对冲突依据。
- 旧端发现新模块数据时拒绝不完整的导出。恢复演练按代往返并在隔离库中核对，不覆盖在线项目。

## 隔离验证

工程基线 `6760599`，集成提交 `c649d8b`。各测试批次在开发和修复过程中分别执行。统计取相应套件最后一次成功记录，不累计重试。Python 用测试文件和完整用例名核对重复，浏览器按画面检查点单列。

|检查|结果|证据范围|
|---|---:|---|
|商机、应标、履约、经验与恢复|116 通过|分别为 31、28、25、32。覆盖 100 个目标和附加边界|
|真实 HTTP 协议的本地 TestClient 联测|3 通过|合成团队及授权、两账户全流程、不同项目间的摘录与撤回、旧版团队回归|
|经营协同及相邻模块回归|733 通过|逐文件范围见 [checks.json](checks.json)，包括恢复、调度、容量、CRM、分页和检索等|
|Chromium 与 WebKit 无头浏览器|42 个画面检查点通过|V7 新建 4，V8 独立流程 11、关联项目 8，原 V6 回归 19。V7/V8 使用 1360px 浅色与 320px 深色。页面级横向溢出均为 0，局部滚动区保留|
|格式与版本|通过|改动 Python 文件 Ruff 检查与格式，经营台 JS 的 ESLint、改动页面 Prettier 和 npm 版本一致性|
|分区往返|通过|两个合成项目、27 个附件，依次从 .1 升至 .4 再退至 .1，每次落到独立 SQLite 数据库|

[固定检索对照](checks.json)包含 12 道命中题和 4 道应拒答题。字面匹配命中 4 道，组合检索命中 12 道，两个方法均无错用。题库和领域词表在同一轮开发，不能外推到真实团队。两份历史 CPU 实验的原始回执与[上批独立保存的摘要](../enterprise-wave/final-checks.json)一致，两份都因超时提前结束。其中一次短输入耗时 39.258 秒且漏判关键项，长输入 90.006 秒后超时。本轮只核对回执，未新跑模型。可选排序失败时返回本地顺序，模型没有签发权。

## 复现

使用独立开发副本、Python 3.11、Node 22 和已有团队测试依赖。按[团队部署说明](../native-wave/profiles.md)准备合成团队、商机和两个具有项目编辑权限的短期会话。只向隔离库写入样本。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export COMMERCIAL_TEAM_MODE=true WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export AF_ENTERPRISE_REGION=LOCAL
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
backend/.venv311/bin/python -m uvicorn enterprise_app:field_app --factory --host 127.0.0.1 --port 8178 --workers 1
```

打开 http://127.0.0.1:8178/console 。仅核对 V7 时改用 `enterprise_app:bid_app`，保留原 V6 时用 `enterprise_app:create_app`。需验证跨区域运行时还要设置显式空间白名单 `AF_ENTERPRISE_SPACES`。不能将不同分区的演练结论当作跨企业授权。

独立测试使用全新空库，禁用后台采集。以下浏览器命令要求 Playwright、Chromium、WebKit 已安装，非默认的 Playwright 包路径由 `R26_PLAYWRIGHT` 指定。每次使用尚不存在的输出目录。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export DATABASE_URL=sqlite:// AF_ENTERPRISE_TEST=1 WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
OUT="$(mktemp -d)"
P=backend/.venv311/bin/python
N=scripts/next_wave
"$P" -m pytest -q "$N"/test_enterprise_{pursuit,response,fulfil,library}.py
"$P" -m pytest -q "$N"/test_enterprise_{field_team,team}.py
AF_BROWSER_GENERATION=7 node "$N"/enterprise_field_browser.mjs "$OUT/v7"
node "$N"/enterprise_field_browser.mjs "$OUT/v8"
AF_BROWSER_LINKED=1 node "$N"/enterprise_field_browser.mjs "$OUT/v8-linked"
node "$N"/enterprise_browser.mjs "$OUT/v6"
```

本轮联测从独立的已迁移空库模板克隆，不验证生产数据迁移。关联场景通过 [双人序列](../../scripts/next_wave/test_enterprise_field_team.py) 准备项目，再以浏览器切换并检查四个阶段。独立场景由浏览器直接创建合成记录、换账号复审、检索与回查。浏览器检查点数不代表独立用户数或业务任务数。

### 验收边界

未运行主程序全套 `npm run check:commercial`，未触及微信公众号或桌面采集器。PPT 专项暂停。没有实际外部投标、电子签名、客户验收、跨企业生产授权、财务过账或真人效率测量。设备验证限无头浏览器，未进行实体手机或本轮原生 Safari、VoiceOver 实测。真实公告持续接入、CRM 与财务联调、生产压力和恢复、长时间稳定性以及可选模型与 MemOS 的增益仍需各自独立验收。
