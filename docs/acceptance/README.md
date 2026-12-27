# Anti-FOMO · V3–V5 候选版验收

**结论**　适合使用隔离数据进行团队试用。默认使用原生工作流、本地经验库和规则检查。模型、向量检索与 MemOS 可以独立关闭。所有者切换引用、签发、商业承诺和实际收款仍需授权人员决定。本页保留合并前 `bebf603` 的隔离验证数据。[统一版本回归](../releases/3.0.0-rc.1.md)单独记录。

[产品首页](../../README.md) · [20 张浏览器原图](../media/field-notes/README.md) · [法国采购实查](ted.md) · [迭代清单](../next/README.md) · [首页取舍依据](github-study.md)

## 一次交接如何验收

| 阶段 | 已验证 | 仍需业务确认 |
|---|---|---|
| 销售找到线索 | TED 公开实搜 47 条，读前 3 条。另按编号查证采购方、估值、投标截止字段 | 当前更正、可投资格和客户实际需求 |
| 售前与经理分工 | 两标包共 9 页，销售只可看一卷，售前可看两卷。只读摘录还需对应成员关系和有效来源权限 | 真实客户材料和伙伴授权清单 |
| 标务提交 | 600 页两人逐条作答复核。Word 转 PDF 后核对三卷总页数，错误摘要、未审核及撤回后下载均被拒 | 客户模板、签章与目标 Office 版本 |
| 交付接手 | [条款检查](../next/v4-local.md)的真实小模型遗漏关键标签，仍由人核对验收标准和工期 | 合同最终版本、现场验收和客户签收 |
| 财务收款与复盘 | 独立 CRM 的四笔合成交易和两笔合成回款经过只读比对、双人核查及重复拒绝 | 获授权的 CRM 在线实例、银行流水与真实组织 ROI |

数据来源分开标记。2026-12-27 在本机 macOS 27.2.1、Apple M1 Max 运行，期间存在其他高负载任务。TED 公告来自外部公开接口。数据库、办公引擎、浏览器、向量模型和 CRM 软件均实际运行，团队账号与业务数据是隔离合成样本。没有发送投标文件、通知客户、接入真实账务或创建日常任务。

## V3　1,200 笔连续数据库事务

一份合成 600 页 PDF，实际调用认证后的应用路由，两个账号分别完成 600 次答复、600 次复核。用独立只读连接逐笔回读提交。建卷、改派和收尾验证另外计数。四组是同一任务在不同配置下重复，不合并成一次长压测。

| 独立运行与回执 | 成功 / 提交 | 耗时 | 单次请求 P50 / P95 / P99 |
|---|---:|---:|---:|
| [SQLite WAL](evidence/volume.json) | 1200 / 1200 | 515.706 秒 | 321 / 1086 / 2121 ms |
| [SQLite WAL · 启用标包限制](evidence/volume-restricted.json) | 1200 / 1200 | 470.265 秒 | 299 / 967 / 1757 ms |
| [PostgreSQL 16.15](evidence/volume-pg.json) | 1200 / 1200 | 1034.603 秒 | 727 / 1810 / 3177 ms |
| [PostgreSQL 16.15 · 启用标包限制](evidence/volume-pg-restricted.json) | 1200 / 1200 | 817.211 秒 | 432 / 1986 / 5000 ms |

两种数据库各有一次在新增标包权限之前启动的基线运行。SQLite 实际使用文件库。PostgreSQL 启用 fsync、同步提交和全页写，独立核对了 1,200 个不同的 xmin。基线在加入准备及修复操作后共 1,211 份修订。停机、复制数据目录、重新启动后，复核通过的页码仍为 1 至 600。基线恢复用时 4.623 秒。开启标包限制后多一笔授权记录，冷恢复核对 1,212 份修订，耗时 1.784 秒。各轮并行任务负载不同，不能把耗时差异归因于标包授权。

- 幂等重放没有增加版本。同一键改内容、伪造摘要和旧摘要均返回 409。
- 改派第 301 页后，已复核数由 600 降至 599，重新办理后恢复 600。数据完整性与外键核对通过。
- 这里测量的是单个写入者、逐笔业务事务。没有打满多用户并发。数据库文件统计受压缩、页分配和日志策略影响，不能据此推导每个用户的容量。逐次完整修订的存储成本值得持续跟踪。

[空间迁移与授权流程](history.md) · [三卷分页回执](evidence/office.json) · [长卷复测过程](../next/v3-volumes.md)

## V4　哪些增强值得采用

