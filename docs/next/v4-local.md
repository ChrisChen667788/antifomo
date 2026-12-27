# V4 单机组件验收记录

2026-12-27，macOS 27.2.1、Apple M1 Max、Python 3.11。全部测试输入由仓库内脚本生成，未导入企业资料、用户记忆和生产数据库。主机当时另有高负载任务，时间只说明当次运行情况。原始逐题结果写入本机 `output/acceptance/v4-*.json`，命令在仓库根目录执行。

**使用建议**　保留规则核查、本地岗位经验和词法检索。中文扫描件可由管理员按需启用精确 OCR，仍由第二人复核。BGE 适合在小项目做候选补充。本轮没有达到切换条款模型或默认接入 MemOS 的条件。

## 条款核查

固定中英双语 8 题，销售、售前、交付、服务各 2 题。分母为 8 个应识别标签，其中 7 个不能漏。同一句可以有多个标签。比较脚本沿用服务端题目、预算、模型身份验证与结果结构校验。不可用时不把空输出当作正确拒答。

| 路径 | 返回题数 | 漏标签 | 其中硬性漏项 | 多报标签 | 整批耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 本地规则 | 8/8 | 0 | 0 | 1 | 2 ms |
| 独立 llama.cpp，Qwen 3.5 0.8B | 8/8 | 2 | 1 | 1 | 28.821 s |
| 本机 Ollama HTTP，首次 | 0/8 | 不评分 | 不评分 | 不评分 | 46.435 s 超时 |
| 本机 Ollama HTTP，再试 | 0/8 | 不评分 | 不评分 | 不评分 | 45.118 s 超时 |

模型在“通过验收后方可支付尾款”漏掉验收，在“延期须按日赔偿”漏掉工期。规则与模型都误判了介绍支付行业的一句英文，分别多报付款和验收。不能让模型据此自动审批。Ollama 独立预热 180 秒也超时。Homebrew llama.cpp 8680 在加载这份权重时触发内部断言，改用 Ollama 0.31.1 随附的独立 llama-server，单并发、CPU 推理、进程就绪 14.254 秒。成功与超时使用不同的服务入口。

```sh
export WECHAT_AGENT_AUTO_START=false DATABASE_URL=sqlite:///:memory:
export LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export OMP_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
PY=backend/.venv311/bin/python
mkdir -p output/acceptance

# 只检查本机已安装的 qwen3.5:0.8b。失败时返回非零，保留回执后再重试。
"$PY" -B scripts/acceptance/v4_runtime.py
# 可选预热，单独运行
"$PY" -B scripts/acceptance/v4_runtime.py --warm

# macOS 独立测试，需要空闲的 127.0.0.1:18080，二进制路径随本机安装调整
export AF_TRIAL_LLAMA_BINARY=/opt/homebrew/Cellar/ollama/0.31.1/libexec/lib/ollama/llama-server
"$PY" -B scripts/acceptance/v4_llama.py
```

独立脚本只在显式执行时运行，限定本机现有 GGUF 的 SHA-256。通过临时 APFS 副本核验映射、套接字与进程，完成后退出自己启动的子进程。不会更改项目配置或卸载运行中的模型。成功返回表示获得可评分结果，不表示模型准入。

## 中文扫描件

3 个单页图像 PDF、9 行中文，包含 120000 元、日期、故障响应、质保时长和否定条件。用 Vision 简体中文与英文精确识别，NFKC 规范化并去空白后按整页计算编辑距离。3 页合计 102 个字符，0 处差异，9 个行框有有效坐标。首轮默认 15 秒超时，单独把 OCR 上限调到 90 秒后，三页依次耗时 53.345、1.783、1.476 秒。3 页都是清晰排印字，不能推算手机拍照、污损复印件、印章或复杂表格上的识别率。原生接口仅提供行级置信度。

```sh
swiftc -D ACCURATE -D CPU_ONLY backend/app/services/commercial_v4_documents_vision.swift -o output/acceptance/v4-vision
export AF_DOCUMENT_VISION="$PWD/output/acceptance/v4-vision"
export AF_DOCUMENT_OCR_TIMEOUT_SECONDS=90
"$PY" -B scripts/acceptance/v4_ocr.py
```

本次使用 Pillow 12.1.1 和 macOS 黑体。CPU_ONLY 是可选编译开关，使用的 Vision CPU 提示属性在 macOS 14 起标记为弃用。保留 PDF 文本抽取 15 秒、单页串行、10 秒 CPU 和 768 MiB 内存限制。原图不写入回执。

## 岗位经验检索

