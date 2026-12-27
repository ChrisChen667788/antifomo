# 4.8 与 4.27 · 受控预览副本回收

在 POSIX 本机为一个人、一个空间、一个项目、一个标包和一份原件单独建立预览目录。工具用 [retention.review](retention.md) 复核原件授权、有效期、摘录、当前项目快照和副本清单。只有工具自己根据已核对原文生成的短文本预览进入回收队列。原件、备份、既有用户目录和其他文件保持不动。

## 先运行合成演练

在仓库根目录执行以下命令，会创建独立临时目录。演练生成的所有数据均为虚构内容。程序不启动定时任务、守护进程或网络连接。

```sh
P=backend/.venv311/bin/python
T=scripts/next_wave/derived_store.py
D=$(mktemp -d)
PYTHONPATH=scripts/next_wave "$P" -B - "$D" <<'PY'
from datetime import timedelta
import json
from pathlib import Path
import sys
import derived_store as store
import retention

d = Path(sys.argv[1])
r = retention.example()
now = store.now()
r["as_of"] = store.stamp(now)
r["grant"].update(valid_from=store.stamp(now - timedelta(minutes=1)),
                  expires_at=store.stamp(now + timedelta(hours=1)))
r["copies"][0]["expires_at"] = store.stamp(now + timedelta(minutes=10))
r["rules"] = [r["rules"][1]]
r["rules"][0]["at"] = store.stamp(now + timedelta(minutes=30))
(d / "current.json").write_text(json.dumps(r))
(d / "revoked.json").write_text(json.dumps({**r, "grant": None, "projects": []}))
PY
"$P" -B "$T" init "$D/store" "$D/current.json"
"$P" -B "$T" sync "$D/store" "$D/current.json"
"$P" -B "$T" find "$D/store" "$D/current.json" test
```

运行下面的命令模拟撤权。先读取清单，观察检索已关但文件仍在。稍后单独执行一次 sweep，再复查物理文件状态。

```sh
"$P" -B "$T" sync "$D/store" "$D/revoked.json"
"$P" -B "$T" find "$D/store" "$D/current.json" test
"$P" -B "$T" manifest "$D/store"
"$P" -B "$T" sweep "$D/store" --limit 10
"$P" -B "$T" verify "$D/store"
```

首轮搜索应返回合成内容。撤权以后，用旧快照再次搜索也应得到 unavailable。清单显示 pending 与 matched，inactive_index_entries 为 0。最后一次核验应显示 removed 为 1、purged 为 true。重复清理 processed 应为 0。

## 业务接入顺序

| 操作 | 输入与结果 |
| --- | --- |
| init | 传全新目录和获授权的 review JSON。拒绝已有目录。建立 0700 目录和 0600 清单库。 |
| sync | 提交完整的当前授权与副本集合。按同一目录中的上次观察时间拒绝更早的快照。新增合法副本，过期、移出清单或地址修订变化的旧副本同步停止读取与检索。 |
| read、find | 每次都必须携带当前 review。参数顺序为目录、review 文件、copy_id 或关键词。检索使用本地双字符候选索引，再核对完整短语。允许 2 至 256 个字符。 |
| manifest | 返回副本代号摘要、截止时间、处理状态和物理核对结果。不含文件标题、原文、用户标识或原始文件路径。 |
| sweep | 由操作人员或独立执行器一次执行一批，每批 1 至 500 项。不得对多个节点共享同一目录。 |
| verify | 重新核对文件身份、内容摘要、未管理文件数和无效索引数。仅所有已登记文件都已移除，且无未管理项与失效索引时才报告 purged。 |

接入方须提供可信的[原件保留复核记录](retention.md)，包含授权主体、完整地址、原文台账、依赖覆盖范围、规则和副本清单。正向快照最多使用五分钟，实际读取截止取原件授权、副本期限与适用销毁上限中的最早者。旧快照不能推迟已登记期限。一个预览最多 65,536 字节，一次提交的可读副本原文总计最多 1 MiB。

撤回整份原件授权时，在相同范围送入更新快照，grant 设为 null，可将 projects 置为空数组。持久化关闭同一目录的读取、移除本工具检索项，提交完成后才能进入清理阶段。被关闭的目录不能恢复为可读。恢复业务时应重新核验并创建新目录。撤回单份副本时仅从授权集合移除它，其他副本仍可使用。已失效的 copy_id 不再复用。

## 异常与验收边界

- 遇到明确保留、最低保留期未到、策略冲突、已核验的规则缺失或盘点不完整，暂停物理清理。解除后需由获授权经办人提交时间更晚且已核对的完整策略。解除清理暂停不会解封已撤权的预览。
- 清理只认同目录清单登记的、由工具随机命名的普通文件。逐一核对文件所有者、权限、设备与文件身份、变更时间、硬链接数及 SHA-256。拒绝符号链接、替换件、摘要不符项与无关文件。blocked 或 unmanaged 非零时由经办人另行查明原因，工具不会扩大清理范围。
- 清理和复核共用本地目录锁。重启后可以继续处理队列。存在异常 SQLite 旁文件或接收到无效输入时先停止，不能把输入错误视为回收成功。
- 当前快照由可信调用方交付。工具没有直接订阅生产撤权事件，也不处理其他应用里已经打开的页面、远端对象存储或其他索引。只有送达撤回指令或在操作时检测到期后，工具才会关闭对应读取。
- 预览为操作系统私有目录中的明文文件。工具层撤权不阻止本机文件属主直接读取尚未清理的文件。物理核验检查登记路径已不存在，无法证明磁盘扇区、备份或其他导出已不可恢复。仅在独占的受控目录使用，不允许其他进程直接修改文件和清单。
- read 和 find 会向标准输出返回获授权正文。真实使用时请保护终端、日志和 review 文件，不要在共享终端操作。

```sh
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_derived_store.py
```

隔离用例覆盖到期、撤权后重新读取、跨范围拒绝、摘要和文件身份漂移、保留暂停、批次重启与五个执行器并发回收 25 份合成副本。
