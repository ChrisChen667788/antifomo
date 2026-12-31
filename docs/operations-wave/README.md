# 从订阅公告到客户续约 · 第 301–400 项

> [3.0.0-rc.12 复测说明](../releases/3.0.0-rc.12.md)　本页保留当时的试验数据。本地规则复测已修正两道售前题和一道服务题。历史模型结果仍以原始样本为准。

[逐项验收](matrix.md) · [开发目标](plan.md) · [设计依据](research.md) · [验证数据](checks.json) · [上一批](../field-wave/README.md)

本批从第 300 项之后开始，交付两套可运行的本地候选工作台。V9 增加公告订阅与竞标策略，V10 继承 V9 并扩展履约后的客户成功和多项目协作。表内版本号对应可以单独验证的功能目标。代码按依赖分批提交，未制作 100 个独立发行包或标签。默认主程序仍为 3.0.0-rc.11。LangGraph、原生业务服务、本地经验库与 MemOS 可选策略保持原样。本批未继续开发 PPT。

## 用同一个项目试四次交接

|岗位|进工作台先做什么|能带走什么|
|---|---|---|
|[销售与商机运营 · 9.0–9.24](sourcing.md)|按行业代码、地区、主题与排除词缩小候选，核对更正、截止日期和原句。编辑标注后交另一人核准|可回查公告、采购方及标包的商机。撤销后会阻断旧依据|
|[售前与项目负责人 · 9.25–9.49](strategy.md)|将我方方案与维持现状、其他供应商对照，找出影响结论最大的未证假设。演练异议，交同事挑战|内审简报、禁止承诺事项、带责任人的补证任务及赢输复盘|
|[交付与服务 · 10.0–10.24](success.md)|接收有效履约结论，核实使用、客户目标、服务故障和通知期限，再比较续约方案|有证据的业务回顾、整改复验与续约倒排。可先消化闲置席位|
|[团队协作与运行 · 10.25–10.49](actions.md)|选择「轮到我」，切换项目认领，遇阻退回或申请延期，交同事凭独立依据验收|个人交班清单、项目责任分布、已核原文、可回退的分区恢复演练|

若没有可供演练的客户资料，使用空白合成项目与两个隔离账号。销售标注、管理员核准来源，转入「商机资格」。完成指派与资格复核后，在「应标签收」核对承诺，售前再关联同一商机的签收记录。交付复验后由客户成功人员接续，并将核实过的经验另交同事发布。上游撤回后重新打开各环节核对失效状态。代码中的 [双账号联测](../../scripts/next_wave/test_enterprise_operations_team.py) 和 [浏览器操作](../../scripts/next_wave/enterprise_operations_browser.mjs) 可复现这条路径。

## 试出来的价值和限制

- 公开数据来自英国 Find a Tender 和欧盟 TED。2026 年 12 月 21–29 日窗口各采两页，原始公告 14 与 24 份。拆分标包、合并更正后共 39 条。15 条还要回查原公告，1 条已截止。其余条目中有 12 条同时满足本次演示过滤条件，英国 1 条、欧盟 11 条。仅做了采集和回放，没有核准或对外跟进真实商机。TED 仍有后续页，不能据此推断召回率。
- 模拟客户现有 100 席，仅登录没有使用核心功能的有 16 人，另有 8 席闲置。客户新增 25 人时先消化闲置，净增 17 席，得到 117 席的试算方案。此算例验证核算与复核路径，不代表真实合同或营收。
- [本机模型实验](actions.md)中，延长等待时间能纠正两道售前排序题。工作台限时下均未观察到净增益。本地规则保持默认，不给模型签发或审批权限。原生检索仍有一道服务题混淆复验与关单。
- 覆盖 111 个专项用例、6 个团队接口用例和 849 个历史用例，按测试套件及参数化用例名去重。另有 48 个可视化检查点，覆盖 Chromium 1360 浅色与 WebKit 320 深色触控模拟。所有记录点的页面横向溢出均为 0。独立恢复使用两个合成项目与 27 个附件，从 V8 到 V10 再逐代回退，五站对象数 24、28、32、28、24。没有激活生产数据。
- 主程序回归修正了表单出错时焦点回到正文的偶发现象，以及移动盘同时间戳写入导致已提交评审未被读取的问题。后者增加相同时间戳和更早评审两种回归断言。完整商业回归结果单列在[验证数据](checks.json)的 `main_application` 下，按原设置排除微信和公众号。
- 真实生产环境、企业销售及续约成效、实体终端、系统读屏、跨地区法规和高并发压力仍需独立验收。没有对外推送、批量联系客户、自动改写 CRM、实际扣款或上线操作。

