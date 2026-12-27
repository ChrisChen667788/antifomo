# 标包原件抽检、保留冲突与备份恢复

适用于 4.2.0、4.6.0 至 4.9.0。把项目工作台导出的 `af.ref.2` 清单、已授权原文、逐份原件的保留与授权记录、独立备份放在本地受控目录，一次核对同一空间、项目和标包。工具不连接应用，不执行删除、通知、写入生产数据库或修改授权。报告仅输出序号、类型、期限与统计量。

## 新建一份可重复的文件样本

在仓库根目录用安装了后端依赖的 Python 3.11 执行。示例目录必须尚不存在。

```sh
P=backend/.venv311/bin/python
D=$(mktemp -d)
"$P" scripts/next_wave/lot_audit.py example "$D/lot"
"$P" scripts/next_wave/lot_audit.py inspect "$D/lot" --sample 100
```

示例在磁盘中创建可用 PDF 阅读器打开的文件、两份逐行 UTF-8 原文、模拟的保留规则、投标引用和备份副本。两行都应通过文件核验，内存 SQLite 恢复结果一致。合成合同引用及保留到期冲突仍会产生冻结提示。样本副本来自同一次生成，不代表独立备份基础设施已有恢复能力。

## 如何准备真实获权的输入

所有材料涉及项目保密信息。仅在获准的隔离目录内处理。每个 JSON 文件上限 12 MiB，不使用符号链接或硬链接。复核前重新获取同一账户、同一时点、同一标包的材料。本地工具无法判断授权快照导出后发生的变动。

| 路径 | 内容 |
| --- | --- |
| manifest.json | 由项目的 `POST /api/commercial/opportunities/{oid}/review-lab/evidence` 以 `action=manifest`、lot 和当前 revision 导出的对象。可放完整响应或仅 manifest。 |
| reference.json | 包含 scope 和 board。scope 只填 space_id、project_id、lot。board 填当前账户的 `GET /api/commercial/opportunities/{oid}/bidroom/volumes` 返回值。也接受示例中投影后的 scope、basis、rows。 |
| policy.json | 按[保留规则](retention.md)准备 reviews 数组。每一份物理文档有一项，不填写 projects，由核对后的原文生成。用同一 subject 与 as_of，分别提供明确的 grant、address、coverage、links、rules、copies。不可沿用样例授权。 |
| originals/ | 每份原始 PDF 按 `<document>.bin` 存放，每行对应的 UTF-8 文本按 `<expected_text>.txt` 存放。文件名中的摘要取自完整地址。保留确切原文，不额外加换行。 |
| backup.json | 从独立备份导出的同一标包数据，结构与 reference.json 相同。只有备份会装入隔离的 SQLite 数据库。 |
| replica/ | 独立备份中同样命名的 PDF 和正文。两份文件树不能共用目录。工具可检测硬链接与相同文件，不能证明物理存储域不同。 |

被授权的操作者可根据示例目录了解字段结构。工具以 server 的同一摘要算法重算有序行快照、每个地址摘要、原文摘要、标包范围、冻结标记和证明引用数。核验任一步失败请重新导出同一时点的整批资料，不要手工补齐摘要或授权。

## 解读结果

| 版本 | 核验与动作 |
| --- | --- |
| 4.2.0 | 每次随机抽取 1 至 500 行，样本不足时取全部。按同一组行号重读原件和备份中的文件。单文件不超过 128 MiB。sample.lines 对应原清单中从 1 开始的序号，failures 区分缺失、内容变化及不可用。 |
| 4.6.0 | 按物理原件覆盖其全部摘录，汇总签发、合同与知识库的依赖记录。缺少可信来源或权限时只返回 unavailable，并要求作废整组派生预览。 |
| 4.7.0 | 冲突、冻结、证明引用、材料缺失等按文档序号给空间负责人生成 admin_queue，附可用的最早处理期限。sent 固定为 false。 |
| 4.8.0 | copies 汇总应作废或重新授权的副本数。原件或恢复异常时输出 invalidate_all 建议。副本处置由已获授权的管理员在原系统执行，工具无权驱逐缓存。 |
| 4.9.0 | 备份行装入独立内存 SQLite，核对完整性、范围、修订、元数据、逐项内容以及每类条数。本入口仅覆盖标书摘录，其他类别见[完整账本恢复](retention.md)。 |

原生清单的外部依赖标记为未核实。即使全部文件匹配，仍保留 `external_dependencies_unverified` 与冻结提示。发现 `invalid_or_out_of_scope` 代表输入或范围未通过检查，不能把它解释为没有依赖。没有授权时不打开备份。对自动化调用，除了进程返回码还须检查 decision、sample.verified、restore.matches 和 admin_queue。

## 测试命令

```sh
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_lot_audit.py
```

可选的原生集成测试会在隔离 SQLite 项目中导入两页合成 PDF，通过实际 HTTP 路径读取原卷及清单，核实两次文件重读和备份重建。默认运行离线测试时不会加载应用。

```sh
AF_RUN_LOT_AUDIT_HTTP=1 PYTHONPATH=backend:backend/tests:scripts/next_wave \
 DATABASE_URL=sqlite:// LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false \
 RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false \
 WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
 backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_lot_audit.py
```
