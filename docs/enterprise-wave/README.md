# 经营协同工作台 · 5.9.0 到 6.8.0

> [3.0.0-rc.12 复测说明](../releases/3.0.0-rc.12.md)　本页保留当时的试验数据。

[第 201–300 项 · 商机、应标、履约与经验库候选](../field-wave/README.md)

从[统一规划](../next-wave/README.md)的第 110 项接续到第 159 项。交付范围为 41 个 V5 目标和 9 个 V6 目标。主应用沿用 3.0.0-rc.11，本轮新增两个隔离的团队候选入口，并扩展原有伙伴服务。编号对应研发目标，正式发布和生产验收分开管理。

[50 项逐版对照](matrix.md) · [隔离测试摘要](checks.json) · [上一批工作台](../native-wave/README.md)

> 第 160–200 项请读[工程与验证说明](final.md)和[逐项核对](final-matrix.md)。下方保留早期批次和入口用法。

## 选一个场景试用

| 想解决的问题 | 在哪里操作 | 到哪一步为止 |
|---|---|---|
| 伙伴收到的附件和约定不一致 | 下文的主办方与伙伴双端 | 冻结该版，双方独立确认保留或换版，撤回仍可用 |
| CRM 和项目上的客户、金额或联系人对不上 | [客户与管道](crm.md) | 核对主档、缺失行、字段差异与双边责任。仅读取脱敏材料或本地回执镜像 |
| 折扣超标、交付条件变化、收款和冲正混在一起 | [商务与到账](commerce.md) | 指定复核人，按已验收比例试算开票限额，按原币追溯。无银行连接和自动过账 |
| 售前排不开、项目毛利和续费风险缺依据 | [资源与收益](capacity.md) | 匹配和接单、对照交付日期及成本，列出待核依据。收益采用可比项目试算 |
| 任务失联或维护期间需要核对原件 | [运行与恢复](ops.md) | 重新领取、撤权阻断、项目分区只读、按授权导出与异库恢复演练 |
| 在断网机器验证原生流程 | [安装与首访](offline.md) | 从本地介质安装精确依赖，演练销售首访、售前核验、签发、交付及服务 |
| 避免工具误发、错算和引用过期内容 | [工具复核](tools.md) | 先预览必要字段，再生成可追溯草稿，由其他管理员复核。无自动签发 |

## 先在隔离环境运行

使用单独的开发副本、已有测试依赖、Python 3.11 及 Node 22。先按[团队候选说明](../native-wave/profiles.md)准备已迁移的合成商机、项目编辑账号和短期会话。仅用本机回环地址，不对外发布。候选端不负责登录。请勿填入真实凭据、原始客户资料或银行数据。

在仓库根目录运行。AF_LAB_DATABASE_URL 需要显式指定隔离团队库。当前 V6 增加项目审阅、地区交接和岗位练习，共八个页面。仅需要 V5 时，把工厂换为 enterprise_app:commercial_app 并另选端口，工具页只允许旧清单盘点。

```sh
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated team database}"
export COMMERCIAL_TEAM_MODE=true WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export AF_ENTERPRISE_REGION=LOCAL
backend/.venv311/bin/python -m uvicorn enterprise_app:create_app --factory --host 127.0.0.1 --port 8176 --workers 1
```

打开 http://127.0.0.1:8176/console ，填写当前合成商机的 UUID 和短期会话。会话保留于页面内存。建议用两个独立浏览器上下文分别扮演项目管理员和编辑，完成一次提交与另一人复核。演练示例会写入隔离库。部分高级操作保留可修改的结构化参数，需要参考各页字段说明。

- 5.49.0-alpha.1 和 6.49.0-alpha.1 均通过响应头 X-AF-Contract 标识。默认未挂载到主服务。区域由服务端指定。非 LOCAL 区域必须配置 AF_ENTERPRISE_SPACES 为半角逗号分隔的空间 UUID。实际跨地区部署还需隔离主库、登录、CRM 源和设施日志。
- 内部端点为 `/api/commercial/opportunities/{oid}/enterprise/{module}`。模块可选 crm、commerce、capacity、ops、tools。先 GET 取得当前权限范围和可用示例，再 POST 提交 revision、basis、idempotency_key 和 cmd。请求键为 12 至 64 位字母数字、连字符或下划线。记录变化后遇到 409 要重新读取、比较再提交。遇到 423 要等分区恢复写入。
- 服务基于空间与项目编辑权限、有效岗位和当前组织关系过滤同事。伙伴身份不进入内部端。候选中的费用、联系人及业务数据仍面向有项目编辑权限的成员，未完成真实岗位间字段级隔离。

