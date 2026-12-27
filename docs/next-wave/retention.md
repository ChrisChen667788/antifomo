# 证据保留与独立恢复演练

适用于 4.6.0 至 4.9.0 的离线开发预览。售前可在处理旧材料时追查签发、合同与知识库依赖。空间负责人可检查保留冲突，并核实备份是否能重建相同的证据。全程只读源文件，不向管理员发消息，不改动系统授权、缓存或原件。

## 先试一份冲突样本

在仓库根目录执行。示例使用新建的临时目录，防止写入现有输入。仅 `example` 生成虚构数据。

```sh
folder=$(mktemp -d)
backend/.venv311/bin/python scripts/next_wave/retention.py example > "$folder/review.json"
backend/.venv311/bin/python scripts/next_wave/retention.py review "$folder/review.json"
```

这份合同引用的投标材料要求至少保留到 1 月 5 日，但另一个规则要求不晚于 1 月 4 日销毁。结果包含 `dependent_records`、`minimum_retention`、`policy_conflict`。决策为 `freeze`，副本标记 `invalidate`。管理员队列标出审查岗位、空间、项目、证据修订、引用、规则编号与最早期限，`sent=false` 表示尚未投递。

## 以原件为范围进行复核

一次请求检查同一空间、项目、标包、修订下的一份文档，覆盖它在该标包内的全部摘录。使用获授权人员按同一时间点、同一身份导出的资料，依据 [旧引用转换](references.md) 获取 `af.ref.2` 完整地址。没有明确标包的旧材料应先解决归属，不可用空字符串代替标包。

| 输入 | 填写与校验 |
|---|---|
| `projects` | 一项 `space_id`、`project_id` 与原生 `reference-ledger` 响应组成的 `ledger`。索引须可核验，原文摘要与所有相关摘录匹配。权限收回导致无可用项目时填空数组。 |
| `subject`、`grant` | 当前操作者 UUID 和原件授权快照。授权需同人、同地址、明确 `scope=lot_document`，没有授权填 null。时间用带时区的 ISO 8601，生效时刻包含在内，到期时刻立即失效。 |
| `as_of`、`address` | 观察时点和目标地址。每项关联的 `address` 必须落在同一份文档和修订，允许其他已核对摘录的引用与正文摘要。 |
| `links`、`coverage` | 每个依赖提供 `kind`、`item_id` 和地址。签发、合同、知识条目分别用 `issue`、`contract`、`knowledge`。以上三类及 `retention` 和 `copies` 的盘点状态必须逐项填写，缺失或未盘完冻结销毁。若同文档涉及其他标包，先组织跨包复核。 |
| `rules` | 每项提供地址、`rule_id` 与 `kind`。最短保留期限取最晚的 `keep_until`，销毁上限取最早的 `erase_by`，两者使用 `at`。无限期冻结 `hold` 不给到期日。无规则、存在冲突或已到销毁上限均转人工处理。 |
| `copies` | 每项给出地址、`copy_id` 与 `expires_at`。副本不能晚于原件授权或销毁上限。到期、规则冲突或盘点不全均需作废，其余仍需调用原生服务重新鉴权。 |

无权、撤回、失效、错绑或源内容变化时统一返回 `unavailable` 与 `invalidate_all`，不提供标题、正文、依赖、人员、数量或差异。输入解析错误也须拒绝显示或复用缓存。任何输出均不会赋予删除权或访问权。离线数据的真实性和清单完整性由导出方负责，过期快照无法替代实时权限检查。

## 核对另一份备份

```sh
backend/.venv311/bin/python scripts/next_wave/retention.py restore reference.json backup.json
```

两个文件都仅含顶层 `projects` 数组，格式与前述一致。以相同授权身份和相同项目范围，分别从基线快照和独立恢复的库导出。拒绝自比、硬链接、符号链接、重复键和超过 12 MiB 的单文件。不同文件路径本身不能证明备份独立。

命令从备份在全新内存 SQLite 中重建项目元数据及证据行，提交后检查数据库完整性。按投标条目、正式条款、正式证明、公告正文和公告附件分别报告预期与恢复数量。再按空间、项目和引用检查缺失、多出及内容变化，包括定位、撤回事件与修订。比较仅输出汇总数据。退出码 0 表示恢复一致，1 表示存在差异，2 表示输入或范围无效。对 `review` 命令，退出码 0 表示完成计算，仍须检查决策字段。

## 验证与边界

```sh
PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave DATABASE_URL=sqlite:// WECHAT_AGENT_AUTO_START=false \
  AF_REFERENCE_EXPORT_TEST=1 backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_retention*.py
```

隔离集成用例通过团队 HTTP 接口登记模拟投标材料，调用 SQLite 的备份接口生成单独数据库，随后撤回原件，再用原生登记簿从只读备份提取快照。恢复结果必须匹配撤回前记录，与撤回后状态存在差异。测试使用临时合成数据，尚未覆盖生产灾备、跨数据库引擎迁移、原始附件文件恢复、在线依赖自动发现、管理员实际通知及服务端缓存撤销。
