# 本地推理资源与建议复核

在仓库根目录用后端 Python 运行 `scripts/next_wave/run.py inference`。默认以原生规则完成任务。只有 probe、compare 和 batch 会访问本机 127.0.0.1:11434，且只能选已安装的 qwen3.5:0.8b。不会下载权重，不启动模型服务。取消模型后可直接使用 baseline、slices 和 claims。

## 评测

```bash
PY=backend/.venv311/bin/python
TOOLS=scripts/next_wave/run.py
"$PY" "$TOOLS" inference baseline
"$PY" "$TOOLS" inference probe
"$PY" "$TOOLS" inference compare
```

使用应用自带的八条销售、售前、交付、服务题和原始评分器。预检 GGUF、模型摘要、上下文、预计内存和可用内存。比较仅向本机服务发送固定题目。answered 为返回可验证分类的题数，exact 为与标准答案完全一致的题数，unavailable 单列整批超时或结构校验失败。critical_misses 只在有有效输出的题目上计算，未得到有效输出时不能解读为没有遗漏。耗时为整批墙钟时间。当前适配器不能从不合规格式中区分主动拒答与格式错误。

本机一次对照得到原生 7/8，约 1 ms。模型整批用时 15,466 ms，响应结构无效，可用题为 0/8。硬件正并行回归，不能据此推断独占设备的表现或不同模型间的差距。

## 材料与建议

- slices FILE 读取 JSON，例如 `{"chapters":["招标范围","服务要求"],"capacity":4096,"limit":2,"seconds_per_slice":6}`。按实际提示词开销、UTF-8 长度上界、每批至多 24 段切分。超长章节与超出批次上限分开列出。时长取输入假设，未调用模型。
- claims FILE 需要与[引用预检](references.md)相同的 projects，另加 items 数组。每行含 address、start、end、amount_minor（整数分）和 currency（CNY、GBP、USD 或 EUR）。只接受原文中完整的 `CNY 123.45` 等金额。本地核对正文、范围和撤回状态，匹配仍需由原应用重新鉴权及人工确认。暂不处理汇率、否定句语义或其他自由文本建议。

## 并发演练

```bash
"$PY" "$TOOLS" inference init trial.sqlite
"$PY" "$TOOLS" inference interactive trial.sqlite --job 00000000-0000-4000-9000-000000000001
"$PY" "$TOOLS" inference batch trial.sqlite --job 00000000-0000-4000-9000-000000000002
"$PY" "$TOOLS" inference status trial.sqlite
```

使用单独新建的试验库。每个任务使用独立 UUID，同一 ID 仅可重放同类结果。进程退出后 150 秒租约过期，由新任务接管，旧进程不可覆盖结果。两席中至多一席给重任务，交互席使用本地规则。持久化仅限 ID、模型摘要、状态、时长、字节上界和得分。未计量硬件耗电、真实 token 和成本。

试验配置只有八题完全匹配才接受该摘要。升级不满足条件会退回先前摘要或原生配置，status 显示 can_rollback 时可执行 rollback trial.sqlite。该操作只影响试验库记录，不改变工作台、模型文件或系统服务。尚需验证真实模型包升级、线上问答资源竞争、项目动作幂等和动作审批。不能将队列测试视为生产吞吐或自动签发授权。