同一批中文合成经验，四岗各三条，每条匹配一道新人口语问题。另设 3 道无关题。Hit@K 记录前 K 项含目标证据的问题数，负题只看是否返回任意候选，不代表生成过答案。没有真人打分。

| 检索路径 | Hit@1 | Hit@5 | 无关题有候选 |
| --- | ---: | ---: | ---: |
| 原生词法 | 5/12 | 6/12 | 1/3 |
| 原生词法加 BGE | 9/12 | 12/12 | 1/3 |
| MemOS EnhancedBM25 加 TF-IDF | 6/12 | 6/12 | 1/3 |
| 混合检索与 MemOS 各取五条，再按排名融合 | 9/12 | 12/12 | 1/3 |

BGE 混合检索把“最后一笔钱什么时候能收”对应的验收付款条件找到了首位。标讯延期、客户临时加功能、续费联系人三题仍需从前五项里挑选。四条路径均把“酒店早餐的供应时间”误配到一条回访时间记录。需要额外的跨领域负例检验拒答，避免只针对本题改规则。

BGE-large-zh 用 1024 维归一化 CLS 向量，查询加检索指令，原生召回与余弦相似度不低于 0.6 的候选做倒数排名融合。按行量化为有符号 8 位整数后，12 条分两批构建并切换，含校验与加载 24.393 秒，15 次混合检索中位数 519 ms。初次浮点对照分别为 30.974 秒与 500 ms。两次 15 题的前五项及顺序逐题一致。主机负载不同，不能据此判断性能优劣。默认不加载权重。只读目录的 `config.json`、`tokenizer.json` 和 `model.safetensors` 必须与服务固定摘要一致。本次使用 torch 2.13.0、transformers 5.13.1、tokenizers 0.22.2、safetensors 0.8.0。没有验证多节点、峰值并发、全量索引和长期内存占用。现有精确扫描仍限每项目 1200 段。

```sh
export AF_DOCUMENT_BGE_DIR="$HOME/.cache/huggingface/hub/models--BAAI--bge-large-zh/snapshots/b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8"
"$PY" -B scripts/acceptance/v4_retrieval.py
```

MemOS 使用核验源码树摘要后的 2.0.36 开源组件，直接写入 12 条显式合成记忆。NaiveTextMemory 落盘后换实例重读 12 条，EnhancedBM25 使用 jieba 与 TF-IDF，各题保留正分前五。测试清理检索缓存并显式删除，落盘后再次读回 0 条。本机进程清空继承凭据并阻止 Python 网络连接，临时目录在运行后销毁。没有调用 LLM 提取、云端、知识图谱或个人记忆服务。比较仅对应这个开源组件及配置，不能推断全量 MemOS 的收益。未测新人独立完成率、组织培养时间、跨团队撤回传播和净 ROI。

```sh
# 指向经批准的上游源码 src，脚本会先验证 Python 树摘要
export AF_TRIAL_MEMOS_SRC=/absolute/path/to/MemOS-2.0.36/src
# 使用配置好上游依赖的独立解释器，先运行上一步生成同题回执
"$PY" -B scripts/acceptance/v4_memos.py
```

如需在隔离环境补齐组件依赖，使用 `uv pip install --target /临时目录` 安装到单独目录，仅为运行 `v4_memos.py` 的进程设置对应的 `PYTHONPATH`，不要覆盖工作台环境。本次只加载独立测试需要的依赖。项目环境另通过本地缓存隔离补入 cachetools 8.0.5、concurrent-log-handler 0.9.31、portalocker 4.5.0、rank-bm25 0.2.2、jieba 0.42.1、prometheus-client 0.23.1、pymysql 1.2.4 和 ollama 0.6.5。部分包版本与上游完整服务的约束不同，不据此声明整套服务兼容。


## 向量检索的容量、并发和撤回

`v4_retrieval.py` 按业务问句检查排名。`v4_scale.py` 覆盖固定 BGE 权重、每批 8 段、1,200 个带不同编号的短段落、4 个并发调用方。文档由 8 个模板循环生成。12 个正例的问句不参与这项容量测试，不据此估算真实问题命中率。

```sh
# 沿用上一步 AF_DOCUMENT_BGE_DIR 和单线程环境
"$PY" -B scripts/acceptance/v4_scale.py
```

脚本直接调用工作台的建索引、切换、查询与清除服务。用临时 SQLite 表存放当前状态和内容摘要，首次写入后先从 SQLite 读回，接着发起 4 轮、每轮 4 个查询。随后撤回一行的可见性，保留旧索引，重启解释器核查撤回仍有效。清除当前索引、移除该行后再次重启，分别检验删除项、保留项和 SQLite 完整性。自建检查点只验证服务状态跨进程保存，不覆盖生产数据库的历史版本表、HTTP 多实例、复制延迟、崩溃重放和物理擦除。并发时编码器忙会明确回落词法，回落次数单列。

