# R32 补测 · 筛选清单，切到任务，再返回

2026-12-26 公开演示与本地隔离评审。判定标准是同一标签页切换后，搜索框保留原词，结果总数与切走前一致。只读比对界面状态，未验证具体记录 ID 或排序。

| 步骤 | Anti-FOMO 隔离库 | [Atomic CRM 官方公开演示](https://marmelab.com/atomic-crm-demo/) |
| --- | --- | --- |
| 缩小清单 | 商机档案输入「园区」，显示 1 条 | Companies 显示 `1-25 of 55`，Search 输入 `tech`，变为 `1-2 of 2` |
| 暂时转到任务 | 打开工作队列，显示 6 条 | 点 Dashboard，看见 Upcoming Tasks |
| 通过原导航返回 | 商机档案仍为「园区」与 1 条 | Companies 搜索仍为 `tech`，显示 `1-2 of 2` |

**结论**　两边均保留了搜索词与结果总数。这是清单切换的基本体验。Atomic 的任务位于仪表盘，工作台有独立队列。两边对象和样本不同，不能据此比较任务耗时、检索率、跨标签同步或刷新后的恢复效果。前一次试搜 `a` 未缩小 55 条范围，未用作有效筛选证据。演示公司由程序生成，复跑时应选能缩小范围的非空搜索词，命中数可能不同。

## 证据与范围

- 官方 [README 第 7 行](https://github.com/marmelab/atomic-crm/blob/7ebab3fdc99f6af907fe228bc5b0f28471747b18/README.md#L7)明确提供在线试用。[演示入口源码](https://github.com/marmelab/atomic-crm/blob/7ebab3fdc99f6af907fe228bc5b0f28471747b18/demo/App.tsx#L1-L14)使用 FakeRest 和内存存储，[公司样本生成器](https://github.com/marmelab/atomic-crm/blob/7ebab3fdc99f6af907fe228bc5b0f28471747b18/src/components/atomic-crm/providers/fakerest/dataGenerator/companies.ts#L1-L31)默认生成 55 家合成公司，[任务区组件](https://github.com/marmelab/atomic-crm/blob/7ebab3fdc99f6af907fe228bc5b0f28471747b18/src/components/atomic-crm/dashboard/TasksList.tsx#L8-L24)包含 Upcoming Tasks。源码链接锁定核查快照，未比对线上构建哈希。
- Atomic 实测使用全新无头 Chromium 上下文，1440 × 960。只放行同域只读 GET，禁用 Service Worker 和 WebSocket，阻断外部遥测图片。未登录、输入凭据、提交表单、保存视图或更改任务。只保留控件标签与汇总数字。
- Anti-FOMO 使用[前次隔离操作记录](./comparison.md)。[EspoCRM 演示](https://www.espocrm.com/demo/)在只读拦截条件下未见可用业务导航，SuiteCRM 演示入口要求登录，两者均止于入口，未作性能或功能判定。
