# 逐项核对 · 3.0.0 到 5.8.0

[使用入口](README.md) · [验收说明](verification.md) · [原始 200 项计划](../next-wave/README.md)

按原计划序号 10 至 109 对齐。同一成果只归入一个主要交付形态。工作台表示具备可操作入口与对应测试，候选接口需要按版本启动专用服务，独立工具需要单独运行，隔离演练使用合成数据或临时环境，每一项均标明适用边界和仍需验证的内容。这些类别均不代表生产正式发布。点击版本查看模块用法，点击交付形态查看对应的测试文件或演练程序。

工作台 59 · 候选接口 23 · 独立工具 10 · 隔离演练 8

## 3.x

| 序 | 目标版本 | 原始要求 | 已有实现 | 交付形态 | 限制与剩余工作 |
|---:|---|---|---|---|---|
| 10 | [3.0.0 · 统一版安装和升级](../next-wave/verification.md) | 同一提交全量回归，两条历史升级路径与回退演练成功 | 两个旧迁移起点分别通过 SQLite 与 PostgreSQL 的升级、重复升级、备份恢复 | [隔离演练](../../scripts/acceptance/upgrade_trial.py) | 真实团队的生产备份需另行演练 |
| 11 | [3.1.0 · 跟进列表视图方案](../next-wave/views.md) | 本人可保存多组范围并切换，身份切换不串用 | 枚举视图按身份、角色、空间分区，跨标签接收须明确同意 | [工作台](../../src/components/commercial/daily-views.test.tsx) | 每组最多六个，仅同一浏览器会话 |
| 12 | [3.2.0 · 视图变更预览](../next-wave/views.md) | 列出增加、移除和排序变化，取消不影响当前结果 | 预览增减与顺序差，取消后丢弃迟到响应 | [工作台](../../src/components/commercial/daily-views.test.tsx) | 不预取未授权页 |
| 13 | [3.3.0 · 逾期任务日历](../next-wave/schedule.md) | 跨时区截止精确到分钟，未定日期单列 | 区分时区偏移、夏令时与未定日期 | [工作台](../../src/components/commercial/daily-schedule.test.tsx) | 基于最近一次服务端取数 |
| 14 | [3.4.0 · 商机跟进时间预算](../next-wave/schedule.md) | 超出当日余量的任务允许人工改排 | 按可见队列查看当天余量，预演人工改排 | [工作台](../../src/components/commercial/daily-budget.test.tsx) | 草案只在本页，不改变原预约 |
| 15 | [3.5.0 · 责任交接清单](../next-wave/native-sales.md) | 临时代岗结束后逐条确认归还，保留交接理由 | 按主题提议、接收、退回、归还和收回，记录原因 | [工作台](../../backend/tests/test_commercial_wave_sales.py) | 不增加成员权限 |
| 16 | [3.6.0 · 重复联系预警](../next-wave/native-sales.md) | 同一客户同主题接触前提示同事最近一次沟通 | 同客户同主题检查最近 48 小时已核验的对客沟通 | [工作台](../../backend/tests/test_commercial_wave_sales.py) | 最多检查 100 条其他项目记录 |
| 17 | [3.7.0 · 客户会议准备包](../next-wave/review-delta.md) | 按岗位只列待确认问题、有效原文和负责人 | 按当前岗位列待确认问题、责任人及可读原文，经理可切换岗位 | [候选接口](../../scripts/next_wave/review_delta_acceptance.py) | 撤回后隐藏，未接入默认会议页 |
| 18 | [3.8.0 · 会后承诺变更](../next-wave/review-delta.md) | 对比会前会后承诺，未确认项不得成为正式承诺 | 比较两次会议的原文、范围及期限变化，未确认项不得转正式承诺 | [候选接口](../../scripts/next_wave/review_delta_acceptance.py) | 会前需记录原版本号，不用于合同解释 |
| 19 | [3.9.0 · 沉默商机回访](../next-wave/native-sales.md) | 按阶段计算无有效接触时长，内部编辑不重置 | 核验人与登记人分离，阶段计时不受内部编辑刷新 | [工作台](../../backend/tests/test_commercial_wave_sales.py) | 以当前项目已核验联系为准 |
| 20 | [3.10.0 · 销售预测复盘](../next-wave/review-delta.md) | 锁定预测时点，按失单原因分解偏差 | 依据已锁定预测与失单阶段证据，按原因和原币汇总差额 | [候选接口](../../scripts/next_wave/review_delta_acceptance.py) | 空间负责人，至多 50 个当前可读项目 |
| 21 | [3.11.0 · 多地区搜索队列](../next-wave/native-radar.md) | 用户确认批次上限后逐地区执行，可停可续 | 保存个人地区批次，暂停、续查和失败重试 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 每次向 TED 发请求前由操作者确认 |
| 22 | [3.12.0 · 采购代码词典](../next-wave/native-radar.md) | 子类扩展可预览并能排除无关项 | 预览已观测代码、前缀和排除组合 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 不推断未见过的官方类目 |
| 23 | [3.13.0 · 公告覆盖日历](../next-wave/native-radar.md) | 区分抓取空日、失败日和停采日 | 按国家与日期拆分空日、停采、失败、限频、短页 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 固定公开响应样本 |
| 24 | [3.14.0 · 更正关联候选](../next-wave/native-radar.md) | 只有可回查的原公告引用可建立修订关系 | 检查原公告可追溯性和候选修订关系 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 人工确认是否采纳 |
| 25 | [3.15.0 · 跨语言公告对齐](../next-wave/native-radar.md) | 采购方、编号和标包共同对齐，译文单独显示 | 同时核验项目号、采购方和标包，显示语种与冲突字段 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 没有把所有原始值并排展示 |
| 26 | [3.16.0 · 标包截止联动](../next-wave/native-radar.md) | 更正截止后重排内部检查项，保留原预约 | 计算变更前后截止及团队内部时间差 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 只提出改期建议，保留原预约 |
| 27 | [3.17.0 · 采购资格预判](../next-wave/native-radar.md) | 按投标主体显示资质缺口和失效日 | 按拟投主体比对资格条件和失效日 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 资格结论须由投标负责人复核 |
| 28 | [3.18.0 · 境内公告来源复检](../next-wave/source-recheck.md) | 来源迁移后重新核对正文锚点并提示失联 | 核对两份政府采购公告，实站原文摘要一致，负例拒绝替换 | [独立工具](../../scripts/next_wave/test_source_recheck.py) | 迁移和失联另用 12 个本机 HTTP 场景验证 |
| 29 | [3.19.0 · 有效线索抽检](../next-wave/native-radar.md) | 盲评同一采集日人工样本，记录误报和漏报 | 选同日双人盲评批次核对样本和误报、漏报汇总 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 依赖已完成的双人标注 |
| 30 | [3.20.0 · 渠道成本比较](../next-wave/native-radar.md) | 按有效线索给出复核分钟与采集成本 | 按渠道和有效线索数核算分钟与采集成本 | [工作台](../../backend/tests/test_commercial_wave_radar.py) | 基于明确单价与工时假设，未测真实工时 |
| 31 | [3.21.0 · 条款拆解对照](../next-wave/native-bid.md) | 多页表格一行可追到全部来源页 | 标出跨页续行候选，并保留页号与原段 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 无明确表头或数字有歧义转人工 |
| 32 | [3.22.0 · 材料缺口归属](../next-wave/native-bid.md) | 一个证明覆盖多个包时仍分开授权 | 按已授权标包逐项列缺证、责任人与独立复核状态 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 其他包通过不代表本包通过 |
| 33 | [3.23.0 · 证明到期推演](../next-wave/proof-inbox.md) | 截止延期触发有效期复算并通知责任岗位 | 经理确认延期后复算证明有效期，按原卷分工生成站内待办及签收 | [候选接口](../../scripts/next_wave/proof_inbox_acceptance.py) | 需主动确认新日期，未接外部消息 |
| 34 | [3.24.0 · 招标答疑影响](../next-wave/review-delta.md) | 定位答疑改变的报价行与技术条款 | 对应正式答疑与原问题，定位报价差额和技术文字变更 | [候选接口](../../scripts/next_wave/review_delta_acceptance.py) | 多值、币种或格式不明不计算，语义仍需审核 |
| 35 | [3.25.0 · 报价舍入核对](../next-wave/native-bid.md) | 数量乘单价与小计差异逐项落到最小货币单位 | 逐行核对单价、数量、最小单位差异 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 不同币种不自动相加 |
| 36 | [3.26.0 · 税率及含税标记](../next-wave/native-bid.md) | 税基缺失阻断总价展示，保留原币金额 | 缺失税基时拒绝形成总计，保留原币 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 税率和税基由业务方复核 |
| 37 | [3.27.0 · 签章位置检查](../next-wave/native-bid.md) | 缺页和印章遮挡分别列出，不推定真伪 | 检查缺页、签章位置与人工保护区重叠 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 不判断印章真伪 |
| 38 | [3.28.0 · 答卷差异审阅](../next-wave/native-bid.md) | 逐段比对供应商复传的表格与已审版本 | 比对操作者选择的 XLSX 基线与复传答卷 | [工作台](../../backend/tests/test_commercial_wave_bid.py) | 不验证基线的独立签发，不自动回写答卷 |
| 39 | [3.29.0 · 交付承诺快照](../next-wave/issue-snapshot.md) | 签发时固定范围、排除项及验收条件 | 在签发事务冻结范围、排除项及验收分类，审批时关联七份文件 | [候选接口](../../scripts/next_wave/issue_snapshot_acceptance.py) | 仅新签发可用，演练用合成 PDF 替身，未接外发 |
| 40 | [3.30.0 · 归档重现](../next-wave/archive.md) | 在隔离机还原三卷，文件顺序和内容摘要一致 | 新解释器在隔离目录从原包重建七文件，逐字节比对且禁止覆盖 | [隔离演练](../../scripts/next_wave/test_release_archive_export.py) | 仍为同一台 Mac，未验证独立物理主机与办公软件渲染 |
| 41 | [3.31.0 · 启动会待办](../next-wave/native-delivery.md) | 缺少验收人或先决条件时拒绝自动接收 | 启动前核对验收人和必要条件，不自动接收 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 正式签收沿用原流程 |
| 42 | [3.32.0 · 范围例外审阅](../next-wave/native-delivery.md) | 合同外请求单独估时并要求重新确认 | 合同外范围单列估算人日及延期，提示重新确认 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 客户确认需单独取得 |
| 43 | [3.33.0 · 依赖网络](../next-wave/native-delivery.md) | 显示前置项与最晚开始时间，循环依赖可定位 | 展示依赖回路、最晚开始及负余量 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 未纳入节假日和人员冲突 |
| 44 | [3.34.0 · 验收测试卡](../next-wave/native-delivery.md) | 测试步骤、环境和结果绑定到相同版本 | 绑定验收步骤、环境、证据、结果与当前修订 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 需已登记测试记录 |
| 45 | [3.35.0 · 失败复验交接](../next-wave/native-delivery.md) | 复验只沿用未变化证明，变更项重新验证 | 仅沿用仍可核验的最新证据，标记复验 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 隐藏证据不能沿用历史通过结果 |
| 46 | [3.36.0 · 跨班暂停计时](../next-wave/native-delivery.md) | 分别核算客户等待及内部处理时间 | 处理、等待、复验和计费分钟分段汇总 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 以服务时钟已记录区间为准 |
| 47 | [3.37.0 · 投诉升级路径](../next-wave/escalate-team.md) | 识别主责和备岗同时离线，转到队长 | 用真实登录心跳区分在线、未知与双离线，触发检查生成唯一队长接续任务 | [候选接口](../../scripts/next_wave/escalate_team_acceptance.py) | 上报与检查由调用方触发，未部署值班客户端 |
| 48 | [3.38.0 · 续约条件盘点](../next-wave/native-delivery.md) | 未关闭服务事件带入续约复核 | 展示未关闭、暂停、超时和待回访工单 | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 不替代续约决策 |
| 49 | [3.39.0 · 客户回顾导出](../next-wave/native-delivery.md) | 对外版自动排除内部定价及未审结论 | 负责人复核后导出最小披露 CSV | [工作台](../../backend/tests/test_commercial_wave_delivery.py) | 只含验证日期与汇总，不能直接视为客户授权 |
| 50 | [3.40.0 · 旧引用兼容预演](profiles.md) | 列出仍在使用的裸文档 ID，导出迁移清单 | 从当前投标书源记录导出仍未映射的旧文档摘要与定位键 | [候选接口](../../scripts/next_wave/trace_acceptance.py) | 限启用预演且可读的项目，其他存量材料另查 |

