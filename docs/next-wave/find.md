# 在单个标包里查找证据

适用于 4.20–4.29 的离线验证。售前可对照附件里的限价与预算，交付可带入验收的岗位别名。只读已授权的本地项目导出。没有向模型发请求，没有创建数据库或写回授权。当前工具不能识别离线文件持有人，也收不到服务器发出的撤权事件。

## 从一次查询开始

从[已核验的登记簿导出](references.md)取 projects。保留调用者获准使用的最小范围，逐次向工具传入一个 UTF-8 JSON 文件，最多 12 MiB。下面的占位字段需用真实导出替换，ledger 是原生接口返回的对象，revision 使用其中的 snapshot。项目和空间必须是小写规范 UUID。

```json
{
  "corpus": {
    "projects": [{"space_id": "<空间>", "project_id": "<项目>", "ledger": {}}],
    "scope": {"space_id": "<空间>", "project_id": "<项目>", "lot": "标包 A", "revision": "<64 位快照>"},
    "role": "presales",
    "dictionary": {"role": "presales", "version": 1, "aliases": {"验收": ["验交"]}}
  },
  "tree": {"all": [{"any": ["交付", "部署"]}, "验收"]}
}
```

在仓库根目录运行 `backend/.venv311/bin/python scripts/next_wave/find.py query input.json`。可将 query 替换成下表命令。每次都需带 corpus，查询不会修改它。输入和结果可能包含客户检索词、金额与文档标识，只在授权环境保存。

| 命令 | 除 corpus 以外的字段 | 核验方法 |
|---|---|---|
| query | tree | 叶子为字串。all 表示同时命中，any 表示任一命中。最多 6 层、32 个叶子。NFKC 与大小写归一化仅用于匹配。标包与岗位不随条件改变。 |
| compare | tree、candidate | candidate 结构同 dictionary，必须同岗位且恰好加一版。逐条比较增加和移除的 ref。跨词组的同义词冲突会退回 retained。可用 rollback 还原原词库。 |
| edit | tree、change | change 可用 `{"base":"上次返回的 base","path":[1],"expect":"验收","replace":"试运行"}`。路径从 0 计数，空数组替换根。用返回的新 tree 和 undo 作为下次 tree 和 change，即可撤销。旧树或范围不符则拒绝。 |
| amounts | 无 | 核对明确标注的人民币预算、限价和签约金额。按元换算，分类型列冲突与地址。预算和限价不同不构成冲突。金额与原文均须人工核实。只适用明确的元、万元、亿元标签，复杂表格、单价、区间和否定语气不能据此下结论。 |
| locate | anchor | query 的字面或别名命中带首段锚点。当前修订优先按 Unicode 码点半开区间复核段落摘要。索引升级后仅允许同一来源的唯一段落候选，标为 review_rebase，必须人工确认。重号、撤回、跨附件或段落缺失不得自动替换。 |
| score | holdout | 列表元素如 `{"tree":"验收","relevant":["已标注的 ref"]}`。同一快照内按保留题逐项核对关键词、语义、经验、融合四路前五条。命中率按至少命中任一正确引用的题数除以总题数计算。 |
| relax | tree，可选 confirm | 少于五个结果且根为 all 时展示改为 any 后的条件。复查并将 confirmation 原样填入 confirm，才能再次搜索。只能调整布尔条件，不能跨标包。确认摘要仅防止条件错用，不鉴别操作者。 |

查询返回 no_match 表示关键字或条件没有命中。filter_conflict 表示分散在不同条目的证据不能同时满足同一条查询。index_pending 表示修订不一致或索引未核验，应重新导出。unavailable 时不得猜测内容或自动扩大范围。原文跳转需以最新导出通过 [references.py check](references.md)，随后交由原服务重新鉴权。离线工具均返回 access_granted 为假。

## 只在资料足够时使用混合查询

角色可为 sales、presales、delivery、service。缺省仅凭关键词和人工词库。若有同一模型输出，给 corpus 增加 model 名称、embeddings（检索字串到向量的映射）及 features。每个 feature 含完整 address，可附 vector 和按岗位复核的经验提示，例如 `"cues":{"delivery":["验收"]}`。过期或被撤回的地址不能带入。维度必须统一，零向量拒绝。输出 reasons 分列关键词直接命中 1 或别名 0.8、余弦相似度和当前岗位提示。语义阈值 threshold 默认 0.8，使用 RRF 合并各路名次，参数为 60，同分同名次。仅语义或经验命中时不编造原文锚点。

题集和向量均由操作者事先提供。工具无法核实向量模型的真实来源、独立保留题是否参与训练或外部标注质量。合成测试验证计算方法，没有证明真实召回增益。

## 按项目和标包更新内存分区

`find_partitions.Partitions(role)` 供隔离的单会话进程使用。先调用 rebuild(corpus)，再 query(scope, tree)。更新时传 rebuild(new_corpus, previous=旧快照)，新分区完成后一次切换，读取中的请求持有同一版。并发写入冲突或新索引失败时保留旧版。撤权时必须显式调用 revoke，参数是去除 revision 的 scope。它立即阻止本会话该标包的所有修订，拒绝迟到的读写。调用方可在工作线程执行 sweep()，直到 pending 为零。交给用户的导出、其他进程及外部副本不在清理范围内。这里没有部署事件订阅或常驻清理任务。

本机验证运行 `PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_find.py`。隔离的原应用接口夹具另见 test_find_export.py，需要开启 AF_REFERENCE_EXPORT_TEST 并指定独立内存库。
