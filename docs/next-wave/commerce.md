# 报价到收款的分工核对

从仓库根目录运行。工具读取授权材料并输出差异，不能签发、授权、改合同、入账或关账。

```sh
PY=backend/.venv311/bin/python
CLI=scripts/next_wave/run.py
"$PY" "$CLI" commerce demo quote
"$PY" "$CLI" commerce demo cash
"$PY" "$CLI" commerce example quote
"$PY" "$CLI" commerce example cash
```

- 报价文件形状见 example quote。用 quote FILE 同时比较 before、after 和现行及候选权限规则。按 SKU 单独检查折扣和毛利，用整数最小币种单位、万分比和交叉相乘避免浮点误差。付款周期归财务，越界服务项归配置的人员。新增和消失的会签项只作模拟。识别数量、交期与金额变化。样例增加 80 分，确认 50% 后上限 80 分，已开 40 分，本次申请 41 分会被标记。规则来自输入，不涉及法定税务或会计处理。
- 使用 cash REVIEW PLAN STATEMENT [FX [BANK_ORIGINAL [FX_ORIGINAL]]]。后三项可用短横线占位。后三类证据和计划、银行流水格式沿用[只读结算](settlement.md)。REVIEW 按 example cash 提供不同的操作人与复核人 UUID、已核行号和期间期初待收款。身份来自本地输入，无法核验操作者身份，不能代替原应用的权限检查。
- 每个组织及账户内按项目、合同、阶段、币种分别计算预计余额。两笔同币到账分别计入，冲正重新加回，列明对应行。样例 100.00 USD 余额入账 100.00 USD，随后冲正 25.00 USD，预计未清 25.00 USD。换汇沿用原始凭据摘要、分子和分母、生效时间、费用。未核行独立列出，流水重复、超额冲正、跨期等异常阻止余额展示。未提供原件时只核对导出间的一致性。
- 一次接收一个组织账户和期间，最多一份汇兑原件。多期间、跨期退费、线上交接和真实银行接入仍需另验。结果可能包含内部报价、复核人员标识及金额，请在授权范围内使用。
