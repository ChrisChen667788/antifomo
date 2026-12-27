# 6.40–6.49 稳定性与验收边界

以下均为开发环境的演练。设备记录、真实文档与真实组织试点要求独立提供，运行检查器不会将缺失项标记为通过。

| 版本 | 已执行 | 仍缺 |
|---|---|---|
| 6.40 | macOS 禁止出站连接，应用的预测、证据、条款、更正、归档与交接 7 项通过 | 断网新装后完整岗位流程及真实模型退出 |
| 6.41 | 合成长文档经 LibreOfficeDev 渲染，三卷 2/2/1 页，七文件还原，超页数拒绝 | 同一份真实长标书在 Word、WPS 与正式 LibreOffice 对照目录与页码 |
| 6.42 | 320、390、844、1440 CSS 像素的 Chromium / WebKit 检查及[新复核台](desk.md) | 当前构建的实体手机、系统输入法、系统字号、Safari 和读屏 |
| 6.43 | [并发演练](replica.md)在 4 进程 8 连接下拦截 256 次跨租户读及 256 次写 | 生产库真实全表压力、连接池及多企业数据 |
| 6.44 | 600 页合成标书、两名认证用户、启用标包限制，1200 笔串行 SQLite 写入逐笔独立核对，重放不增版 | 本项隔离标准达到，不能等同于数据库集群容量 |
| 6.45 | [掉线与重入](replica.md)在专用进程提交前后分别中断，再按租约接管 | 多主机分区、外部写入结果核验 |
| 6.46 | 本机模型 4 次长短请求切换及 4 种批大小对照 | 长时间稳定运行、资源释放、不同模型、真实排队时间 |
| 6.47 | [四岗试题](onboard.md)的 384 组答案组合和分组隐私门槛 | 有授权的现场计时、学习成本和独立完成率 |
| 6.48 | 351 条历史公告，复算选中、误报、漏报、未定及假设成本 | 组织实际成本、归因窗口、实际回款及对照组 |
| 6.49 | 0048 和 0052 两个旧库各在 SQLite、PostgreSQL 迁移到 0055 后还原，合计四条路径 | 4.0、5.0、6.0 正式协议和逐站生产迁移 |

## 复现

从仓库根目录使用后端 Python 执行 `scripts/next_wave/run.py` 加下列命令。回执需由对应工具在同一版本重新取得。结果仅供复核。

- `soak 4` 实际连接本机 Ollama，交替发送内置 1 行和 24 行合成材料。超过内存预算、服务繁忙、超时或模型变化即停止。未改变应用运行模式。四次结构均无效，均走本地规则回退。输入上限 100 次，无定时任务。
- `microbatch trial` 也只访问本机。八题一次请求无合规结果。每批四题有 8 行可解析，精确匹配 3 行。每批两题有 4 行回退，合计命中 4 行。单题请求全部回退。整批和单题回退的 7/8 命中来自原生规则。试验不触发自动审批。
- `readiness volume FILE` 检查 `scripts/acceptance/volume_transactions.py --restrict-lots` 的 SQLite 回执。检查总写入、明细数量、耗时分位数、重放、完整性和三项冲突。
- `readiness upgrade FILE` 检查 `scripts/acceptance/upgrade_trial.py --pg-bin DIR` 的四路历史回执，对比前后数据、无权账户、队列索引和还原结果。
- `readiness value FILE` 使用 [radar-quality](radar.md) 的整体回执复算有效数与额外筛选工时。仅计算假设，不推断组织收益。
- `readiness matrix FILE` 汇集待验收清单。最小输入为 candidate 字段，值为待评估提交完整 40 位标识。可选 pilot 接收 onboard export 的匿名结果，simulated 不计入现场人数。devices 每条包含 device（ios、android、mac）、system_version、action（touch、ime、large_text、safari、voiceover）、physical、passed、proof。documents 每条包含 engine（Microsoft Word、WPS、LibreOffice）、version、source、pages、toc（标题映射到页号）、proof。proof 和 source 采用 64 位小写十六进制摘要。证据不得重复，同一文档必须使用同一来源。检查器只比对字段、分页与分组门槛，不能鉴定凭据真伪。

激活原生集成用例前请阅读[验收说明](verification.md)。勿拿生产库执行合成试验。

### 6.44 的独立复查

保留原来的串行写入回执。[增加独立只读重连后的回执](../acceptance/evidence/volume-reopened.json)可用以下命令严格检查。只有 1200 笔写入、重连后版本 1212 与 600 条签核结果相符才接受本次样本。旧命令 `volume` 用于兼容性摘要，不能替代严格检查。此次在隔离 SQLite 执行，单写入者，无法外推多节点吞吐量。

```sh
backend/.venv311/bin/python scripts/next_wave/readiness.py reopened-volume docs/acceptance/evidence/volume-reopened.json
```

### 旧应用冷备恢复

[四条实测路径](../acceptance/evidence/upgrade-rollback.json)均从旧程序建库，先取冷备，再升级 0055 并检查升级后副本。另写一条仅升级后才存在的探针，然后将升级前的备份恢复到新位置，以归档旧程序重读两份来源、复测无权身份，再升一次 0055。四次均保留 13 条合成业务记录及内容摘要，未授权账号均返回 403，探针不在恢复后的数据中。切换时仍须停写或另行对账，冷备无法恢复备份后的写入。

```sh
backend/.venv311/bin/python scripts/next_wave/readiness.py rollback docs/acceptance/evidence/upgrade-rollback.json
```

旧版的 `upgrade` 仅核查升级与升级后副本。以上回执仅证明两代 2.x 基线至统一候选库的本地恢复，未覆盖生产数据和未来大版本。