### 结果与生产缺口

初次实测在工作台的记录容量上发现问题。浮点 JSON 单索引加同一组合成文档已经达到 12,942,884 字节。附件状态单版上限为 6,000,000 字节，无法按原设计存入。修正后按行量化、校验与归一化，在保留上限的前提下重跑。

| 测量项 | 最终格式结果 |
| --- | --- |
| 实际模型与输入 | BGE-large-zh 编码 1,200 个独立编号的合成短段落，得到 1,200 个互异的 1024 维向量，未使用随机向量 |
| 构建与校验 | 150 个批次，共 120.422 秒，单机、CPU、一个推理线程 |
| 单索引和文档的紧凑 JSON 检查点 | 1,861,876 字节，较浮点版减少 85.6% |
| 三份索引与文档估算 | 按工作台 JSON 序列化口径，将同一索引分别置于活动、候选、回退位置，共 5,344,952 字节。更长原文、历史记录和真实审批元数据仍会占用额外空间 |
| 串行混合查询 | 908 ms，进入向量分支。容量题的前五项与浮点顺序有变化，不能据此声称无损 |
| 4 调用方、每方 4 次 | 16 次均有结果，其中 4 次混合、12 次回落词法。两条路径的合并 P50 为 58 ms，P95 为 937 ms，只反映此次 16 次请求 |
| 撤回和两次重启 | 撤回后立即查不到目标行，保留旧索引重启仍查不到。移除该行并清理索引，再次重启目标未命中、保留项可查。现存 1199 行、当前索引 0 个，SQLite 完整性检查返回 `ok` |

**缺省并发路径。** 编码器忙时，75% 的并发请求只返回词法结果。此处 1,200 指向量数，和独立的数据库事务压测无关。

### 可选短队列与过载验证

```sh
AF_DOCUMENT_BGE_QUEUE_MS=5000 "$PY" -B scripts/acceptance/v4_scale.py
```

为避免重复并发加载模型，单进程同一时刻仍然只编码一批。上述设置限制三个等待位，每次拿锁最多等待 5 秒。未配置时仍立即回到词法。单独的过载检查会在隔离进程临时占住编码锁，先测 25 毫秒等待上限，再人为占满三个等待位检查立即回退，释放后验证下个请求恢复混合路径。该检查用于验证排队机制，不能代表线上负载分布。

| 同一 1,200 条语料、同一 4×4 查询 | 混合路径 | 回落词法 | 所有请求 P50 | 所有请求 P95 |
| --- | ---: | ---: | ---: | ---: |
| 缺省快速回落 | 4/16 | 12/16 | 58 ms | 937 ms |
| 每次等待上限 5000 ms | 16/16 | 0/16 | 1,184 ms | 2,388 ms |

第二轮仍使用真实 BGE，重新生成 1,200 个互异向量，建索引与校验 79.036 秒。初始串行查询 811 ms。受控占用编码器时，25 ms 等待上限对应整次查询 42 ms，满三个等待位时整次查询 13 ms，两者均回到词法并返回候选。释放后 877 ms 恢复混合查询。这里测的是本机服务方法调用时间，不含 HTTP、鉴权与数据库事务。

短队列在该组数据上换来了更多语义查询成功，响应时间也增加。对需要优先返回结果的操作保留缺省设置，重视完整语义召回的小团队可先在隔离副本测试短队列。两轮机器负载不同，样本仅 16 次，不能用它承诺稳定的生产吞吐或延迟。

## 回归与回执

定向后端测试共 43 项通过，包含本机原生附件及运行时 13 项、检索与本地适配 30 项。与全量回归有重叠，不能相加。精确模式的复测命令沿用前文环境。

```sh
( cd backend && .venv311/bin/python -B -m pytest -q -p no:cacheprovider tests/test_commercial_v4_documents.py tests/test_v4_comparison.py tests/test_commercial_v4_local.py tests/test_commercial_v4_retrieval.py )
```

- `v4-runtime.json`、`v4-llama.json` 分别记录本机 HTTP 服务与独立进程的逐题结果。
- `v4-ocr.json` 保留合成参考文本、识别文本、编辑距离和行框可用性。
- `v4-retrieval.json`、`v4-memos.json` 记录统一问题、目标、实际顺序和分支耗时。
- `v4-scale.json` 记录每个并发请求采用的路径、前五项和两次重启的结果。保留 `v4-scale-immediate.json` 对照缺省快速回落，`v4-scale-queue.json` 用于短队列与过载验证。旧的 `-float.json` 是容量修复前的对照记录。
