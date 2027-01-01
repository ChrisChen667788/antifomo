# Anti-FOMO · 当前能力 / Current product status

**3.0.0-rc.12 · 统一候选版**　[产品首页](../README.md) · [上版实机图集](media/rc11/gallery.md) · [本版核验](releases/3.0.0-rc.12.md)

[39 秒实机演示](media/logic-24/review.mp4) · [46 张操作原图](media/logic-24/gallery.md) · [独立工作台启动步骤](structured-wave/README.md#复现) · [检索耗时原始记录](logic-wave/timings.json)

销售、售前与交付可在隔离项目核对实际到账、交接责任和验收凭证。影片使用合成业务记录。最新候选的热态检索中位耗时 9.37 毫秒，P95 为 43.75 毫秒。数据仅适用于同机单进程的本地检索函数。

[V21–24 · 履约、回款、交接与核验](logic-wave/README.md)　隔离工作台 24.49.0-alpha.5，含 200 项研发目标。第三批独立合成题基线和候选同为 54/96，修订后重放 56/96。保留人工复核，未通过生产准入。

[V20.8–20.13 · 业务事件与履约核对](event-wave/README.md)　隔离候选。第五轮 96 道合成题的严格命中从 64 增至 71。进步集中于缺证据时的追问，交接仍为 23/32。另列 12 道工单首测与修订回放。

[V20.2–20.7 · 业务数量与交接判断](relation-wave/README.md)　隔离候选。最终独立合成题从 23/64 增至 31/64。预算与工时未超过旧版，交接少命中一题，保留人工复核。

[V20.1 · 数量关系与跨句判断](quantity-wave/README.md)　仅供隔离试用。历史 19 条回退已恢复，首次独立验收仍有三项未达标。[未见组合诊断](quantity-wave/contrast.md)披露跨业务对象和条件变更的不足。

[V20 · 结构化业务语义与数值核对](structured-wave/README.md)　隔离候选。列出多意图、过度澄清、非业务误报和跨项目检索的独立评测与修复后回放。

[V19 · 业务语义与可靠性](reliability-wave/README.md)　独立验证提问用途、分项核算、主动澄清和跨项目反馈。列出首次合成评测、同题回归及真人验收缺口。

[第 701–800 项 · 多意图检索、分项核算、组织纠偏与新人试用](semantic-wave/README.md)　V17、V18 独立候选，公开三轮合成对照和未验收边界。

[第 601–700 项 · 口语检索、项目术语、依据查证与岗位交接](retrieval-wave/README.md)　V15、V16 独立候选，含 120 道新增合成检索题的对照结果。

[第 501–600 项 · 需求变更、报价、验收与复盘](resolution-wave/README.md)　V13、V14 独立候选，使用合成项目验证。

[第 401–500 项 · 客户计划、售前验证、分批上线与经营预测](assurance-wave/README.md)　V11、V12 独立候选，使用合成项目验证。

[第 301–400 项 · 订阅雷达、竞标策略、客户成功与项目行动台](operations-wave/README.md)

[第 201–300 项 · 商机、应标、履约与经验库候选](field-wave/README.md)

经典流程、工作台和原来的预览功能都在同一套前后端运行。独立候选操作台需要[另行启动](native-wave/profiles.md)。[升级和版本关系](../PUBLISHING.md) · [合并验证](releases/3.0.0-rc.1.md)

[经营协同第 160–200 项与验收边界](enterprise-wave/final.md) · [经营协同第 110–159 项与候选用法](enterprise-wave/README.md) · [上一轮工作台集成与逐项验收](native-wave/README.md) · [30 个岗位场景](next-wave/hub.md) · [版本规划与实际进度](next-wave/README.md) · [测试及限制](next-wave/verification.md) · [按场景选择工具](next-wave/tools.md)

| 使用者 | 可以验证的工作 | 操作与限制 |
| --- | --- | --- |
| 销售 | 公开采购、情报筛选、首访和决策链跟进 | [法国采购实查](acceptance/ted.md) · [工作台图册](media/field-notes/README.md) |
| 售前与标务 | 标包范围、条款定位、证明复核、长卷交接 | [逐页复核与授权](next/v3-volumes.md) · [历史迁移限制](acceptance/history.md) |
| 交付与服务 | 承诺对照、客户签收、值班时钟、整改复验 | [交付和续约](next/service.md) · [历代界面](media/workbench-2.304/README.md) |
| 管理员与财务 | 按空间授权、只读 CRM 对账和合成收款核算 | [实测与限制](next/v5-assurance.md) · [团队启动](r5/team-quickstart.md) |

公开来源可用性取决于接入许可与部署环境。除标明来源的公开公告外，业务样本采用合成数据。没有证据证明覆盖所有招投标平台、替代法务审核或提高特定客户的赢单率。团队签发和外部发送分开核实。

[历史状态与评审](../docs/current-product-status.archive.md) · [下一步](../docs/public-roadmap.md)

## Evidence legend

| Label | Meaning |
| --- | --- |
| `local_implementation` | Code exists in this checkout and has a reproducible test or inspection path. |
| `demo` | A local route, fixture, screenshot, animation, or preview demonstrates a path. |
| `design_preview` | A synthetic interactive UI illustrates a target workflow; planned backend behavior and business acceptance remain separate. |
| `synthetic_benchmark` | A fixed or generated dataset/benchmark result; it is not a customer or production metric. |
| `vendor_claim` | A product/vendor page or investor communication claim. |
| `human_acceptance` | An attributable reviewer accepted a specific version and artifact. |
| `customer_acceptance` | A named customer accepted a scoped pilot or production artifact. |
| `production` | A deployed system with an agreed operational boundary and measured service evidence. |

Marketing pages must name the highest applicable label beside every metric or outcome claim.
