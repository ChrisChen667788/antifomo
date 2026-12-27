# Anti-FOMO 研发与验收说明

本地开发包 **3.0.0-rc.10**。公开同步基线为 3.0.0-rc.1。本记录覆盖统一主线后续开发及独立试验，不构成 200 个正式发行版或生产验收。参见[逐项进度](README.md)、[复核台试样](desk.md)、[工具与参数](tools.md)和[稳定性验证](stability.md)。

## 先核对分发

GitHub 基线是 [03a1962](https://github.com/ChrisChen667788/antifomo/commit/03a1962a342290c5462299029e018ac50e54dadc)，其 [check、smoke 和 focus-e2e](https://github.com/ChrisChen667788/antifomo/actions/runs/52139114115) 已通过。ModelScope 的 master、main 使用 158536a，保留平台文件与视频分发差异。两平台源码核对结果一致。拉取镜像仍需独立读回，不能用 GitHub 的结果代替。之后的候选和预览保存在本地。未创建新版本标签。

## 可直接验证的产品变化

- 在商机队列翻页返回，试用保存筛选、切换前预览差异、按截止时间和本人工作量安排任务。切换范围会丢弃旧预览。原有暂缓到期、被挤出前十二名的项目风险改变或同事改派都会触发刷新。测试覆盖 767 个已读项目和重复成员目录。
- 打开商机的会前简报，历史回执若未能同时匹配人员与事项，会回到待核。浏览器返回时恢复搜索内容与所选行焦点，等待过的旧节点被替换后重新定位，用户主动操作可中断恢复。
- 海外公告支持分页、限定本地查询与跨次差异复核。参见[海外渠道试验](regions.md)。受上限截断的查询不推断下架或完整召回。中国公告以 351 条已有历史记录复算，另对三条原始页面做过定向重读。未将历史回执称为新抓取项目。
- 商业承诺的金额与日期、迁移记录、扫描输出、银行流水和组织工时均新增人工核对路径。引用迁移拒绝额外物理修订、错误项目绑定及超过持久化容量的历史页。旧版 80 条页可在缩小工作批次后恢复。工具不会代替商务授权、审批或付款。
- [独立复核台](../../scripts/next_wave/review_desk.html)支持中英、暗色、可调分栏、固定列、关系图的列表读法和逐字段合并。仅合成演练。独立文件与应用内已集成页面分开验收。

## 分层实测

下面各组有覆盖重叠，不相加。主应用保持 LangGraph 及本地经验库默认路径，未启用微信相关测试、桌面鼠标接管、定时任务或线上写入。

| 范围 | 结果 | 解释 |
|---|---|---|
| 商业后端 | 2240 项，2236 通过、4 跳过、无失败或错误 | 4 个分组。运行前后 app、alembic、tests 的 Python 文件摘要一致，版本声明另验 |
| 可选 4 项 | 单独开启后 4/4 | 两项 PostgreSQL 16.15 迁移和两项原生文档识别，隔离环境 |
| 商业前端 | 192 文件、1040 项通过 | 最终 src 对象 687893edc6dda97e8c52bea604fe1da1009abe86 |
| 构建与操作 | Next.js 生产构建、TypeScript、ESLint、版本一致性通过，Chromium 与 WebKit 合计 20 组通过 | 320、390、844、1440 像素。早先 Chromium 桌面回到检索行曾失焦，修复后重跑通过 |
| 新增本地工具 | 1017 项通过，Ruff 通过 | 开启本文列出的隔离导出夹具。部分场景用替身，不含商业生产接入 |
| 禁止出站实验 | 7 项通过 | macOS sandbox-exec 限制出站连接，使用内存库及合成材料。场景间有重合 |
| 数据升级与还原 | 4/4 | 经典版 0048、工作台 0052 分别在 SQLite 和 PostgreSQL 迁到 0055，重放后校验权限、数据摘要、索引和备份恢复 |
| 三卷归档 | 7 文件顺序与字节完全一致 | 合成标书经 LibreOfficeDev 26.8.0.0.alpha0 分页 2、2、1，限制四页能拒绝。尚缺正式 Word、WPS |
| 复核台 | 4/4 | 两浏览器、1440 与 320 像素。英文 320 下主操作底边约 690 CSS 像素，按 568 高的视口约 1.22 屏。两倍 CSS 字号无整页横溢。仅这一项主操作 |
| 语言包 | 简中、英文各 517 键 | 补英文及繁中返回入口。繁中 256 键，日语与韩语各 61 键。键存在不代表翻译质量达标 |

## 600 页受限标包的连续事务

两轮分别从新数据库开始。合成 PDF，两名认证用户，单写入端，独立只读连接。600 次应答、600 次审核。一次重放不会额外升版，重复键改内容、伪造校验值和过期校验值均返回 409。改派第 301 页后只有该页待复核。两轮外键及完整性检查通过，写入失败均为 0。

| 轮次 | 核对提交 | 写入阶段 | P95 | 额外验证 |
|---|---:|---:|---:|---|
| 第一次 | 1200/1200 | 96.541 s | 147.142 ms | 逐笔读回 |
| 第二次 | 1200/1200 | 85.322 s | 145.554 ms | 关闭只读连接后重新打开，读回 1200 个唯一请求、600 页审批与最终修订 1212 |

应用测试还包括初始化和冻结后调整，不计入 1200 个请求。两次主机负载不同，不归因为性能改进。数据库集群、多主机失联及生产负载需另测。另见[单机多进程专表实验](replica.md)。

## 对销售和新人赋能的判断

历史公告里有 293 条可判定，58 条单列。初筛命中 23、误报 2、漏报 2。增加补查后命中 25、误报 3、漏报 0。按每条选中公告 90 秒、人工 120 元/小时、采集 0.20 元/条估算，多筛 3 条，多用 4.5 分钟，成本由 163.20 元增至 172.20 元。此小样不能证明线上零漏报或真实收益为正。

本地岗位经验在合成的 52 题中，40 道有目标的题首位命中 36，12 道无目标的题未返回卡片。关闭演练组件后排序保持一致。原生分类规则在 8 条固定材料中精确匹配 7 条。qwen3.5:0.8b 一次整批返回不完整。分成两批、每批 4 条时输出均可解码，仅精确匹配 3 条。另跑四次长短请求均回退到本地规则。详见[试验方式](stability.md)。保持本地默认、MemOS 可选，尚未证明增益。拟用四岗位[独立练习](onboard.md)做真人试点，暂不发布独立完成率、学习时间节省或回款提升承诺。

## 复验入口

在安装了项目依赖的仓库根目录执行。完整商业检查按仓库规则排除微信。只在可销毁的数据库中演练，真实业务库需独立维护方案。

```bash
npm run version:check
PY=backend/.venv311/bin/python
"$PY" -B scripts/next_wave/run.py list --offline --read-only
"$PY" -B scripts/next_wave/run.py commerce demo quote
"$PY" -B scripts/next_wave/run.py inference baseline
"$PY" -B scripts/acceptance/volume_transactions.py --restrict-lots
"$PY" -B scripts/next_wave/run.py readiness volume output/acceptance/volume-restricted.json
"$PY" -B scripts/r48/optional_backend.py --pg-bin "$PG_BIN"
"$PY" -B scripts/acceptance/upgrade_trial.py --pg-bin "$PG_BIN"
"$PY" -B scripts/r26/run.py --r40-only
node scripts/next_wave/verify_desk.mjs
```

本机 PG_BIN 指向包含 postgres、pg_ctl 与 initdb 的 PostgreSQL 16.15 目录。浏览器脚本需要预装 Chrome、Playwright 和 WebKit。工具联测可在子 Shell 中运行。

```bash
(
export PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false DATABASE_URL=sqlite://
export RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false COMMERCIAL_TEAM_MODE=false
export LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
export AF_PARTNER_EXPORT_TEST=1 AF_CRM_EXPORT_TEST=1 AF_CLAUSES_EXPORT_TEST=1 AF_FORECAST_EXPORT_TEST=1
export AF_AMENDMENT_EXPORT_TEST=1 AF_ARCHIVE_EXPORT_TEST=1 AF_KICKOFF_EXPORT_TEST=1 AF_REFERENCE_EXPORT_TEST=1
unset AF_R15_REAL_PDF AF_LIVE_TED AF_OFFICE_REPORT
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave -p no:cacheprovider
)
```

本轮分阶段验证。前后端代码对象与各自回归对应，工具单独回归。正式 3.0.0 尚需冻结发行提交并在同一提交重新执行完整检查和回退验证。后续三个主版本的协议目前只在局部实现中预演。预览未完成接入、部署、迁移和生产验收，不能按正式版本分发。
