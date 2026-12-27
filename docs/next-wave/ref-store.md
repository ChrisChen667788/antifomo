# 修订范围与影子索引演练

适用 4.0 至 4.5 的本机预演。按[旧引用清单](references.md)准备一次获准的导出 `input.json`。先通过 `references plan` 检查多义、撤回、跨空间重名和缺项。为待查地址准备 `request.json`，只保留 address、start、end。项目或岗位发生变化时须重新导出。

```bash
PY=backend/.venv311/bin/python
TOOLS=scripts/next_wave/run.py
"$PY" "$TOOLS" ref-store init new.sqlite input.json
"$PY" "$TOOLS" ref-store step new.sqlite input.json --size 25
"$PY" "$TOOLS" ref-store compare new.sqlite input.json
"$PY" "$TOOLS" ref-store audit originals input.json --size 50
"$PY" "$TOOLS" ref-store switch new.sqlite input.json
"$PY" "$TOOLS" ref-store read new.sqlite input.json --request request.json
"$PY" "$TOOLS" ref-store rollback new.sqlite
```

- 每次 step 在单个 SQLite 事务内追加最多指定条数，同时更新游标。重复执行直到 cursor 等于 total。两个进程可以交替接管同一个本机数据库。中断时未提交的记录不可见。文件仅存定位地址及摘要，仍含空间和项目标识，请限制本地目录权限。禁止指向应用数据库或共享网盘。
- 抽样按清单行不放回，最多 500 条。目录内以正文摘要加 .txt、附件摘要加 .bin 命名。正文对应登记时的 UTF-8 片段，附件必须是与 document 摘要对应的确切字节。缺失、字节变化、文件不适合读取分开记录。登记的摘要若对应其他载体，需提供该载体，不能拿另一附件代替。抽样是人工核对步骤，切换不会自动检查目录。
- 切换前逐行核对已写入的定位、范围、原始摘要和修订。导出在读写期间变化时退出码为 3，列出当前范围内变化的项目及旧请求行，已移出范围的项目只显示数量。遇到未完成、歧义或已撤回地址时禁止切换。修复后使用新文件重建。
- 切换后 read 只接受 af.ref.2 且必须在该批索引内。旧格式返回退出码 2 及请求样例。成功结果只是待提交给原服务鉴权的定位请求。rollback 一次性停用该索引，即使导出已损坏也可以执行。
- 演练完成后原生服务仍使用现有索引。尚未替换在线协议，未验证跨主机数据库故障转移。预演通过同一个转换器重算导出并比对落盘内容，无法发现两次计算共有的转换错误。