| 对照 | 观察 | 部署选择 |
|---|---|---|
| [规则与 Ollama](evidence/v4-runtime.json) / [llama.cpp + Qwen 3.5 0.8B](evidence/v4-llama.json) | 两次 Ollama HTTP 未能按时完成，另用本机同一权重经 CPU 完成 8 题。规则漏 0 多报 1，模型漏 2 多报 1，含 1 个关键漏项 | 维持规则核查和人工签审 |
| [Apple Vision 中文 OCR](evidence/v4-ocr.json) | 合成清晰扫描件 3 页 9 行，去空格后 102 字无差异，保留行定位。冷启动首张约 53 秒 | 可选延长超时，保留原页复核。尚未证明章印、手写和低清影像质量 |
| [BGE-large-zh](evidence/v4-retrieval.json) / [MemOS 文本组件](evidence/v4-memos.json) | 12 道正题，词法首位 / 前五为 5 / 6，BGE 混合为 9 / 12，MemOS 单独为 6 / 6，叠加混合仍为 9 / 12。各组在 3 道无关题中均返回了 1 道 | 本地知识可独立运行。本轮未观察到叠加收益。不能据此评判完整 MemOS 服务或长期组织经验继承 |
| [容量修复前](evidence/v4-scale-float.json) / [量化后](evidence/v4-scale-immediate.json) | 1,200 条不同向量，1,024 维。检查点从 12,942,884 降至 1,861,876 字节。三份索引同在时为 5,344,952 字节 | 在该合成语料上低于 6 MB 保存限制。损坏、失效或过载走词法回退 |
| [单进程限时队列](evidence/v4-scale-queue.json) | 4 个调用方各查 4 次。默认混合 4/16，其余回到词法。等候上限设为 5 秒时混合 16/16，全部请求 P95 从 937 增到 2,388 ms | 默认快速回退。允许较高等待时间的项目再启用队列。重启后被撤内容不可查，未撤内容仍可读 |

同题集和容量集分开生成。每个百分位只对应表中一次运行。向量耗时统计到服务方法返回，不含网络和认证。详见 [V4 安装条件、组件版本和复现脚本](../next/v4-local.md)。

## V5　企业协作与账务

[真实 Django CRM 只读快照](evidence/v5-django.json)由固定版本官方源码初始化。两部门各两笔合成交易，四笔匹配，四笔跨部门记录均未返回。故意在四行中改动六个字段，金额、阶段和币种各两处，全部检出。快照前后摘要一致，未向在线系统写回。

[PostgreSQL 并发核账](evidence/v5-postgres.json)覆盖 8 轮各 8 个写请求。重复请求只写一次，同一凭证争写只有一次成功，重用银行流水号被拒。最终两笔核验完成，合计 1,500.00 新元，物理冷恢复一致。撤权提交后的 8 个旧写请求全部被拒。与撤权同时发起的 7 个读取仍能看到提交前数据，不能承诺中断在途读取。

[组织工时复算](evidence/v5-roi.json)用两个项目、四个岗位、24 组同题记录验证分摊逻辑。合成节省 1,080 秒，容量折算 24.30 新元，假设成本 18.00 新元，净额 6.30 新元。试算 35% 仅验证公式。现金 ROI 为空，不据此推导客户收益或员工提效。详见[线上联调和组织验收条件](../next/v5-assurance.md)。

## 全版本检查

[运行中界面](evidence/browser.json)使用隔离的生产构建，Mac 上真实 Google Chrome 和 Playwright WebKit 共 14 个场景。WebKit 为窄屏深色触控模拟。两种引擎均核实公开检索、视图恢复、条款核查、客户决策链、长卷登记、标书依据、标包授权。实体触屏、真实 Safari、VoiceOver 和跨设备连续操作仍需复测。过往版本的真实设备结果不计入本轮。

### 回归对应的源码

| 检查 | 结果 | 核对方式 |
|---|---|---|
| [后端](evidence/final-be.json) | 316 个文件，2,052 项通过，0 失败、0 跳过 | 4 组并行，临时 PostgreSQL 16.15 和 Apple Vision 均启用。1,045 个文件在测试前后的摘要一致 |
| [前端](evidence/final-fe.json) | 175 个文件，877 项通过，0 失败、0 跳过 | Vitest 两个工作进程。739 个文件在测试前后的摘要一致 |
| 独立工具与静态检查 | 竞品监控 4 项、公开网址保护 5 项通过。ESLint、TypeScript 返回 0 | 前端回执 `codes` 顺序为 ESLint、Vitest、监控、网址保护、TypeScript |

按仓库商业回归脚本，前后端共 34 个含微信相关内容的文件在收集前排除。零跳过仅指入选用例。数据库迁移和原生文档识别的四个独立复核用例已经计入后端，不重复相加。浏览器、压力与单元测试覆盖有交叉，分列展示。