### 主程序复测

前端 207 个文件共 1,173 项通过。后端选中 347 个文件，2,774 项通过，4 项默认跳过。根据用例全名逐项补跑，两个临时 PostgreSQL 16.15 实例覆盖空库迁移和冻结字段约束，另用本机 PDFKit、Vision 处理合成文件，覆盖旋转、页眉、OCR 和独立复核。4 项均通过。主程序与独立候选的用例不合计。

首次在带有空格和特殊字符的卷上运行，V4 模型验证的 4 项测试无法接受该路径。其运行时只允许受限格式的绝对路径。改在独享的 ASCII 临时目录复测后，整个比较文件 6 项通过。没有放宽生产端的路径检查。另有 2 项因移动盘上评审文件与结果同秒写入而失败，已修复并在同一卷验证全部 10 项基准测试。最终完整回归使用新的临时测试库，按进程克隆空结构。测试结束后不保留任何本机数据库服务。

## 在隔离环境启动

使用 Python 3.11、Node 22 与本项目的已安装依赖。先按[团队配置](../native-wave/profiles.md)建立独立数据库、合成商机及内部测试账号。仅在受信本机运行，控制台使用短期会话。非 LOCAL 区域需额外设置明确的 `AF_ENTERPRISE_SPACES` 白名单。不要将凭据写入脚本、截图或 URL。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export COMMERCIAL_TEAM_MODE=true AF_ENTERPRISE_REGION=LOCAL
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
backend/.venv311/bin/python -m uvicorn enterprise_app:operations_app --factory --host 127.0.0.1 --port 8180 --workers 1
```

打开 http://127.0.0.1:8180/console 。V10 的工厂为 `operations_app`，版本为 `10.49.0-alpha.1`。如需对照 V9，改用 `enterprise_app:growth_app`，版本为 `9.49.0-alpha.1`。原有 V8 工厂 `field_app` 保留。分区格式新增 `af.partition.5`、`af.partition.6`，老客户端遇到新模块有数据时会拒绝不完整的备份。

## 复测本批目标

以下命令使用 Bash 或 Zsh，要求已安装 Playwright、Chromium 和 WebKit。浏览器只访问测试进程的回环服务。可通过 `R26_PLAYWRIGHT` 指定已安装的 Playwright 包路径。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export DATABASE_URL=sqlite:// AF_ENTERPRISE_TEST=1 AF_TEST_CLONE_SCHEMA=1
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
P=backend/.venv311/bin/python
N=scripts/next_wave
OUT="$(mktemp -d)"
"$P" -m pytest -q "$N"/test_enterprise_{sourcing,intake,strategy,success,actions,operations_upgrade,operations_check}.py --junitxml="$OUT/spec.xml"
"$P" -m pytest -q "$N"/test_enterprise_{team,field_team,operations_team}.py --junitxml="$OUT/team.xml"
"$P" - <<'PY' > "$OUT/recovery.json"
import json, enterprise_upgrade
from test_enterprise_operations_upgrade import _field, _opts
sample = _field()
print(json.dumps(enterprise_upgrade.rehearse(sample, target_generation=10, **_opts(sample))[1]))
PY
"$P" "$N/enterprise_operations_check.py" --restoration "$OUT/recovery.json" "$OUT/spec.xml" "$OUT/team.xml" > "$OUT/targets.json"
AF_BROWSER_GENERATION=9 node "$N/enterprise_operations_browser.mjs" "$OUT/growth"
AF_BROWSER_GENERATION=10 node "$N/enterprise_operations_browser.mjs" "$OUT/operations"
AF_BROWSER_GENERATION=10 AF_BROWSER_LINKED=1 node "$N/enterprise_operations_browser.mjs" "$OUT/chain"
AF_BROWSER_GENERATION=8 AF_BROWSER_LINKED=1 node "$N/enterprise_field_browser.mjs" "$OUT/former"
```

校验器读取受信任的本地测试报告，核对版本顺序、测试身份、漏测和重复记录、恢复站点和对象数。输出仅用于工程验收。主程序另行运行 `npm run check:commercial`。合成数据不得导入生产库。