## 4.x

| 序 | 目标版本 | 原始要求 | 已有实现 | 交付形态 | 限制与剩余工作 |
|---:|---|---|---|---|---|
| 51 | [4.0.0 · 证据定位协议二代](profiles.md) | 强制空间、项目、标包、修订四元范围，旧请求拒绝并提供转换样例 | af.ref.2 强制核对空间、项目、标包、修订和原文，旧接口 410 返回转换提示 | [候选接口](../../scripts/next_wave/candidate_acceptance.py) | 强制范围限 V4 候选应用，主工作台兼容入口保留 |
| 52 | [4.1.0 · 旧定位批量转换](../next-wave/native-evidence.md) | 同一旧 ID 在不同空间分别转换，不猜测多义项 | 逐包批量转换并保留未唯一匹配项 | [工作台](../../backend/tests/test_commercial_wave_evidence.py) | 跨空间由授权导出分别处理 |
| 53 | [4.2.0 · 原件存储抽检](../next-wave/native-audit.md) | 随机样本重读正文和附件，无法取证则标为缺失 | 依文件摘要和原文摘要复读主份及备份 | [独立工具](../../scripts/next_wave/test_lot_audit.py) | 仅在受控本地文件目录运行 |
| 54 | [4.3.0 · 跨节点断点清单](../next-wave/native-evidence.md) | 节点掉线后其他节点可从最后完整批次恢复 | 两种数据库分别在第 100 条提交后杀掉进程，重放后补至 121 条，旧版本提交被拒绝 | [隔离演练](../../scripts/next_wave/lot_failover.py) | 同机独立处理进程，未证明异地容灾 |
| 55 | [4.4.0 · 历史修订并发校验](profiles.md) | 读取期间出现新修订则报告确切变化范围 | 对读取前后两次原卷快照计算新增、移除与改动引用 | [候选接口](../../scripts/next_wave/index_acceptance.py) | 撤权仅返回拒绝，不提供旧资料 |
| 56 | [4.5.0 · 影子索引切换](profiles.md) | 双读相符后才允许切换，支持一次回退 | 逐行重验影子关键词索引及双读结果，再切换并支持一次回退 | [候选接口](../../scripts/next_wave/index_acceptance.py) | 仅同修订可回退，限单进程 |
| 57 | [4.6.0 · 原件删除影响预览](../next-wave/native-audit.md) | 删除前列出签发、合同与知识条目依赖 | 复查签发、合同、知识关联并列出销毁影响 | [独立工具](../../scripts/next_wave/test_lot_audit.py) | 依赖人工导出，外部关系未知时不允许销毁 |
| 58 | [4.7.0 · 保留期冲突队列](profiles.md) | 保留要求冲突时冻结销毁并通知管理员 | 绑定原卷，冻结并投递空间负责人站内队列，已登记预览库阻止清理 | [候选接口](../../scripts/next_wave/governance_acceptance.py) | 需配置预览库清单，无第三方存储强制控制 |
| 59 | [4.8.0 · 证据副本到期](../next-wave/derived-store.md) | 无原件权限时撤销派生预览，不泄露标题 | 先阻断授权已撤销的查询，移除受管预览索引再复查文件 | [独立工具](../../scripts/next_wave/test_derived_store.py) | 只在受控目录内生效，依赖新授权快照送达 |
| 60 | [4.9.0 · 跨库恢复抽查](../next-wave/native-audit.md) | 用单独备份重建并对比各类证据数量 | 从本地独立备份样本重建并对照证据摘要与计数 | [独立工具](../../scripts/next_wave/test_lot_audit.py) | 未验证独立备份设备 |
| 61 | [4.10.0 · 扫描件页序纠偏](../next-wave/native-scan.md) | 混合横竖版按页校正，保留原旋转信息 | 按 EXIF 和人工旋转信息复核方向及连续页序 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 页面归属由经办人指定 |
| 62 | [4.11.0 · 合并表格续行](../next-wave/native-scan.md) | 跨页抬头不重复计行，合计可复算 | 续行拼接校验、重复表头排除及金额合计 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 无法解析时保留待核 |
| 63 | [4.12.0 · 中文金额大写核对](../next-wave/native-scan.md) | 大小写差异定位到行且不自动改正文 | 用整数分核对大小写并保留原文 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 不自动更改正文 |
| 64 | [4.13.0 · 印章与文本遮挡](../next-wave/native-scan.md) | 遮挡区域单独标识，局部复扫可替换 | 检测文字框和印章交集并核验局部复扫 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 需要人工框选，不作真伪鉴定 |
| 65 | [4.14.0 · 时间区间纠错](../next-wave/native-scan.md) | 识别首尾倒置和不可能日期，保留原始字串 | 标出倒序区间、无效日期和闰日问题 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 保留输入原字串 |
| 66 | [4.15.0 · 多栏版面阅读](../next-wave/native-scan.md) | 双栏公告按阅读顺序串接，可切回页图 | 依据指定分栏线重建阅读顺序并切回页图 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 跨栏段落须先拆开 |
| 67 | [4.16.0 · 中英混排编号](../next-wave/native-scan.md) | 相似字符差异按原件及候选并列展示 | 英数字混排编号与近似字符候选并列 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 不自动替换编号 |
| 68 | [4.17.0 · 手写批注隔离](../next-wave/scan-team.md) | 批注与正文分别索引，默认不作正式承诺 | 分离索引批注与原文，正文查询排除批注，回查按授权过滤 | [候选接口](../../scripts/next_wave/scan_team_acceptance.py) | 需人工标明批注，无手写区域自动识别 |
| 69 | [4.18.0 · 扫描质量分层](../next-wave/native-scan.md) | 按分辨率和噪声报告字符错误率 | 按 DPI 与噪声分组展示参考字符错误率 | [工作台](../../backend/tests/test_commercial_wave_scan.py) | 缺少参考转录不报准确率 |
| 70 | [4.19.0 · 复核员一致性](../next-wave/scan-team.md) | 双人分歧进入第三人判定，保留原判断 | 用独立登录复核制，保留两人判断并由第三人裁决分歧 | [候选接口](../../scripts/next_wave/scan_team_acceptance.py) | 临时团队库，未接企业统一身份认证 |
| 71 | [4.20.0 · 岗位词库版本](../next-wave/native-evidence.md) | 别名变更可预览命中差异，冲突时回退 | 个人岗位词库先预览命中差异，后保存与回退 | [工作台](../../backend/tests/test_commercial_wave_evidence.py) | 按个人、标包、岗位隔离 |
| 72 | [4.21.0 · 标包内查询树](profiles.md) | 与或条件可逆编辑，保留检索范围 | 支持嵌套且或查询、逐节点替换及撤销，绑定查询范围 | [候选接口](../../scripts/next_wave/index_acceptance.py) | 单树至多 32 个条件，不覆盖默认工作台的平铺查询 |
| 73 | [4.22.0 · 跨附件数字核对](../next-wave/native-evidence.md) | 区分预算、限价和已签金额，歧义标出来源 | 预算、最高限价、已签金额分组比较 | [工作台](../../backend/tests/test_commercial_wave_evidence.py) | 原生界面限定已支持的人民币写法 |
| 74 | [4.23.0 · 原文段落回跳](../next-wave/native-evidence.md) | 更新索引后优先按修订和锚点定位旧段 | 核对修订与段落摘要，修订变化需再次确认 | [工作台](../../backend/tests/test_commercial_wave_evidence.py) | 不自动定位到多义原段 |
| 75 | [4.24.0 · 相似方案检索](../next-wave/retrieval-trial.md) | 分别显示关键词、语义和岗位经验命中依据 | 关键词、静态词表向量、已审岗位方法三路解释和融合，复验来源变动 | [独立工具](../../scripts/next_wave/test_retrieval_trial.py) | 需独立运行，词表为合成演练配置 |
| 76 | [4.25.0 · 混合检索校准](../next-wave/retrieval-trial.md) | 以保留题集比较单路与融合的前五条命中 | 固定 17 题的前五命中为关键词 7、语义 5、经验 4、融合 13 | [独立工具](../../scripts/next_wave/test_retrieval_trial.py) | 未在生产语料调优权重 |
| 77 | [4.26.0 · 索引分区升级](profiles.md) | 按项目滚动重建，查询不中断且不混读 | 分区重建期间读者固定原快照，按会话、项目和标包独立发布 | [候选接口](../../scripts/next_wave/index_acceptance.py) | 进程内上限 12 个分区，重启后需重建 |
| 78 | [4.27.0 · 撤权后索引清理](../next-wave/derived-store.md) | 撤销同步阻断查询，异步核查副本清理 | 原生访问实时复核，独立工具分批清理失效预览并验证物理文件 | [独立工具](../../scripts/next_wave/test_derived_store.py) | 不覆盖用户自主下载的文件和异地备份 |
| 79 | [4.28.0 · 搜索零结果诊断](profiles.md) | 分别说明无匹配、索引延迟和条件冲突 | 查询分别返回无匹配、条件冲突与索引待就绪，失效时回退原文 | [候选接口](../../scripts/next_wave/index_acceptance.py) | 尚未接默认前端查询组件 |
| 80 | [4.29.0 · 低召回补问](../next-wave/native-evidence.md) | 先展示推断条件，只有确认后扩大范围 | 仅在明确确认后用更宽松条件重查 | [工作台](../../backend/tests/test_commercial_wave_evidence.py) | 不会自动跨包 |
| 81 | [4.30.0 · 本机能力预检](../next-wave/native-runtime.md) | 离线检测上下文、模型格式和可用内存 | 核对本地引擎、格式、上下文和可用内存 | [工作台](../../backend/tests/test_commercial_wave_runtime.py) | 只检查显式配置，不拉取模型 |
| 82 | [4.31.0 · 请求资源配额](../next-wave/runtime-check.md) | 并发重型任务不挤占交互问答 | 持久队列为交互任务保留通道，批量异常时保留原生规则 | [独立工具](../../scripts/next_wave/runtime_check_acceptance.py) | 真实模型满载调度和长期压力仍需实测 |
| 83 | [4.32.0 · 长材料切片预算](../next-wave/native-runtime.md) | 展示预计耗时和被排除章节 | 按原文估算切片、超长行和预计时间 | [工作台](../../backend/tests/test_commercial_wave_runtime.py) | UTF-8 上界与时间假设，不是实测 token |
| 84 | [4.33.0 · 冷启动降级](../next-wave/native-runtime.md) | 模型不可用时原生检索与表单仍可办理 | 模型不可用或输出有误时保留本地规则 | [工作台](../../backend/tests/test_commercial_wave_runtime.py) | 真实本地模型已触发回退 |
| 85 | [4.34.0 · 结构化输出校验](../next-wave/native-runtime.md) | 金额、来源不完整的输出不进入建议卡 | 核对输入金额与当前可读原文，结构不全则阻止使用 | [工作台](../../backend/tests/test_commercial_wave_runtime.py) | 只覆盖受支持币种与格式，不代表全体模型输出 |
| 86 | [4.35.0 · 重试去重](../next-wave/runtime-check.md) | 同一请求恢复不得重复创建项目动作 | 已确认项目行动及回执在同一事务内写入，断线重放和并发恢复只新增一次 | [候选接口](../../scripts/next_wave/runtime_check_acceptance.py) | 需要用户确认，不包含第三方 CRM |
| 87 | [4.36.0 · 结果引用检查](../next-wave/runtime-check.md) | 缺少可读出处的句子标为待核实 | 逐句核查当前原文及位置，缺出处或否定词截断退回复核 | [候选接口](../../scripts/next_wave/runtime_check_acceptance.py) | 限定原文一致性，不判断合同语义 |
| 88 | [4.37.0 · 模型更新对照](experiments.md) | 同一批输入按速度、准确和拒答分别对照 | 两个本地模型在八条相同输入上交换顺序，分开计时、命中、拒答与格式失败 | [隔离演练](../../scripts/next_wave/model_duel.py) | 小样本复测，未把任一模型设为默认 |
| 89 | [4.38.0 · 推理资源审计](../next-wave/native-runtime.md) | 本地记录耗时和用量，日志排除正文 | 只记时长、数字、摘要、状态和用量 | [工作台](../../backend/tests/test_commercial_wave_runtime.py) | 同一人同一项目保留最近 50 条 |
| 90 | [4.39.0 · 离线包回滚](../next-wave/model-package.md) | 模型升级失败后恢复上次可运行配置 | 安装、验证、切换和回滚原生离线词向量包，实测进程中断恢复 | [独立工具](../../scripts/next_wave/test_model_package.py) | 限 POSIX 私有目录，未升级线上生成模型或 GGUF 服务 |
| 91 | [4.40.0 · 案例去标识预览](../next-wave/native-coach.md) | 输出前人工检查人员、客户、报价和项目代号 | 输出前人工核查人员、项目、客户及报价 | [工作台](../../backend/tests/test_commercial_wave_coach.py) | 脱敏待人工确认，不对外发 |
| 92 | [4.41.0 · 经验适用条件](../next-wave/native-coach.md) | 给出行业、规模、岗位及禁用场景 | 填写行业、规模、岗位和禁用情景，检查经验适用性 | [工作台](../../backend/tests/test_commercial_wave_coach.py) | 以本次操作者输入为准 |
| 93 | [4.42.0 · 复用失败说明](profiles.md) | 反例可推翻旧经验，原建议可追溯 | 使用人登记返工并经经理复核，关联精确版本和失败回执，停用后退出检索 | [候选接口](../../scripts/next_wave/trace_acceptance.py) | 须在来源和目标项目同时授权，不能跨组织套用 |
| 94 | [4.43.0 · 导师复核池](../next-wave/native-coach.md) | 作者不能自审，临时代岗撤销立即失效 | 作者不能自审，撤权后重新复验原有导师资格 | [工作台](../../backend/tests/test_commercial_wave_coach.py) | 完整审批沿用原生方法管理 |
| 95 | [4.44.0 · 新人分步训练](../next-wave/native-coach.md) | 从识别机会到接收交付逐步撤去提示 | 从识别商机到接收交付逐步撤去提示 | [工作台](../../backend/tests/test_commercial_wave_coach.py) | 用于隔离岗位练习 |
| 96 | [4.45.0 · 盲题污染排查](../next-wave/native-coach.md) | 同一项目改写题不得跨训练集与测评集 | 同源和高相似度题目分组隔离 | [工作台](../../backend/tests/test_commercial_wave_coach.py) | 深度改写仍有漏判可能 |
| 97 | [4.46.0 · 本地经验收益分层](../next-wave/native-coach.md) | 按岗位与入职时长对比独立完成率 | 四岗位三档资历按 60 个合成身份比较，检查人工提示及缺测 | [隔离演练](../../scripts/next_wave/role_acceptance.py) | 脚本计分数据，不能解释为新人真实表现 |
| 98 | [4.47.0 · 可选记忆增量实验](experiments.md) | 相同题目随机交叉，记录延迟和单位有效成本 | 72 题交叉测原生、混合和真实 MemOS 本地插件，分别正确 47、48、47 题 | [隔离演练](../../scripts/next_wave/memory_crossover.py) | 计算每正确题的排序用时，非财务成本，仅 28 题实际走插件 |
| 99 | [4.48.0 · 记忆退出演练](experiments.md) | 关闭外部组件后本地全部核心任务仍可执行 | 停止真实插件子进程并移除临时库，复跑本地 72 加 52 道题 | [隔离演练](../../scripts/next_wave/memory_crossover.py) | 仅本机插件与本地检索，未撤除线上服务 |
| 100 | [4.49.0 · 合作方权限迁移预览](profiles.md) | 列出旧空间级授权会暴露的标包和资料 | 负责人分页列出可核实项目的标包、文档摘要、响应书和补件 | [候选接口](../../scripts/next_wave/governance_acceptance.py) | 不可读项目只报数量，不代表所有历史主体曾经访问 |

