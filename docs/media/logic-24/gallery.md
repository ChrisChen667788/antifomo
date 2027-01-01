# 证据够不够，下一步找谁？ · Anti-FOMO in action

[中文首页](../../../README.md) · [English](../../../README.en.md) · [测评与限制 / Evaluation](../../logic-wave/README.md) · [原文件校验 / Checksums](SHA256SUMS)

**隔离工作台 `24.49.0-alpha.5`** · 2027-01-01 · 合成团队与合同。这里展示的是单独启动的 `/console`。日常 `/commercial` 仍为 `3.0.0-rc.12`。

[![签收了 80 台，凭证只支持 78 台通过验收。点击查看 39 秒短片。 / Open the 39-second walkthrough.](poster.png)](review.mp4)

[完整短片 · 39 s](review.mp4)　[验收 · 12 s](acceptance.mp4)　[回款 · 10 s](payment.mp4)　[交接 · 11 s](handoff.mp4)　[验证数据 · 6 s](scores.mp4)

全片无声，前 33 秒来自真实 Chromium 元素截图序列。左侧数字、字幕、点击提示和末尾数据页是剪辑说明，画面停留按阅读需要编排。**不能用影片时长估算操作效率。** 下列 6 张组件截图和 40 张视口截图均保留采集时的图像，未叠加说明。

The silent film uses real browser frames from a separate candidate console with synthetic inputs. Captions, click cues, graphics and holds are editorial. The final six seconds compare historical replay with the first attempt on fresh cases. The original captures below show exactly what the interface returned.

## 01　签收单到手，能报全部验收吗？ · Acceptance

订单 80 台，客户签收 80 台。交付先核对验收报告和复验记录，排除仍在返修的设备。用 A1、A2 代号录入两笔已核实的数量，确认同一对象、时段、环节和单位，才开始复算。

[![从验收凭证核对到差额复算 / Replay acceptance checks](acceptance.gif)](acceptance.mp4)

| 谁来查 · Owner | 看到什么 · Evidence | 下一步 · Next action |
| --- | --- | --- |
| 交付负责人 | [签收齐全，验收数待核实](received.png) | 向客户索取验收记录。Receipt alone does not establish acceptance. |
| 复核人 | [两份凭证合计 75 + 3 = 78](verified.png) | 对照目标 80，查余下 2 台。本页试算不会提交或保存。Check two outstanding units. |

## 02　第二笔回款还在等确认 · Collections

销售问应收 8,000 元是否达标。已知首笔 6,000 元，另一笔金额未知。工作台请销售补充金额或扣减明细。此时直接报“差 2,000 元”会把未知当成零。

[![输入两笔回款信息，展开判断依据 / Review an unconfirmed payment](payment.gif)](payment.mp4)

[查看银行流水核对提示 · Original panel](bank.png) · A pending transfer has no confirmed value. Verify the bank record before reporting a shortfall. The example has no connection to a bank.

## 03　交接会上，一句话分出三件事 · Handoff

“售前等原厂开通账号，销售跟进合同外的免费培训，交付负责返工。交接有哪些任务？”

[![核对两项，切换只看未核对，再回到全部 / Review tasks by role](handoff.gif)](handoff.mp4)

[按原话分出三个岗位](owners.png) → [只看剩下的交付复验](remaining.png) → [恢复全部，保留两项阅读标记](team.png)

Presales follows up on access, sales checks the training request against the contract, and delivery defines the retest. The checkboxes track reading progress only. They cannot assign work or close a ticket.

## 20 组桌面与窄屏对照 · Browser pairs

每行是一项独立检查。点击两侧链接查看完整视口。浅色为 Chromium 1360 × 900，深色为 WebKit 320 × 900 触摸模拟。窄屏长输入框可能只显示部分题面。数字来自合成题或手工复算，界面有时只显示判断方向。与视频不同的题目请勿串成同一笔交易。

Each row is a separate test. The narrow viewport simulates touch on desktop WebKit. No physical phone, Safari or human operator study is implied. Some totals below are worked examples from the prompts. The UI may show only the direction of a difference.

### 履约与复验 · Delivery

| 核对点 · Check | 题面与操作 · Scenario | 桌面 | 窄屏 |
| --- | --- | --- | --- |
| 发出 · Dispatched | 约定 80，出库 80。只能确认发货持平。 | [Chromium](chromium-dispatch.png) | [WebKit](webkit-dispatch.png) |
| 送达 · Arrived | 同一订单送达 78，交付要追查运输差异。 | [Chromium](chromium-arrival.png) | [WebKit](webkit-arrival.png) |
| 签收 · Signed for | 客户签收 72，对照订单 80，短缺 8 台。 | [Chromium](chromium-signature.png) | [WebKit](webkit-signature.png) |
| 验收 · Acceptance | 缺少验收数量。高亮标出核对的环节，旁边仍是待核实。 | [Chromium](chromium-acceptance-missing.png) | [WebKit](webkit-acceptance-missing.png) |
| 临时复算 · Local recount | 另做独立练习。手填 A81、A82 合计 78，与目标差 2。修改一项会清空旧结论。 | [Chromium](chromium-local-proof.png) | [WebKit](webkit-local-proof.png) |

