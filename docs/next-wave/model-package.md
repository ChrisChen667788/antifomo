# 4.39 · 隔离词向量包安装与恢复

[独立工具](../../scripts/next_wave/model_package.py) 可以把原生检索支持的静态词向量表安装到调用者指定的私有目录，验证后升级和回退。适用于 macOS 或 Linux 的本地 POSIX 文件系统。工具不访问模型服务，不下载文件，不改变运行中应用或系统配置，不解压归档，也不执行包内代码。

**只在独立、停用的目录中操作。** 先看到 `status` 为 `ready`，再把 `active.json` 用于隔离检索验证。切换期间文件会被替换，未经协调的读取方可能看到未完成的候选文件。生产在线热切换、GGUF、BGE 权重和模型服务升级不在本工具的验证范围内。

## 小包演练

在仓库根目录使用后端 Python。以下样例只含 6 个合成词，便于逐项复核。真实包需从可信独立来源取得文件摘要。示例自己计算摘要仅能验证交接中未变化。

```bash
P=backend/.venv311/bin/python
T=scripts/next_wave/model_package.py
D=$(mktemp -d)
D=$(cd "$D" && pwd -P)
"$P" -B "$T" init "$D"
cat > "$D/input-v1.json" <<'V1'
{"dimension":3,"vectors":{"invoice":[1,0,0],"发票":[1,0,0],"acceptance":[0,1,0],"验收":[0,1,0],"renewal":[0,0,1],"续约":[0,0,1]}}
V1
cat > "$D/input-v2.json" <<'V2'
{"dimension":3,"vectors":{"invoice":[1,0,0],"发票":[1,0,0],"acceptance":[0,1,0],"验收":[0,1,0],"renewal":[0,0,1],"续约":[0,0,1],"billing":[1,0,0]}}
V2
A=$(shasum -a 256 "$D/input-v1.json" | cut -d' ' -f1)
B=$(shasum -a 256 "$D/input-v2.json" | cut -d' ' -f1)
"$P" -B "$T" preview "$D" --source input-v1.json --expected empty --target "$A"
```

每次 `preview` 都会核对现有版本和目标文件。查看返回值中的 `mode`、`current`、`target`、`generation` 和查询数。核对无误后，将当次返回的 `confirmation` 填入对应命令。不要将上一次预览凭据带入下一次。

**首次安装**

```bash
"$P" -B "$T" apply "$D" --source input-v1.json --expected empty --target "$A" --confirm FIRST_CONFIRMATION
"$P" -B "$T" status "$D"
```

**升级并验证**

```bash
"$P" -B "$T" preview "$D" --source input-v2.json --expected "$A" --target "$B"
"$P" -B "$T" apply "$D" --source input-v2.json --expected "$A" --target "$B" --confirm UPGRADE_CONFIRMATION
"$P" -B "$T" status "$D"
```

**回退至前一个已验证包**

回退命令省略 `--source`，按前一包摘要取回目录内的归档。最终文件须与首次安装的文件逐字节相同。

```bash
"$P" -B "$T" preview "$D" --expected "$B" --target "$A"
"$P" -B "$T" apply "$D" --expected "$B" --target "$A" --confirm ROLLBACK_CONFIRMATION
"$P" -B "$T" status "$D"
cmp "$D/active.json" "$D/input-v1.json"
```

## 确认、拒绝和恢复

- 目录须使用物理绝对路径，由当前用户拥有，权限为 0700。初始化只接受空目录。输入文件放在此目录内，名称取 `input-名称.json`，名称只允许 1–48 个英文字母、数字、连字符或下划线。只读入本用户拥有、无其他写权限、无硬链接的普通文件。逐级拒绝符号链接和路径穿越。
- 输入须为 UTF-8 JSON，最多 8,000,000 字节。只含 `dimension`、`vectors`，维度为 2–256 之间的整数，原地升级须同维度。拒绝重复键、无效词元、非有限数、布尔数值、过大数值、零向量及长度不符。模型身份按文件原始字节的 SHA-256 确定，重新序列化也会改变身份。
- 三项语义查询分别用英文 invoice、acceptance、renewal 检索中文发票、验收、续约。采用原生分词、向量、索引兼容性与融合排序，要求无字面命中且仅返回预期中文项。因此普通通用词表如缺少这些词或存在相似干扰项，会被此演练策略拒绝。通过三题不代表业务语义质量。替换包后已有项目索引仍须按原工作台流程重建。
- 确认摘要绑定工作区随机标识、目录身份、版本代数、当前与前一摘要、目标、文件名、操作和健康题。其用途是防止误用预览结果。它不认证操作人，也不能证明供应商签名。目录校验和不能防范同一用户主动篡改整个目录。
- 进程持有目录排他锁，冲突时返回 `store_busy`。新包摘要、归档、代数或来源变化后须重新预览。工具保留按内容摘要命名的包，回退只允许前一个已验证版本。没有自动清理归档。
- 激活前先写归档和待验状态，再原子替换活动文件，重读并重新执行三项检索，最后提交状态。正常回读异常会尝试恢复先前内容。若写入失败或进程被终止，先查 `status`。仅在返回 `recovery_required` 时按原样提供其中的 `expected` 和 `pending`。若活动文件出现未知内容、归档损坏或元数据校验失败，停止操作，保留现场并从可信备份恢复。

```bash
"$P" -B "$T" recover "$D" --expected EXPECTED_FROM_STATUS --target PENDING_FROM_STATUS
"$P" -B "$T" status "$D"
```

恢复会回到最后一次已提交的状态。若首次安装被中断，恢复后状态为空。恢复也会推进代数，旧确认凭据失效。拒绝时 CLI 退出码为 2。

## 验收

```bash
"$P" -B -m pytest -q scripts/next_wave/test_model_package.py -p no:cacheprovider
```

[测试](../../scripts/next_wave/test_model_package.py) 使用真实临时小文件、原生 `AF_DOCUMENT_EMBEDDINGS` 加载器及本地检索。覆盖新旧摘要与维度错配、语义错配、复核凭据跨目录误用、锁冲突、普通失败回退、子进程在切换后直接退出及重新打开恢复。未向生产目录安装文件，未启动模型服务。