## 5.x

| 序 | 目标版本 | 原始要求 | 已有实现 | 交付形态 | 限制与剩余工作 |
|---:|---|---|---|---|---|
| 101 | [5.0.0 · 合作方身份协议二代](profiles.md) | 去除继承的空间访问权，外部身份须绑定企业和明确项目 | 主办与伙伴入口隔离，空间角色不能替代项目、企业和邀请绑定 | [候选接口](../../scripts/next_wave/candidate_acceptance.py) | 新入口仍需有效底层会话，主服务存量接口未下线 |
| 102 | [5.1.0 · 伙伴邀请确认](../next-wave/native-partner.md) | 邀请过期、撤回和转发给他人均不能进入项目 | 受邀者亲自确认，过期、转发、撤回均阻断 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 需已有授权成员身份 |
| 103 | [5.2.0 · 双方法人校验](../next-wave/native-partner.md) | 同名企业按登记标识区分，冲突转人工 | 用国家码和登记标识区分同名企业，冲突转人工 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 未接入外部企业登记机关 |
| 104 | [5.3.0 · 协作范围模板](../next-wave/native-partner.md) | 联合投标与分包角色有独立默认权限 | 合作模板与原邀请动作取交集 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 不扩大现有权利 |
| 105 | [5.4.0 · 临时授权审批](../next-wave/native-partner.md) | 越出岗位范围须二次复核，过期立即收回 | 临时权限需双人独立确认，最长期限 24 小时 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 限本模块支持的业务记录 |
| 106 | [5.5.0 · 外部人员离职](../next-wave/partner-departure.md) | 会话、文件和临时授权同时失效 | 伙伴停用后阻止继续访问，专用本地合成账户再由所有者显式回收会话 | [隔离演练](../../scripts/next_wave/partner_departure_acceptance.py) | 只在独立内存库启用，生产 SSO 和多岗账号未验收 |
| 107 | [5.6.0 · 跨企业引用回收](../next-wave/native-partner.md) | 撤回后历史链接不得展示旧正文 | 原链接撤回后再次打开拒绝旧正文 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 人工永久收回与暂时停用分别提示 |
| 108 | [5.7.0 · 共享附件交付](../next-wave/partner-files.md) | 替换文件后原接收确认失效 | 两版预审 PDF 实传、逐字节核对、签收与撤回，替换后旧确认失效 | [候选接口](../../scripts/next_wave/test_partner_files.py) | 需预登记文件摘要，限 256 KiB，主工作台仍只传文本 |
| 109 | [5.8.0 · 协作审计包](../next-wave/native-partner.md) | 分别导出双方可见记录，验证无内部批注 | 伙伴区按双方可见范围分别导出审计记录，隐藏内部字段 | [工作台](../../backend/tests/test_commercial_wave_partner.py) | 不覆盖全部候选接口及授权恢复事件 |
