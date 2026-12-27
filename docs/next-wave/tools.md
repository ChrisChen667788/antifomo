# 按业务场景查找本地核对工具

销售先查客户是否已经被联系，售前先复核更正涉及的标包，交付先确认验收依据。可以从同一个命令入口找到对应工具，了解需要准备的材料，再决定是否执行。

## 从业务问题进入

| 团队 | 要回答的问题 | 入口 |
|---|---|---|
| 销售与伙伴 | 哪些客户已重复联系，哪些商机丢失了同步凭据 | [连接本机负责人视图](sales-bridge.md)、[联系人](handoff.md)、[CRM](crm.md)、[伙伴范围](partner.md) |
| 售前 | 哪个标包缺证，原文变动后还能复用哪些意见 | [标书分页](pagination.md)、[复核台试样](desk.md)、[扫描](scan.md)、[检索](find.md)、[影响追溯](retention.md) |
| 商务与交付 | 报价由谁会签，资源能否按时到位，到账后的差额还有多少 | [商务测算](commerce.md)、[资源与归因](capacity.md)、[三卷归档](archive.md) |
| 培训与服务 | 新人能否独立判断，停用记忆增强是否影响岗位分类 | [两轮对照](learning-session.md)、[首周练习](onboard.md)、[导师复核](mentor.md)、[跨班交接](service.md) |
| 运维与研发 | 工具拥有什么权限，升级失败时能否回退 | [连续升级预演](upgrade-chain.md)、[实机核对页](device-trial.md)、[迁移索引](ref-store.md)、[推理资源](inference.md)、[工具权限](guarded.md)、[运维演练](ops.md)、[验收](stability.md) |

## 首次使用

在仓库根目录执行。目录和帮助只依赖 Python 标准库，不导入业务模块、不连接数据库、不调用模型、不访问网络。运行具体工具时用已装好依赖的后端 Python 环境。下列前三组查询不会执行子程序，最后一条使用合成报价做本地核对。

```bash
PY=backend/.venv311/bin/python
TOOLS=scripts/next_wave/run.py
"$PY" -B "$TOOLS" list --offline --read-only
"$PY" -B "$TOOLS" search 售前 证明
"$PY" -B "$TOOLS" help amendment
"$PY" -B "$TOOLS" quotes demo matched
```

- `list` 列出全部 41 个入口，`search` 按业务场景、说明、关键词和工具名检索。多个词需要同时匹配。支持全角字符和英文大小写归一。附加 `--json` 可读取结构化目录。
- `--offline` 筛除有联网模式的工具。另加 `--read-only` 筛除有写文件模式的工具。两者合用得到 24 项。过滤只作用于目录，执行时请仍核对具体动作。
- `help 命令`、`命令 --help`、`命令 子命令 --help` 都展示本地参数表。单独输入工具名只显示说明。帮助不会打开文件、自动下载或进入执行模式。
- 例如 `"$PY" -B "$TOOLS" forecast-review` 可查参数。工具名也接受原脚本名去掉扩展名后的 `forecast_review`。传入的原生参数、相对路径和终端输出规则保持不变。现有脚本仍可直接运行。

## 从问题选择入口

| 工作场景 | 命令与说明 |
| --- | --- |
| 销售想知道谁接手、近期谁联系过同一客户 | [handoff](handoff.md) 代岗交接、归还与对客接触核对 |
| 本机负责人读取两期快照和台账 | [sales-bridge](sales-bridge.md) |
| 对比多份 PDF 和同一 DOCX 原件的页码与目录 | [pagination](pagination.md) |
| 两轮岗位试用和匿名计时 | [learning-session](learning-session.md) |
| 连续核查引用、企业和工具的迁移边界 | [upgrade-chain](upgrade-chain.md) |
| 主管查长期未跟进的商机，复盘预测偏差 | [forecast-silence 和 forecast-review](forecast.md) |
| 筛选海外标讯，查看遗漏日期与混合分类 | [regions](regions.md) 欧盟 TED 分地区队列 |
| 政采公告迁移，线索盲评和筛选成本 | [radar-recheck 和 radar-quality](radar.md) |
| 译本与原文有出入，截止延期影响证书 | [notices](notices.md) 采购更正、标包和资格复核 |
| 追溯跨页条款，核对跨包证明授权 | [clauses 和 clauses-lots](clauses.md) |
| 答疑后重查报价行、技术条款与证明有效期 | [amendment](amendment.md) 按责任岗位列待办 |
| 核对税基、金额及舍入 | [quotes](quotes.md) |
| 对照合作方回传表、PDF 页码与签章位置 | [office-review](office.md) |
| 归档签发包、复核验收承诺、恢复七份文件 | [release-archive](archive.md) |
| 核对开工条件、交付排期及复验材料 | [kickoff](kickoff.md) |
| 服务跨班、投诉升级、续约与客户回顾 | [service-review](service.md) |
| 财务核对到账、冲正、汇率和费用 | [v5-settlement](settlement.md) |
| 主管核算时间价值、比对 CRM 离线快照 | [v5-audit](roi.md) 和 [CRM 说明](../next/v5-assurance.md) |
| 旧文档标识迁移前先排除歧义 | [references](references.md) |
| 核对开源站点上的版本和分支 | [verify-distribution](mirrors.md) |

## 数据与操作边界

目录提示每件工具可能产生的最大影响，执行前标准错误流还会提示本次模式。业务结果留在标准输出。终端重定向可能自行生成文件。退出码按原工具解释，例如提示待复核、发现差异和输入不合法各有区别。请同时阅读报告字段，不能根据退出码 0 推定已获业务批准。

| 涉及联网或写文件的工具 | 实际动作 |
| --- | --- |
| sales-bridge | 仅访问指定的本机回环端口，复用隐藏输入的已有会话，仅 GET |
| learning-session | play 向私有目录写匿名作答记录，train 与 report 不写入 |
| upgrade-chain | 建立临时索引，验证后清除 |
| regions | plan 创建检查点，pause 更新检查点。run、resume、retry 访问 TED 并更新进度，沿用逐次确认和请求上限。status、review 只读本地检查点 |
| radar-recheck | 仅联网复查受限的政府采购网公告 |
| radar-quality | 只有 --blind 新建盲评文件 |
| release-archive | 仅 --restore-to 在已有快照摘要核对后创建恢复文件 |
| service-review | 只有 export 在确认后写客户回顾文件，不发送给客户 |
| verify-distribution | 联网读取三个代码托管站，只有 --output 新建本地报告，不推送 |

ref-store 使用独立演练库。scan 生成合成图或复核页，lingua 仅在指定 --out 时写样张。ops、replica 使用临时库。inference 的 probe、compare、batch 及 soak 和 microbatch 只访问本机模型服务，任务池会写专用本地数据库。先看 help，再选择需要的子命令。

入口仅转交固定名单中的脚本，不解释任意路径、Shell 命令或用户插件。子进程使用当前解释器与内存数据库配置，并关闭后台工作器和跟踪。它仍能读取显式输入，涉及联网的命令会实际访问所列站点。请用获授权的独立导出，妥善保存派生材料。`clauses --include-text` 会将原文写到标准输出，`release-archive` 含范围和验收条件。不要将业务文件、凭据和完整终端日志提交到代码库。

## 维护与验证

新增工具要显式登记入口、分组、参数、作用范围和说明文档。目录不会根据文件名自动开放脚本。运行以下命令可复查静态帮助、原生参数、路径安全和合成报价结果。目录测试本身不访问政府或代码托管站点。

```bash
backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider scripts/next_wave/test_run.py
```
