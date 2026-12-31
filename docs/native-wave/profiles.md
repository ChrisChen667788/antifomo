# 团队候选接口与试用范围

主工作台安装版本为 [3.0.0-rc.12](../releases/3.0.0-rc.12.md)。下列独立应用在同一源码树中实现，带独立版本、可调用接口与自动化验收。它们不改主服务的权限边界。旧版本路由仅在候选应用中移除，主工作台仍保留原读法。要评估旧接口能否整体下线，还须清点真实客户端、核验业务数据及演练回退。

| 应用版本 | ASGI 工厂 | 可办理的事情 |
| --- | --- | --- |
| 3.40.0-alpha.1 | operations_app | [按岗位备会及答疑差异](../next-wave/review-delta.md)、[证明延期提醒](../next-wave/proof-inbox.md)、[承诺快照](../next-wave/issue-snapshot.md)、[投诉接续](../next-wave/escalate-team.md)、旧引用盘点 |
| 4.49.0-alpha.1 | evidence_app | 四元范围引用、可逆查询、索引切换、保留期冲突、[扫描校对](../next-wave/scan-team.md)、[逐句复核及动作重放](../next-wave/runtime-check.md)、方法停用、迁移前检查 |
| 5.8.0-alpha.1 | host_app、partner_app | [伙伴双向确认](../next-wave/native-partner.md)、[预审 PDF 交付](../next-wave/partner-files.md)、[合成账号退场](../next-wave/partner-departure.md) |

## 先试用

[候选操作台](../next-wave/candidate-console.md)覆盖部分高频动作。在已安装仓库测试依赖的副本执行下列命令，可用两个浏览器内核和真实团队登录流程走通。该方法使用合成账户和独立迁移库，不接触已有账户。

```sh
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
node scripts/next_wave/candidate_console_test.mjs
```

单独部署试用时，仅使用隔离数据库及其签发的短时会话。先按团队快速启动完成同一隔离库的迁移和登录。下例需要将 AF_LAB_DATABASE_URL 明确设为该库。逐个替换工厂名，使用不同端口。禁止向公网开放或把内网主服务、主办方服务反向代理给伙伴。候选入口没有发放令牌的接口。请求只使用 Authorization 请求头，服务按现有会话复验，勿把令牌写入 URL、脚本或试验报告。

```sh
export PYTHONPATH=backend:scripts:scripts/next_wave
export DATABASE_URL="${AF_LAB_DATABASE_URL:?supply an isolated laboratory database}"
export COMMERCIAL_TEAM_MODE=true WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
backend/.venv311/bin/python -m uvicorn team_candidate:evidence_app --factory --host 127.0.0.1 --port 8174 --workers 1
```

浏览器打开 http://127.0.0.1:8174/console 。响应头 X-AF-Contract 和 X-AF-Audience 标识版本与受众。HTML、错误、业务结果均禁止缓存。默认不挂载主应用的通用路由和登录入口。以下相对路径以 /api/commercial/opportunities/{oid}/review-lab 为前缀。

## 迁移与恢复

- 3.x 的 GET /legacy.json 只在显式启用原有引用预演开关时向空间所有者开放。先复算原生投标书的可读引用，再核对项目版本和已映射项。下载仅含待办摘要、定位键和计数。遇到撤权或中途换版须重新取数。未纳入既有投标书的散落文件需要另行盘点。
- 4.x 对原 reference-ledger 与 reference-preview 返回 410 和转换示例。操作人用 /evidence 的 convert 获取候选，确认无歧义后才可通过 open 读回。单个 ref 无法定位。旧投标书与新标包没有天然一一关系，不能仅凭名字拼接。
- 离线三卷重现见[签发包核验](../next-wave/archive.md)。独立解释器在空目录只依赖已获准的原包、凭据和交付分类，按顺序重建七文件。原包缺失不会被自动补写。无原始生产包及第二台物理设备验收。

## 查询和索引

使用 POST /index，指定 lot、revision、tree。首次读取用 search，返回本次树的 base 和索引 generation。树示例为 `{"all":["验收",{"any":["付款","尾款"]}]}`。edit 接收 change，含 base、下标 path、原节点 expect 和新节点 replace。返回的 undo 可作为下一次 change。编辑只改变调用方提交的查询树。

stage 在发布锁外构建关键词索引。activate 逐行反向校对单字、双字片段，再用同一查询与当前可读原文直接检索比对，通过后才原子切换。undo 允许退回同修订上一份索引一次。discard 清理当前分区。以上动作均带上次返回的 generation。读请求固定当前分区，前后两次检查原卷，若并发改动会返回 409 与增删改引用，撤权时只返回拒绝。新索引未就绪时从实时可读原文回退，无命中时显示 index_pending。已就绪后区分 no_match 和 filter_conflict。

每个进程最多 12 个分区，单次建索引不超过 18 万字符。分区按登录会话、用户、空间、项目及标包隔离，15 分钟后在下次请求清理。索引仅在内存保留片段散列与引用。散列不等于匿名化。容量、重启恢复、跨节点同步需另测。该关键词分区独立于[三路融合试验](../next-wave/retrieval-trial.md)。

## 保留要求和项目经验

- POST /retention 的 report 要求提交完整当前地址与带时区的冲突规则。冲突生成冻结记录。GET /retention 仅给空间所有者返回其有权阅读的条目。ack 须提供票据和记录修订，确认仍保持冻结，不能销毁。接口没有外发能力，也没有强制控制第三方存储生命周期。[离线副本管理](../next-wave/derived-store.md)可以通过候选应用的 app.state.retention_stores 注册本机预览库，键为四个字符串组成的 (空间 ID, 项目 ID, 标包, 文档摘要)，值为 (主体, 本地目录) 元组的列表。仅允许由部署人员在服务端配置。冲突上报先校验每份库的主体与来源，并设置持久保留，再写提醒。已冻结的目录在提醒失败时继续冻结。后续离线策略同步及签收都不会解除冻结。没有注册的外部存储不在此范围内。当前仅支持冻结，解冻需另行制定审批与恢复方案。
- 先在原生经验管理中由使用人选用并验证返工、由独立经理复核，再在源项目 POST /counterexample。参数包含 method、version、target、use 及 idempotency_key。需同时有两项目经理权限，核验使用人、复核人、当时版本及结果。写入原方法的下一修订，保留反例摘要和原始修订。之后该版本从建议和融合检索消失。
- GET /api/commercial/spaces/{sid}/review-lab/partner-migration 是空间所有者的分页预检。返回可见卷册的文档摘要、邀请标包、补件及响应书引用。默认每页 10 项，使用 after 翻页直至为空。不可核实的项目仅统计数量。清单反映当前可见范围，不推断历史上具体由谁下载过文件。

## 伙伴边界

伙伴与主办方在同一项目出现混合身份时，两个专用入口均拒绝该请求。主办方提供企业和项目绑定后，受邀人才可确认，不能自行建立绑定。按原有成员权限与显式邀请取交集。伙伴端仅保留本人确认、查看、签收、记录及受限审计。撤权或离职后每一次读写都重查有效性。单独的本地会话退场实验只可操作专门建立的合成账户。真实身份平台的会话回收、生产文件存储、物理隔离和全企业迁移尚未验收。
