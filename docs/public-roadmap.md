# Anti-FOMO · 产品方向 / Roadmap

[3.0.0-rc.1 统一候选版](../PUBLISHING.md)在默认分支维护。下文中的 2.x 至 5.x 是历史里程碑和规划分组。版本发布状态以[重要更新](../CHANGELOG.md)为准。

[已交付的重要更新](../CHANGELOG.md) · [当前能力和证据口径](../docs/current-product-status.md) · [历史规划归档](../docs/public-roadmap.archive.md)

[第 801–1000 项 · 履约阶段、回款净额、责任转移和凭证核验](logic-wave/README.md)　V21–V24 已进入独立工作台，仍需提升跨项目数量推理、降低长尾延迟，并用获授权的真实提问和同岗任务验证效果。

[第 701–800 项 · 多意图检索、分项核算、组织纠偏与新人试用](semantic-wave/README.md)　V17、V18 独立候选，公开三轮合成对照和未验收边界。

[第 601–700 项 · 口语检索、项目术语、依据查证与岗位交接](retrieval-wave/README.md)　V15、V16 独立候选，含 120 道新增合成检索题的对照结果。

[第 501–600 项 · 需求变更、报价、验收与复盘](resolution-wave/README.md)　V13、V14 独立候选，使用合成项目验证。

[第 401–500 项 · 客户计划、售前验证、分批上线与经营预测](assurance-wave/README.md)　V11、V12 独立候选，使用合成项目验证。

## 商业工作台的下一阶段

[200 项候选版本与验证记录](next/README.md)从商业化团队的一笔业务出发。销售找回临期标包，售前能定位未核证据，经理可提前判断会签缺人，交付和服务能核对接班、责任与续约依据。

- [2.x 兼容迭代](next/v2.md)已进入本地实现和隔离验证。使用版本计划号，未单独发布。
- [3.x 招采和证据](next/v3.md)已在隔离库验证[来源映射](next/reference-preview.md)和[独立复核的回退及恢复](next/reference-switch.md)。现有部署先在副本验证兼容性，再安排切换。
- [4.x 本机推理与岗位经验](next/v4.md)和[5.x 组织协同与外部系统](next/v5.md)按跨版本契约变化规划。保留 LangGraph，本地能力独立运行，MemOS 可选。
- [中英条款核对](next/local.md)可不用模型。试验结果和启用条件单列，不以模型输出替代业务审批。

## 持续验收 · 界面与任务连续性

每轮验证复杂业务页能否独立完成任务。[本轮验收和复测入口](../docs/r32/README.md)

| 要验证的任务 | 下一步如何判断 |
| --- | --- |
| 手机上核对待批承诺、切换长标书 | 真机触控、系统最大辅助字号和软键盘下，当前条款、主操作、返回位置仍可达 |
| 用读屏软件完成跨页操作 | 在真实设备记录名称、状态、错误消息的朗读和回焦。区分系统焦点与实际发声 |
| 新人独立接单与交付 | 相同素材、权限、目标及起始状态，记录完成率、用时中位数、错误操作和二次学习成本 |

[外部产品对照与局限](../docs/r32/comparison.md)。脚本回放和官网预览无法替代付费环境同题试用。真人和设备证据与隔离测试分别记录。

**Next focus.** Validate touch, system text sizes, spoken feedback and the handoff between roles alongside each candidate release. Past planning documents reflect their original dates.
