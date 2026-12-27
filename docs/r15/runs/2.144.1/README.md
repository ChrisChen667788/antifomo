# 2.144.1 受理、履约依据与交接核对

[受理记录](intake.json)与[交接记录](handover.json)使用隔离临时库、合成工单及上传的合成回执。服务、交付、售前均使用独立测试账号，未触达真实客户。

| 情形 | 结果 |
| --- | --- |
| 同版签收件、回退演练、值守方案和维护批复 | 指派服务人员后由本人读回对应修订，第一次接班成功。重复请求复用结果，再次发新请求返回 409。受理事件不变 |
| 无登记合同或手抄条款 | 均允许受理，正式时限为空。可退回指定补证人，关联登记合同后恢复正式时限 |
| 同名合同来自另一客户 | 返回 404，不回传条款与时限。去掉外部合同后受理成功 |
| 客户已签，回退被禁且窗口过期 | 重读仍待接管，列 2 项缺口，临时值守人为前任并显示升级对象 |

窗口批复在授权的项目来源归档，当前仅核对格式化的独立行。第一行为“合同 支持协议甲 同意维护 2026-12-12 09:00 至 2026-12-12 18:00”，第二行为“允许回退”或“禁止回退”。使用北京时间。归档人仍须核对原件和授权主体。

后端 test_commercial_r11_delivery、test_commercial_service_shift、test_commercial_service_cases、test_r6_service_delivery、test_r7_fulfillment 共 18 项通过。前端 service-shift、service-case-events、service-queue、workbench-service、r11-delivery 共 19 项通过。定向 ESLint 和 TypeScript 通过。
