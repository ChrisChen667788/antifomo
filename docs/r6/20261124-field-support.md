# 2.23 字段引用与补证对照 · 2026-11-24

售前问“终验单由谁签署”，遇到预填签署人或未签章记录时，需要继续索要原件。交付问设备额定功率，耗电量的单位无法回答问题。此次增加可手选的字段证据校验。在新的封存测试中，它纠正了三个无据引用，同时漏掉了一个确有电子签名的字段。默认自动检索继续使用现有排序。

## 工作台如何使用

1. 登录商业工作台，打开「质量与成本」，选择已经登记并冻结来源的任务。
2. 在「对照模块」中手选「字段证据校验（试验），与当前检索对比」，保留双方相同的引用上限，点击「生成盲评对照」。默认选中的仍是「检索排序」。工作区负责人可以单独暂停字段校验。
3. 评审人先读匿名的 A/B 引文，核对来源修订、页码与原文位置。点击「查看原文位置」即可打开该修订位置的前后文，没有页码的正文也可以按字符定位。两种方法均可返回「待补证」。正式字段签认继续由有权限的经办人办理，候选结果不产生签认记录。[盲评界面](../../src/components/commercial/quality-panel.tsx) · [字段签认流程](2.23-field-checks.md)

服务端的 `field_checked` 候选方法在可显示的前 350 字里检查部分具名签署、批次或量纲条件，并处理采购价格问法和跨行服务形式。当前自动检索与原文答复仍沿用原规则，二者不经过此筛选。对照沿用冻结样本、匿名顺序、版本、权限、独立评分和幂等回放。每一臂最多返回两个片段，本次未使用模型或付费接口。[检索与对照](../../backend/app/services/commercial_quality.py) · [字段校验](../../backend/app/services/commercial_citation_support.py)

## 四组独立计数

数字依次为正确原文引用数 / 可答数、正确补证数 / 无据数。材料按既定指纹核验。所有引用都逐字对回原文区间。题标仅用于事后评分。前 63 题在开发中可见，新的 10 题由另一名编写者在规则冻结前独立封存，首次测试后未用于修改规则。[73 题双臂回执](20261124-field-support-comparison.json) · [封存材料及金标](../../backend/tests/fixtures/commercial_procurement/field-check-signature-holdout.json)

| 题组 | 当前检索，可答 | 候选，可答 | 当前检索，无据 | 候选，无据 |
|---|---:|---:|---:|---:|
| 4 份正式原件的 5 份正文面板，35 题 | 26/27 | 27/27 | 8/8 | 8/8 |
| 同原件补充问法，20 题 | 12/15 | 15/15 | 3/5 | 5/5 |
| 上一轮独立编写、现已可见的两份合成材料，8 题 | 5/5 | 5/5 | 0/3 | 3/3 |
| 本次新封存的三份合成材料，10 题 | 5/5 | 4/5 | 0/5 | 3/5 |

封存题中，新增的三次正确补证分别是第二批待签章（H1-2）、材料只列流量和电压时询问功率（H1-4）、批准栏留空时询问实际签字人（H3-1）。其余三道候选错误保留在回执中。

| 题号 | 实际错误 | 在业务中如何处理 |
|---|---|---|
| H1-1 | 原文记载第一批由许翎用个人证书签署。当前检索命中，候选返回待补证。 | 复核人可以返回该批终验记录核实姓名与证书动作。 |
| H2-3 | 双方都把预算行“除湿设备 / 38.4”引作最终成交金额。采购仍在公告阶段。 | 要求成交公告或正式合同，把预算额与合同额分开登记。 |
| H3-3 | 双方均返回引用。候选引用“未测固有频率”和另一行灵敏度，未给出频率测值。 | 查频率原始测量记录。即便“未测”一句相关，也无法给出数值。 |

新面板样本量为 10，量化的是原文命中与有无引用，未测真实人员的判断质量或办理速度。候选保留在对照入口。下一轮先独立标注阶段限定金额、字段未测与多批次签署材料。只有新增材料上同时改善错引且保留有据召回，才有依据讨论默认切换。

## 工程复测

从仓库根目录执行。有权使用正式原件时提供本机清单，可运行全部 73 题。仅有仓库源码也能重跑两组合成材料的 18 题。回执只含题号、结果、引文坐标、校验摘要等信息。

```sh
backend/.venv311/bin/python scripts/r6_field_support_comparison.py --receipt /tmp/field-support-synthetic.json
backend/.venv311/bin/python scripts/r6_field_support_comparison.py --manifest "$AUTHORIZED_MANIFEST" --receipt /tmp/field-support-all.json
DATABASE_URL=sqlite:// WECHAT_AGENT_AUTO_START=false backend/.venv311/bin/python -m pytest -q backend/tests/test_commercial_quality.py backend/tests/test_commercial_quality_citations.py backend/tests/test_commercial_field_checks.py backend/tests/test_commercial_notice_fields.py
node_modules/.bin/vitest run src/components/commercial/quality-panel.test.tsx src/components/commercial/quality-citation-review.test.tsx
node_modules/.bin/tsc --noEmit --incremental false
```

专项实跑通过 19 个后端用例、3 个界面用例与 TypeScript 检查。界面用例检查原有默认、显式选择、发送到服务端的双臂方法名。登录 HTTP 用例检查显式回放和评分前的匿名臂。微信公众号相关路径未纳入本轮。

对两臂分别同切换入口前的冻结源码核对了 73 个完整输出（含文本、引文、页码及提示。剔除运行耗时），逐题相等。按题序对输出列表作 UTF-8 JSON 紧凑编码，键排序，SHA-256 如下。当前检索为 `2ba79e175bae91a1b95ce95f52d8a186b45d0d4573adc7e6f19da36862dafc28`，候选为 `9c0cebc707a57aa8e7346625343088fac152a0d3d07a3d3f93d3efc71286e6bf`。冻结的源码及封存题摘要见机器回执。[复测脚本](../../scripts/r6_field_support_comparison.py)
