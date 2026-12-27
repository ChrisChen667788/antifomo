# 6.40–6.49 稳定性与验收边界

以下均为开发环境的演练。设备记录、真实文档与真实组织试点要求独立提供，运行检查器不会将缺失项标记为通过。

| 版本 | 已执行 | 仍缺 |
|---|---|---|
| 6.40 | [断网四岗七步](offline.md)在新库中通过。另用从本机缓存离线安装的后端依赖复跑通过 | 空缓存设备所需的离线分发及真实模型运行中退出 |
| 6.41 | 合成长文档经 LibreOfficeDev 渲染，三卷 2/2/1 页，七文件还原，超页数拒绝。另用[124 页样本](pagination.md)核对 120 节目录、书签与正文 | 同一份真实长标书在 Word、WPS 与正式 LibreOffice 对照目录与页码 |
| 6.42 | 320、390、844、1440 CSS 像素的 Chromium / WebKit 检查及[新复核台](desk.md)，[离线设备核对页](device-trial.md)另有 8 组模拟 | 当前构建的实体手机、系统输入法、系统字号、Safari 和读屏 |
| 6.43 | [并发演练](replica.md)包括 SQLite 4 进程和 PostgreSQL 8 空间 24 并发，后者拒绝全部 400 次跨空间读写 | 生产库真实全表压力、连接池及多企业数据 |
| 6.44 | 600 页合成标书、两名认证用户、启用标包限制，1200 笔串行 SQLite 写入逐笔独立核对，重放不增版 | 本项隔离标准达到，不能等同于数据库集群容量 |
| 6.45 | [掉线与重入](replica.md)分别验证提交前后中断与 PostgreSQL 双实例断开复制、追平、切换和重建 | 多主机分区、外部写入结果核验 |
| 6.46 | 本机模型 100 次混合长短请求全部回退，另测 4 种批大小。简化协议后 8 题可解析、仅 1 题完全正确 | 长时间稳定运行、资源释放、不同模型、真实排队时间 |
| 6.47 | [四岗试题](onboard.md)的 384 组答案组合与[两轮交叉练习](learning-session.md)模拟 | 有授权的现场计时、学习成本和独立完成率 |
| 6.48 | 351 条历史公告，复算选中、误报、漏报、未定及假设成本 | 组织实际成本、归因窗口、实际回款及对照组 |
| 6.49 | 0048 和 0052 两个旧库各在 SQLite、PostgreSQL 迁移到 0055 后还原，合计四条路径。另对[三个新协议](upgrade-chain.md)逐站预演 | 4.0、5.0、6.0 正式协议和逐站生产迁移 |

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

## 6.46 的两次本机试验

两次均使用本地 Ollama 上固定的 qwen3.5:0.8b，只送内置合成合同语句。未下载模型、未调用云端，未改应用默认配置。机器同时在做回归，耗时不能代替独占部署指标。

- [原有行号协议的 100 次混合请求](../acceptance/evidence/mixed-100.json)交替输入 1 行和 24 行，每组 50 轮。严格输出校验通过 0 次，100 次均进入原生规则回退。首请求至末请求结束约 137 秒，短组 P95 为 7601 毫秒，长组 P95 为 2868 毫秒。计时包含模型身份和资源检查。回退表示规则可运行，不能推断业务内容正确。分组只有 50 个观测，拒绝的响应也在分位数内，不能推出长输入更快。
- [同一题库的逐条六字段试验](../acceptance/evidence/boolean-shape.json)将每句分别送入模型，以六个布尔值标记付款、验收、工期、范围、违约及服务。方案参照 [Ollama 结构化输出说明](https://docs.ollama.com/capabilities/structured-outputs)。八条均可解析，完整匹配仅 1 条，多标 19 个主题。交付题 D01 漏掉一个不可漏的条件。本地规则完整匹配 7 条。此次同时改变了提示、批量和结构，不足以定位唯一根因。
- 只读检查拒绝缺失轮次、混用模型、缺失回退与计数矛盾的资料。即使没有这些问题，仍需独立样本和人工复核。未观察到足够收益，业务仍走本地规则，不把结构化成功视作上线条件已满足。

使用下面的命令复核已有回执，不会调用模型。自行重跑真实试验可分别执行 `soak.py 100` 与 `shape_trial.py`，需要已配置对应本机模型。仍缺多模型对照、长时间资源释放和生产排队证据。

```sh
backend/.venv311/bin/python -B scripts/next_wave/admission.py docs/acceptance/evidence/mixed-100.json docs/acceptance/evidence/boolean-shape.json
```
