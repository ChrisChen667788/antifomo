# Anti-FOMO 2.126 实测溯源

[![公开商机采集与工程回归的测试回执摘录](evidence.png)](evidence.png)

截图取自[可离线打开的测试报告](evidence.html)。报告从 2026 年 12 月 2 日保存的回执提取数据。[下载完整回执合集（JSON）](evidence.json) 后可直接阅读每一项输入及其 SHA-256。原始工程快照为 `371b12ce7cd5d662861f9191be1bb7f3cabf9b52`，显示时间均为北京时间。

## 公开网站两轮续扫

销售运营在隔离团队空间订阅深圳市医疗保障局的政府采购栏目。工作台发起第一轮，五分钟后一次性启动的独立 worker 读取同一数据库中保存的游标，完成第二轮。主题词为“数字化、知识库”，同义词为“数智化”；标题含“监理”的公告按规则排除。[采购栏目](https://hsa.sz.gov.cn/xwzx/zfcg/)

| 轮次 | 触发来源 | 开始时间 | 新入库原文 | 新增待评估线索 | 待扫详情 |
|---|---|---|---:|---:|---:|
| 1 | 工作台 | 23:31:50 | 2 | 1 | 13 |
| 2 | 独立 worker | 23:36:55 | 2 | 0 | 11 |

实际读到 4 份不同公告。有一份数智化平台设计咨询服务询价进入人工评估，回执登记的报价截止时间为 2026-12-09 23:59。同批监理服务询价按标题排除，另外两份分别为医保历史缴费年限核查及医保政策宣传印刷品询价。到达计划轮数上限时还有 11 条详情待扫。[设计咨询询价公告](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html)

此轮验证的是带主题词和排除条件的采集、入库与进程续接。尚无销售双人独立标注、整站覆盖率或成交结果。响应率、赢单率与新人独立打单时间均待真实团队试点。一次性 worker 复验覆盖两轮，连续 24 小时运行仍延期。

## 隔离工程回归

| 验收项目 | 原始记录 | 可解释的结果 |
|---|---|---|
| 后端 | commercial-regression.json · backend | 1,094 个 pytest 用例，0 失败、0 错误、0 跳过。 |
| 前端 | frontend.json · frontend、files | 236 项最终复验通过，共 71 个测试文件。统一回归运行时通过了 234 项，后加两项撤证恢复用例后复验。 |
| 静态检查与构建 | commercial-regression.json · steps，frontend.json · typescript | ESLint、生产构建、TypeScript 验证均通过。 |
| 数据库与身份 | postgres.json · passed、signed_in_roles | PostgreSQL 16.15 上 6 组工作流通过，涵盖标题排除、采集与抽样、任务租约恢复、响应稿签发、撤证后重建、续约交接。 |
| 登录后浏览器操作 | stable/browser.json、candidate/browser.json · r12 | 默认和候选布局分别办理 4 项相同场景，各记录 0 个页面错误。回执来自生产构建和合成项目，使用隔离账号。 |
| 标包响应稿签发 | response-example.json · read_back，response-example.md | 合成标包的下载文件 SHA-256 与签发回执一致，签发稿的引文包含原文段落和修订。 |

四项浏览器场景分别覆盖销售运营暂停和恢复采集、售前登记子要求并重新登录读回、证明撤回后封存旧稿并重建、服务从工单建立客户成功计划并在新会话读回。合成项目中的角色由自动化脚本办理。微信公众号、桌面鼠标操作及真人岗位试点均不在这批记录内。

## 回查方法

[回执合集](evidence.json) 保留原始文件的完整内容、工程相对路径和 SHA-256。各 JSON 文件的解析值保存在 `inputs[文件名].receipt`，响应稿原件以 UTF-8 文本保存。校验原始文件应对工程中的文件字节计算摘要；JSON 重新排版会改变文件摘要。

```sh
# 在对应工程快照的根目录运行
shasum -a 256 docs/r12/acceptance/worker-live.json
shasum -a 256 docs/r12/acceptance/response-example.md
```

| 源文件（docs/r12/acceptance 下） | 原件 SHA-256 |
|---|---|
| `commercial-regression.json` | `2d0c5345d7b2f37c21bf4281f1e90dddf490c13869e82774d2cece0d87a31e4e` |
| `frontend.json` | `2af536318f286c15f4bf34431c3c7c56138f194880b1b579cba0d93b4dabd5d7` |
| `postgres.json` | `9a2e7dd3254438b6883b87a88ddf316c5966fe2b9d06a246fbe87e364c44af91` |
| `stable/browser.json` | `6beb7813346de38c557e625b843686b38a78b61d211b7e69080ffc0b0338d386` |
| `candidate/browser.json` | `ddfa07296277523f8b88f96521910fa1d13cb0e198f739f1b239e913f73ed70c` |
| `worker-live.json` | `9727cfb757ca17f25e8668ab1786f470fc6d22c21d54ec2aa2f32c6375a68aaa` |
| `response-example.json` | `32230e716958c950f57f9d5fb58d15e9d42ac05cdd148ef2cbdea7f2f40589aa` |
| `response-example.md` | `30117f19bc411ae5f3e8e50a1c2c8fa936fb0092e3dd7ad950ea5ffe1381861c` |
