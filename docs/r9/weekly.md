# 2.56 周会协调

销售发起的技术角色核实任务需要售前接手。如果原任务被退回，负责人可在「产品与商机复盘 → 周会协调」看到它属于哪一笔商机。点击项目行动可查看原任务。在会上写入接手人、跟进日期和下一步后，售前从项目行动看到同一条决议，完成后经理可以回看办理状态。

## 日常使用

- 2.56.1 按已逾期、已退回、待指派、近期已协调显示，组内优先列出期限较早的行动。同一条行动只列一次。已退回且未指派的行动显示「已退回」。已到当天但尚未过日的行动按北京时间计算。经理可看到最近七个自然日内协调过、后来已完成的行动。
- 2.56.2 空间负责人选定协调事项，选择一位可办理的成员，填写跟进日期及具体决议。新日期当天 18:00（北京时间）作为办理期限。同一事务将原任务设为待办、加入 Focus、写入负责人、期限与决议事件。接手人通过项目行动看到最新周会决议，可以完成或说明原因退回。
- 每次打开和重新取得窗口焦点时重新检查可见记录。权限变化后收回原文与草稿。提交前检查来源可读性、修订号和空间状态，接手人也必须有该任务的办理权限。周会决议随已有项目行动事件进入获准成员的归档。
- 当前队列处理项目行动。工单、POC、招标评分和风险使用各自的状态流转。需要跨岗跟进时可使用产生项目行动的上游入口，例如 2.48 的更正落实或 2.50 的角色核实。

## 工程接口

| 用途 | 路径 | 数据 |
|---|---|---|
| 读取经理队列 | GET /api/commercial/spaces/{sid}/portfolio/weekly | 返回北京时间业务日、当前可见总数、动作明细及可选办理人。默认每页 25 项，支持 offset / limit。 |
| 落实周会决议 | POST /api/commercial/spaces/{sid}/portfolio/weekly/{aid} | assignee_id、follow_up_on、reason、expected_revision、idempotency_key。返回原任务的新修订。 |
| 接手办理 | GET /api/commercial/opportunities/{oid}/assignments，PATCH /api/commercial/assignments/{aid} | 从原项目行动读取 weekly_decision，沿用已有权限完成或退回。 |

实现见 [经理接口](../../backend/app/api/commercial_r9_weekly.py)、[周会界面](../../src/components/commercial/portfolio-panel.tsx)及[跨岗位浏览器演练](../../scripts/r9_weekly_browser.mjs)。