### 5.9.0 伙伴附件争议

沿用 [5.8.0-alpha.1 主办与伙伴双端](../next-wave/partner-files.md)，分别运行 team_candidate:host_app 与 team_candidate:partner_app。管理员须按说明在两端预先绑定相同的项目、邀请、标包和已审核 PDF 摘要。默认清单为空。争议仅适用于该通道的附件。

1. 受邀伙伴读取当前版本后提出争议。争议期间可下载核对，暂停换版与签收。
2. 原主办人选择保留或替换，提交复核依据摘要。伙伴核对同一版本、结论和依据，再独立确认。版本或结论不一致会中止。
3. 确认保留后仍需伙伴明确签收。确认替换后原件不能签收，新版重新核对。主办人可随时撤件。旧版摘要、时间与处理过程随记录保留。

## 复测与读数

以下命令面向已安装依赖的测试副本。浏览器需要可用的 Playwright、Chromium、WebKit。可用 R26_PLAYWRIGHT 指向已安装的 Playwright 模块。WORK 必须指向获准使用的独立输出目录，首次截图请使用不存在的子目录。

```bash
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PYTHONPATH="$PWD/backend:$PWD/backend/tests:$PWD/scripts:$PWD/scripts/next_wave"
export AF_CRM_EXPORT_TEST=1 AF_TEST_CLONE_SCHEMA=1 DATABASE_URL=sqlite://
export AF_PARTNER_FILES_TEST=1 AF_ENTERPRISE_TEST=1
py=backend/.venv311/bin/python
"$py" -m pytest -q scripts/next_wave/test_enterprise_{crm,commerce,capacity,tools,ops,offline}.py \
  scripts/next_wave/test_{partner,commerce,capacity,crm,crm_export,ops,guarded,check_offline}.py
"$py" -m pytest -q scripts/next_wave/test_{enterprise_team,partner_files}.py
node scripts/next_wave/enterprise_browser.mjs "${WORK:?set output directory}/screens"
AF_PARTNER_CHECKS="$WORK/partner" node scripts/next_wave/enterprise_partner.mjs
node scripts/next_wave/candidate_console_test.mjs
```

- 回归包括新旧领域用例 371 项，全部通过。另测伙伴附件 10 项及团队集成和 CRM 导出 2 项，后者含一个与 371 项重复的用例。团队演练使用从空库迁移的 SQLite 模板，两个账号并发领取同一任务仅一人成功，另一人收到 409。
- 企业端由浏览器连接临时回环服务，Chromium 1360 像素亮色和 WebKit 390 像素暗色各验五页，均无整页横向溢出。伙伴恢复和争议另用拦截式合成响应验证 15 个界面状态，后端权限另由团队库测试验证。原有候选操作台另通过两个内核共 20 个检查点，覆盖证明提醒、保留要求、服务接续与交付签收。未做实体手机或原生辅助功能测试。
- 两轮恢复测试每轮准备 1、100、300 个附件，均找回刻意植入的一项差异。300 个附件分属 12 个项目，恢复回读分别为 7.232 秒和 3.209 秒。样本小且主机负载变化，不能推算生产恢复时间。
- [离线验证](offline.md)采用预装的解释器、办公软件、字体、Poppler 和本地介质。禁网安装 79 项依赖用时 33.366 秒。首访及七步流程用时 139.822 秒。外层先创建 Python 环境再启动业务检查，因此回执中业务子进程的 fresh_dependency_install 为 false，外层 fresh_python_install 为 true。
- 未进行真实 CRM 或银行联调、组织 ROI 归因、异地机房灾备或主应用全量回归。未启用微信采集。测试和打包均不包含业务数据库、离线依赖介质或用户凭据。

第 160 项的[退役与人工接管流程](tools.md)已在隔离团队版接入。