![同一订单送达 78，交付要追查运输差异。](chromium-arrival.png)

### 回款与预算 · Money

| 核对点 · Check | 题面与操作 · Scenario | 桌面 | 窄屏 |
| --- | --- | --- | --- |
| 退款 · Refund | 应收 85,000。两笔 52,000 和 33,000，再退 3,000，净收 82,000。 | [Chromium](chromium-receipt.png) | [WebKit](webkit-receipt.png) |
| 到账待确认 · Unconfirmed | 第二笔未知，先补证再比较。 | [Chromium](chromium-unsettled.png) | [WebKit](webkit-unsettled.png) |
| 金额归属 · Amount roles | “应收三万”和“回笼 30,000”各指什么？本地辅助识别后还要复核。 | [Chromium](chromium-assisted.png) | [WebKit](webkit-assisted.png) |
| 预算下调 · Revised budget | 300 元下调 10% 后，分期支付的 200 和 70 刚好用完新预算。 | [Chromium](chromium-math.png) | [WebKit](webkit-math.png) |
| 计费周期 · Quarterly billing | 九个月付三期，每期 1,200，合计与 3,600 的预算持平。 | [Chromium](chromium-billing.png) | [WebKit](webkit-billing.png) |
| 补充条件 · Unposted fee | 上一题补一句“另有服务费还没入账”，结论改为待确认。 | [Chromium](chromium-billing-open.png) | [WebKit](webkit-billing-open.png) |
| 尾款未结 · Open balance | 已付和预算各八万，仍有尾款。暂不判断持平，验收返工仍需跟进。 | [Chromium](chromium-pending.png) | [WebKit](webkit-pending.png) |
| 阶段互抵 · Offsets | 单独练习。两期各批 100.10，实付 100 和 100.20。合计持平，两期各差一角。 | [Chromium](chromium-ledger.png) | [WebKit](webkit-ledger.png) |

![应收 85,000。两笔 52,000 和 33,000，再退 3,000，净收 82,000。](chromium-receipt.png)

### 交接与条件变化 · Decisions

| 核对点 · Check | 题面与操作 · Scenario | 桌面 | 窄屏 |
| --- | --- | --- | --- |
| 复合问题 · Three issues | 验收被打回、账号还没给、免费加接口。三项都识别，只有一项有可参考的复盘。 | [Chromium](chromium-multi.png) | [WebKit](webkit-multi.png) |
| 逐句依据 · Source clauses | 逐段回读返工、外部依赖、范围蔓延。第三段的辅助标签仍需人工确认。 | [Chromium](chromium-events.png) | [WebKit](webkit-events.png) |
| 待认领 · Unclaimed tasks | 这组没有明确负责人。勾选两项后回到全部，三个事项仍待认领。 | [Chromium](chromium-handoff.png) | [WebKit](webkit-handoff.png) |
| 撤回增项 · Withdrawn | 客户撤回了新功能要求。返工修正交班表的问题仍在。 | [Chromium](chromium-withdrawn.png) | [WebKit](webkit-withdrawn.png) |
| 额外工作 · Scope risk | 预算十万、实际十万，额外免费给两家店开权限仍要查授权。 | [Chromium](chromium-balance.png) | [WebKit](webkit-balance.png) |
| 界面问题 · Field settings | “返工字段在哪里改颜色”按界面问题处理，避免套用返工经验。 | [Chromium](chromium-field.png) | [WebKit](webkit-field.png) |
| 先问清楚 · Clarify | 只说“这事卡着了”时，先问还在等哪一方交付什么。 | [Chromium](chromium-clarify.png) | [WebKit](webkit-clarify.png) |

![验收被打回、账号还没给、免费加接口。三项都识别，只有一项有可参考的复盘。](chromium-multi.png)

## 复查与再制作 · Reproduce

[实测报告](../../logic-wave/README.md) · [40 张截图对应的检查记录](screens.json) · [双引擎脚本](../../../scripts/next_wave/enterprise_semantic_browser.mjs) · [操作帧采集](../../../scripts/next_wave/capture_release.mjs) · [影片合成](../../../scripts/next_wave/render_release.mjs)

在仓库根目录使用已有的 Python 3.11 测试环境、Node 22、Playwright Chromium 和带 libx264 的 FFmpeg。脚本仅在回环地址建立临时测试项目。可用 `R26_PLAYWRIGHT` 指定 Playwright 模块路径，`AF_ENTERPRISE_PYTHON` 指定解释器。操作系统字体、浏览器和编码器版本会影响重新生成的字节。截图核对与代码回归范围见实测报告。

```bash
set -e
OUT=$(mktemp -d)
node scripts/next_wave/capture_release.mjs "$OUT/raw"
node scripts/next_wave/render_release.mjs "$OUT/raw" "$OUT/video"
(cd docs/media/logic-24 && shasum -a 256 -c SHA256SUMS)
```
