# 用八道岗位问题验证 MemOS 的技能召回

**建议进入限域对照试用。** MemOS 本地插件能保存带步骤、禁区和来源的技能，重开后仍能召回，可以为新人减少整理长篇经验材料的工作。本次能直接证明的是保存、候选检索与撤回行为。与 Anti-FOMO 自带的词项召回相比，这八道题还不足以证明新人能更快完成工作或显著减少错引。

## 实际调用的组件

2026 年 12 月 11 日核对了上游 GitHub 主分支和本机源码，均为提交 `3a16e5fe3048a209f722806f4123fa2e533588fd`。本次在独立目录使用上游 `@memtensor/memos-local-plugin` 2.0.16-beta.1 的真实数据库迁移、技能仓库、查询编译和 Tier-1 候选检索。在 Node 22.22.2、better-sqlite3 13.0.3、SQLite 3.53.4 中，用临时数据库执行中文关键词与模式匹配。输入是事先编写的合成技能和固定问法。上游能够接入的嵌入、最终融合排序、注入判断、技能归纳以及模型生成均未在此探针中运行。此组件与 Anti-FOMO 已有的 MemOS `/product` HTTP 适配器各有独立接口。[上游 Tier-1 源码](https://github.com/MemTensor/MemOS/blob/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/retrieval/tier1-skill.ts) · [上游技能仓库源码](https://github.com/MemTensor/MemOS/blob/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/storage/repos/skills.ts)

## 同题比较

四项目标技能分别处理销售首访的预算责任人、售前投标的技术偏离表、交付的验收口径、服务的维护窗口。再加入政策申报、产品反馈、伙伴授权与财务回款四项干扰技能。两边使用相同名字、步骤、禁区和八条问题，先记下期望技能，然后读取首位和前三。Anti-FOMO 使用实际 `CommercialMemoryService.recall`，八条程序性经验经本机测试空间的提议及审批流程入库；来源授权采用既有测试夹具。相同词项分数由系统生成的记录 ID 打破并列，所以另做 12 次独立重建。12 次重复使用相同题面。[固定题本](role-skill-cases.json)

| 测量 | Anti-FOMO 本地召回 | MemOS 上游 Tier-1 候选 |
|---|---|---|
| 同词询问，首位 | 每次均为 4/4 | 4/4 |
| 对应岗位的口语询问，首位 | 1/4 或 2/4 | 2/4 |
| 全部八题，首位 | 9 次为 5/8，3 次为 6/8 | 6/8 |
| 全部八题，前三 | 3 次为 5/8，9 次为 6/8 | 6/8 |
| 无关问题“古代乐器箜篌” | 无候选 | 无候选 |

销售问“哪位同事决定这笔支出，第一次见面要找谁”时，两边首位均误指向产品反馈。售前问“招标要求和我们的回复不相符，附件怎么查”时，两边均未找到“技术偏离表”。这两项可用作后续对照的固定失败用例。上游交付口语题把正确技能排在首位，服务口语题亦排第一。建议继续用未见过的采购表达、差异更大的行动步骤和更多干扰项，比较纠正分钟、引用来源与放弃率。[上游逐题返回](upstream-skill-probe.json) · [本地逐题与 12 次重建](local-skill-reference.json)

## 两个边界决定接入形态

- **技能发布。** 新建一条“候选示例草稿”，Tier-1 如实返回了状态为 `candidate` 的技能。Anti-FOMO 相同语料上的未批准记录没有出现。应用需要按现行权限、批准修订、适用范围、来源可见性和有效期重新筛选，再展示给业务人员；仅凭上游进入候选不足以允许对客使用。
- **撤回和隔离。** 归档交付技能后，重新打开 SQLite 再搜索，已经没有该技能；按 ID 检查仍有一行归档正文。对本次创建的目标 ID 删除、关闭并重新打开后，按 ID 及搜索皆无结果，另一项售前技能仍可召回。第二个单独临时库也没有项目 A 的记录。实验使用物理分开的库；同库租户权限、向量库、备份和日志须各自验证。已有全栈 HTTP 历史回放还发现，上游一次成功删除后 Qdrant 残留，登记 ID 的图与向量读回仍应保留。[历史 HTTP 与双存储回执](../../r6/20261124-memos-product.md)

## 如何复验

准备一份提交为 `3a16e5fe3048a209f722806f4123fa2e533588fd` 的上游仓库。以下命令从 Anti-FOMO 根目录执行，`MEMOS_CHECKOUT` 指向该上游仓库；`probe_dir` 为新建的临时目录。依赖安装只使用该目录，测试的临时技能库会自动清理。运行时不需要云账号或业务数据库。

```sh
probe_dir=$(mktemp -d)
git -C "$MEMOS_CHECKOUT" archive 3a16e5fe3048a209f722806f4123fa2e533588fd apps/memos-local-plugin | tar -x -C "$probe_dir"
printf '%s\n' '{"name":"antifomo-isolated-memos-probe","version":"1.0.0","private":true,"type":"module"}' > "$probe_dir/package.json"
npm install --prefix "$probe_dir" --no-audit --no-fund better-sqlite3@13.0.3 tsx@4.23.15 uuid@10.0.0 yaml@2.9.1
"$probe_dir/node_modules/.bin/tsx" scripts/r13_memos_skill_probe.mjs "$probe_dir/apps/memos-local-plugin" /tmp/upstream-skill-probe.json
backend/.venv311/bin/python scripts/r13_local_skill_reference.py /tmp/local-skill-reference.json
```

[上游试验脚本](../../../scripts/r13_memos_skill_probe.mjs) · [本地对照脚本](../../../scripts/r13_local_skill_reference.py)

## Python 自托管接口能否继续沿用

同一固定提交的 Python 包版本为 2.0.36。将 Anti-FOMO 当前适配器生成的三种请求送入上游原版 Pydantic 模型，对照路由声明逐项验收。同步写入的 7 个字段、查询的 4 个字段、定向删除的 2 个字段，往返序列化后均保留原值。非法异步模式、零条查询上限及冲突的会话别名均触发上游校验错误。另一项目发起查询时，适配器在发送前拒绝。[逐项契约回执](latest-product-contract.json)

本次响应是用上游响应模型构造的合成样例；HTTP 请求数为 0。仅跳过 MemOS 顶层包对整套服务的预加载，实际执行的请求类、字段验证和依赖类型均取自该提交。正式升级仍需启动新版服务，以真实回执验收写入、召回，并在重启后分别复查图和向量的删除结果。[复验脚本](../../../scripts/r13_memos_product_contract.py) · [旧版服务层实测](../../r6/20261124-memos-product.md)

在上述测试环境中复跑可使用独立依赖目录。脚本直接从给定 Git 仓库导出固定提交的 Python 源码，可在任意分支下运行。

```sh
backend/.venv311/bin/python -m pip install --target "$probe_dir/schema-deps" concurrent-log-handler==0.9.29
PYTHONPATH="$probe_dir/schema-deps" backend/.venv311/bin/python scripts/r13_memos_product_contract.py --upstream "$MEMOS_CHECKOUT" --output /tmp/latest-product-contract.json
```
