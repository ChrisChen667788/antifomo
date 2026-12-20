# Anti-FOMO 竞品来源复核单 · 2026-12-20

维护者 **ChrisChen667788** 已于 2026-12-20 逐项复核并确认以下 13 项的范围与基线。下表每一行均适用该复核人和日期。

[GitHub 任务 #10](https://github.com/ChrisChen667788/antifomo/issues/10) · [主线采集](https://github.com/ChrisChen667788/antifomo/actions/runs/50583695398) · [完整报告](./competitive-reviews/2026-12-20-observation-report.json)

已逐项接受下表的页面摘要作为下轮比对起点。仅接受表列范围，历史比较结论不续期，未列明的能力仍需独立验证。不会改变路线图或发布决定。

报告采集于 2026-12-20T05:01:27.404Z，摘要为 `c21a9c39c966b064fc688e9586d67efab8ce2357516c613262d76c0f2ddb4df0`。对照登记基线有 10 项变化，2 项相同，Google 首次建档。

|来源及实际入口|较 12 月 14 日|本轮确认范围|完整页面摘要 SHA-256|
|---|---|---|---|
|[WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/Overview)|变化|仅保留办公任务与交付物说明。连接器权限和任务效果需另测。|`9dc17d4af2eefcd5f20b5046ceae643da250473f4d19dc807cd62ccad9c16223`|
|[TRAE](https://docs.trae.cn/)|变化|按合并后的 TRAE 跟踪工程协作。保留 TraeWork 历史名称，单独区分轻量版。|`3303087d195975c18d91626d42ce6061f1f61fcd6af2c9157670d733469ffcc3`|
|[QwenWork](https://qwenwork.cn/docs/product-introduction)|相同|仅纳入千问办公产品介绍。可编辑文档不证明特定模型表现或钉钉接入权限。|`b4bcde03f13e92ed650365b33dcdc6d68e837a37cebdd7350920ff50ccf73a64`|
|[LangHub](https://www.langhub.cn/?locale=zh)|相同|原入口当前标题为 Noumi。只记录入口和标题，撤下旧 LangHub 的规划、校验、回滚主张，暂不推断两者能力延续。|`eb15818349cadc57e0edd0896feedac8a783aaf660d715035bfae7357320a9cd`|
|[DuMate](https://cloud.baidu.com/doc/Dumate/index.html)|变化|仅跟踪百度 Dumate 文档入口。索引页不足以证明桌面执行安全或成功率。|`b5920be6e7d3021981dabf55a556fb1a9c05fd151777211998103c3dbc2a664a`|
|[Tencent QClaw](https://www.tencentcloud.com/zh/document/product/1300/81043)|变化|仅保留本地助手与消息入口说明。未授权或测试桌面控制。|`f79fc58c6382a520da73225794e0a21ffe6611f739e52ee7694d6e3af9232cab`|
|[Codex](https://raw.githubusercontent.com/openai/codex/main/README.md)|相同|仅跟踪 CLI 安装与用法。撤回旧版指定型号、最强及可用性断言。|`889ec19da8e428ba04cb7e3055a3865247539b006a8ad3d70b36fab3ff252dcd`|
|[Claude Code](https://code.claude.com/docs/en/setup)|变化|仅跟踪 Claude Code 安装配置。撤回旧版型号和套餐排名断言。|`866b758940674ff0792f1a0e2554efb00d5d4d79367f60647ce0cf8dee2ef71d`|
|[Gemini Enterprise Agent Platform](https://docs.cloud.google.com/gemini/platform/agents)|变化|按英文 Gemini platform 的 Agents overview 建立首次基线，固定英语。仅限智能体生命周期说明，撤回旧版具体型号断言。|`3d1d73dcc9f6554e8097cbe277d35099049361f6dd3137f82768b0d86a7590be`|
|[Microsoft Copilot Studio](https://learn.microsoft.com/en-us/microsoft-copilot-studio/)|变化|仅保留创建、评估和发布文档范围。租户授权、可用性和审计需独立验证。|`336123f709dabd2eeea2c960cf0ac8d4fff5f645e0ccc6a837ac684281bf670a`|
|[Qwen-Agent](https://raw.githubusercontent.com/QwenLM/Qwen-Agent/main/README.md)|相同|仅跟踪开源框架的工具调用和示例。示例不保证部署效果。|`0ead60624141403558623d9df178d48755fa101413e32cb4051771277661eab5`|
|[Coze](https://docs.coze.cn/what_is_coze)|相同|沿原扣子入口单独跟踪 TRAE 轻量版的项目协作。历史 Coze Coding 的预览和部署能力不再沿用。|`d4655dedcb4c71c5e7ff254d5fc08f840bdd588fb67d5736a10eb938093ce63a`|
|[Manus API / Agent](https://open.manus.ai/docs/v2/introduction)|变化|仅跟踪 API v2 的任务和接口说明。排除 v1 和执行结果保证。|`f683b8d2a505be2841c628c63f193e76ba6c17493e1a6fc73eb250ab848bec3e`|

[TRAE 合并公告](https://docs.trae.cn/ide_traework-to-traecode-data-migration) · [扣子更名说明](https://docs.coze.cn/what_is_coze) · [Google 英文入口](https://docs.cloud.google.com/gemini/platform/agents?hl=en) · [Codex 型号说明](https://developers.openai.com/codex/models/) · [Claude Code 模型配置](https://code.claude.com/docs/en/model-config)

## 复查方法与边界

- [主线运行制品](https://github.com/ChrisChen667788/antifomo/actions/runs/50583695398/artifacts/17348896355)的 ZIP SHA-256 为 `9945f15b465d328cbd630ac1877294acf6ab7a9da236c29586ca9c7a0b5be95c`。仓库内保留该制品的原始 JSON，包含复核前的描述、旧基线、待审标记及各页最终地址。复核结果以[来源注册表](../config/competitive-source-register.json)为准。
- 表中“较 12 月 14 日”取自[上次周检](https://github.com/ChrisChen667788/antifomo/actions/runs/49350684113)，8 个页面摘要不同。报告中的 10 项变化采用更早的登记基线。页面导航、模板和语言均可能改变摘要，无法据此判断功能升级。
- Google 本轮返回英文页面，摘要与固定英语入口的[两次独立抓取记录](https://github.com/ChrisChen667788/antifomo/issues/10#issuecomment-7880861905)一致。后续在监测地址中显式设置 `hl=en`，不采用上一轮意大利语页面的摘要。
- 保留原有机器标识以供追溯。历史表述、对比结论、下一步和风险项可查阅[上期记录](./competitive-source-review-2026-09-22.md)及本次原始 JSON。只接受表内明确列出的页面和适用范围，不追认其他主张。未通过第三方实测验证能力优劣。
- 运行 `npm run competitive:monitor:test` 校验报告和登记项。运行 `npm run competitive:monitor -- --output-dir output/competitive-monitor` 执行新一轮抓取。监测仍按周运行，采集失败、到期或内容变化均须再次复核。
