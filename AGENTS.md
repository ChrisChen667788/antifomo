# Anti-FOMO development constraints

> **2026-11-19 · 商业工作台 R6**　销售、售前、交付和服务使用登录后的 `/commercial`。2.22–2.26 的十五项任务、隔离演练和未签收条件见[逐版记录](docs/r6/README.md)与[历史遗留清单](docs/r6/historical-backlog.md)。R5 的设计与 2.21 源码交接见[归档](docs/r5/README.md)。

- 历史 R4 设计以 `docs/r4/README.md`、`docs/r4/architecture-and-iteration-plan.md` 和 `docs/r4/legacy-capability-contract.md` 为准。优先保留六张行动卡、新人拜访和投标策略，R3 文档作为历史实现证据保留。`/commercial/preview/r4` 是合成设计原型，不能据此将 R4 后端工作包标为完成；当时工程状态见 `docs/r4/development-progress.json`。

- 用户于 2026-10-30 明确要求：后续每个版本遇到微信公众号相关测试时，先跳过整块，避免争夺鼠标控制权。除非用户撤销此要求，不运行微信/公众号/桌面采集器测试，也不启动微信桌面代理。
- 本分支统一回归入口为 `npm run check:commercial`。复核 R5 时使用 `COMMERCIAL_CHECK_OUTPUT=docs/r5/2.12-2.21-non-wechat.json` 指定回执位置，默认路径为历史 R3 回执。不要以历史 `npm run check` 替代它；排除项应标为 deferred，不得计为通过。
- 端到端检查使用独立测试数据库、合成账号和 headless 浏览器，不使用用户正在操作的浏览器配置或鼠标。后端保持 `WECHAT_AGENT_AUTO_START=false`。
- 开发里程碑、合成测试、真实团队人工验收、真实 MemOS/Memmy 效果和远端发布分别记录。不要用包版本号或成功调用替代验收证据。保留已有数据库与用户工作。
