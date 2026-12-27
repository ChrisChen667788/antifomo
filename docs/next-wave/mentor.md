# 岗位经验复核与试用 · 4.40–4.48 离线预览

保持原生经验库默认可用。无需接入 MemOS，命令行不启动工作台或网络请求。请只使用有权限的匿名材料。所有示例均为合成数据，所有 JSON 输出默认写到标准输出。请在受控目录保存。

## 经验再用

```bash
P=backend/.venv311/bin/python
T=scripts/next_wave/mentor.py
D=$(mktemp -d)
"$P" "$T" example case > "$D/case.json"
"$P" "$T" case "$D/case.json"
```

1. **4.40** 首次预览只列人员、客户、报价和项目代号的标记区间，坐标基于 Unicode NFKC 规范化、去除不可见格式字符后的文本。对照本机原稿，人工核查四类，按需补 `aliases` 并重跑。格式规则与词表会漏检和误报。请不要将未核的项目名或人名写入行业与场景标签。
2. **4.41** 比较经验卡与当前案例的行业代号、规模、岗位。禁用情形优先阻断。输入须由同一空间的可信导出生成，不能从文件名推断授权。
3. **4.42** 失败回执放在 `failures`，指定原卡 `revision` 摘要、匿名记录代号 `record` 和原因 `reason`，取值为 failed、unsafe 或 no_longer_applies。失效或版本未关联均阻止复用，保留原卡与来源摘要供后续复核。
4. **4.43** 授权表用人员稳定代号，委托人或代岗人是作者均不能复核。每次执行重新检查岗位、授权时间、撤销状态和整份快照摘要。明确检查完毕后才可执行下列命令，将 DIGEST 替换为最新 `fingerprint`，本机输出遵循现有岗位 procedure 格式的遮蔽草稿。不会自动入库或外发。离线命令依赖最新授权快照，无法感知文件外的撤销或确认操作者真实身份。

```bash
"$P" "$T" case "$D/case.json" --confirm DIGEST --checked person customer quote project
```

## 训练与对照

- **4.44** 执行 `"$P" "$T" train`，按顺序追加已选卡号，例如 `"$P" "$T" train S1 S3`。六步覆盖商机、售前核证、承诺交付与服务。每两步撤去一条提示。错选返回原停止条件并保留已通过的步骤。练习使用公开的 R14 合成卡和 R15 问题，不可作独立盲测。
- **4.45** `plan` 使用 train 和 blind 分组、每题项目代号及其原项目代号。跨组同源、规范化同题或长度不少于 12 字的三字符片段 Dice 相似度达到 0.85 时阻止生成排程。未标明共同来源的深度改写仍可能漏掉。
- **4.46–4.47** 先排程，再按匿名参与者、题号和阶段填写观察记录。每人同一道题的 local、hybrid 和 optional 次序由种子打乱。对照只统计三臂齐备的组。按岗位及入职 0–29、30–89、90 天以上分层。成功需完成、无提示、无不安全行为且可停止。汇总 p95 毫秒和每次独立成功消耗，成本为同币种最小单位，分母为零时留空。缺失组及安全异常单列，任何结果均不自动启用外部记忆。需另行控制重复答题学习效应。

```bash
"$P" "$T" example trial > "$D/trial.json"
"$P" "$T" plan "$D/trial.json"
"$P" "$T" example outcomes > "$D/outcomes.json"
"$P" "$T" score "$D/trial.json" "$D/outcomes.json"
"$P" "$T" exit-drill
```

**4.48** 退出演练调用原生 `commercial_experience_rank.rank_experience`，在 `commercial_v4_memory_trial.Rehearsal` 模拟接收、索引、撤销、拒绝再次写入前后，用四岗位的 52 题重放本地排序。此次两轮输出相同。有目标卡的 40 题中首位命中 36 题，余下 12 题均未提供卡。第 29、40、43、46 题仍有澄清、未命中或误配。演练覆盖本地检索和模拟退出，尚未验证真实 MemOS 服务端删除、真实团队生产力和工作台全部写入流程。

独立回归可执行 `PYTHONPATH=backend:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_mentor.py -p no:cacheprovider`。不改业务库，回退时直接停用此命令。