前端[修复前的首次回归](evidence/first-frozen-fe.json)有一项失败。`r22-bids.test.tsx` 的筛选冲突和权限切换场景耗时 5.77 秒，报告仅返回 `STACK_TRACE_ERROR`，不能确定根因。默认配置单文件复跑 51 项通过。[单例超时放宽至 20 秒](evidence/second-frozen-fe.json)后全组通过。[恢复默认超时后再次复查](evidence/third-frozen-fe.json)，标包筛选通过，旧资料迁移有一次焦点检查失败。标题挂载与 React 焦点效果发生在不同阶段。仅修正 `migration-panel.test.tsx`，等待预演和批次明细各自获得焦点，仍要求焦点落在原目标上。修改后单文件连续 5 轮、每轮 6 项通过。最终回归使用默认测试超时。

在历史提交 `bebf603` 的干净检出目录执行 `python3 -B scripts/acceptance/verify_snapshot.py`。脚本按相对路径对源码文件逐个计算 SHA-256，再校验按键排序的摘要清单。范围见[脚本](../../scripts/acceptance/verify_snapshot.py)。它还检查截图及主要测试回执的自洽性。文件变更、额外构建产物或行尾转换可能引起摘要差异。离线校验不重新执行压测，也不代表第三方审计。

### 转入生产试点前

| 责任人 | 下一次要验证的场景 | 验收记录 |
|---|---|---|
| 平台负责人、数据管理员 | 在获准的历史副本逐空间核对源表，双主机重跑中断续接、网络分区、数据库切换与旧版本回退 | 前后对象数、缺项、重复项、外部空间混入、未授权读取、恢复时间和恢复点。任何越权或丢失都要停止切换 |
| 标务、交付 | 对同一三卷文件用目标字体、Word、WPS 和实际签章插件导出，在客户模板复核目录、跨页表格与页数上限 | 逐页差异、原件摘要、复核人、撤回后下载结果。不能只凭 LibreOffice 页数签发 |
| 搜索、售前 | 带文字层错位、遮挡、表格和低清扫描件的盲测。按项目和时间切开样本，在等权限下比较本地、混合与可选组织记忆 | 关键金额和日期错漏、无关题误答、引用有效性、撤回后召回、每题复核时间、增量成本。增益不清楚则保持开关关闭 |
| 财务、销售运营 | 目标 CRM 沙箱、两家法人互斥权限、脱敏银行流水和账期。演练冲正、重复回调与撤权时的在途读 | 按法人、币种和期间核对笔数与金额。真实 ROI 需财务确认归因与增量成本 |
| 运维、产品 | 通过目标网关并发写同标包和不同标包，逐级增加账号。拆开鉴权、查询、整卷序列化和写盘计时。另在 Safari、VoiceOver 和实体触屏复测相同任务 | 每级请求数、冲突和超时、P95/P99、存储增长、重放一致性及岗位完成时间。先约定峰值和可接受延时，再判定容量 |

## 复现入口

仓库根目录使用 Node 22、Python 3.11，按[团队部署说明](../../README.md#quick-start)安装依赖。只用独立空库，工作台自动任务关闭。历史基线保留在本目录的 evidence 下，重新执行脚本会写到本机 output 目录。

```sh
export WECHAT_AGENT_AUTO_START=false PENDING_ITEM_RECOVERY_ENABLED=false
export RESEARCH_JOB_WORKER_ENABLED=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
export DATABASE_URL=sqlite:///:memory:
export PATH="$PWD/backend/.venv311/bin:$PATH"
mkdir -p output/acceptance
python scripts/acceptance/volume_transactions.py --restrict-lots
python scripts/acceptance/volume_transactions.py --pg-bin "$PG_BIN" --restrict-lots
python scripts/acceptance/history_pg.py --pg-bin "$PG_BIN"
python scripts/acceptance/v5_postgres.py --pg-bin "$PG_BIN"
AF_LOT_DEMO=1 python scripts/r26/run.py --next
(cd backend && AF_R15_REAL_PDF=1 AF_OFFICE_REPORT="$PWD/../output/acceptance/office.json" \
  python -m pytest -q tests/test_commercial_response_collaboration.py::test_three_format_pairs_independent_delivery_and_page_limit)
COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_PROVENANCE=1 \
  COMMERCIAL_CHECK_OUTPUT="$PWD/output/acceptance/commercial.json" npm run check:commercial
```

`PG_BIN` 指向含 postgres、pg_ctl、initdb 的本地 PostgreSQL 目录，脚本在临时路径创建仅 Unix socket 可访问的实例。办公测试需安装 LibreOffice、Poppler 和可嵌入中文字体。浏览器演练用 `R26_CHROME` 指定 Chrome，`R26_PLAYWRIGHT` 指向安装好 WebKit 的 Playwright 模块。在线 TED 测试只在另加 `AF_LIVE_TED=1` 时请求公开端点，离线默认跳过。独立运行四项本机能力的回执见[可选依赖复核](evidence/optional.json)。
