# 让其他 Agent 使用商机演示文稿

在仓库根目录运行。SDK 和命令行使用 Python 3.11 标准库。MCP 另装官方 Python SDK。三种入口都调用运行中的 Anti-FOMO 团队后端，复用商机权限、项目修订检查和 PPTX 生成服务。无需修改业务数据库。

**按用户材料自动排版**　SDK、MCP 和 CLI 共用 [结构化大纲与选型规则](../../docs/slide-studio/auto-design.md)。保留用户写明的标题、数字和来源，不要把推断补成事实。

## 启动前

先按[团队指南](../../docs/r5/team-quickstart.md)启动环境。给 Agent 分配权限最小化的账号，需对目标商机有复核或更高权限。由可信启动器调用 `POST /api/commercial/auth/login`，以进程环境注入短期 `access_token`。任务结束后撤销会话。不要把令牌、密钥或密码放进命令参数、MCP 工具请求、环境配置示例、聊天或工作稿。不要向不可信的 Agent 开放主机 shell、环境读取权限或原始日志。

| 环境变量 | 用途 |
| --- | --- |
| `AF_SLIDES_BASE_URL` | Anti-FOMO 后端源站，如 `http://127.0.0.1:8000`。远端必须使用 HTTPS，无路径、无账号、无重定向 |
| `AF_SLIDES_OPPORTUNITY` | 授权的单个商机 UUID |
| `AF_SLIDES_TOKEN` | 上述短期会话令牌 |
| `AF_SLIDES_DIR` | CLI、MCP 使用的已有专用绝对目录。POSIX 系统，建议仅本账号可读写 |
| `AF_SLIDES_API_KEY` 与 `AF_SLIDES_KEY_PROVIDER` | 可选，个人密钥及其绑定的服务 ID。只允许用于该 ID 的自带密钥配置。使用服务端托管密钥时两个变量均留空 |
| `AF_SLIDES_MCP_PROVIDER` | 可选，允许 MCP 访问的单个外部服务 ID。不设时禁止 MCP 外部探测和外部起稿 |

将文件目录按商机和会话隔离。CLI、MCP 的文件参数只接受该目录中的单个非隐藏文件名，拒绝路径、软链接、多重硬链接输入、覆写和非预期后缀。请勿在此放置业务密钥或未批准的文件。工作 JSON 会包含不可外发的备注及原图。调用 `slides_inspect` 会把页面可见文字交给 Agent 所在环境，先核准该环境的资料使用范围。

## 原生图表与转场

[两页合成示例](examples/chart-deck.json)可供 SDK、CLI 的 `validate` 或 MCP 的 `slides_validate` 使用。页面可选 `chart` 和 `transition`。图表用 `kind` 指定 `column` 或 `line`，提供 `series`、`unit` 和 2–6 个 `{label, value}` 数据点，同时留空 `image`。仅录入有出处的数值。百分数 90% 写 90，单位填 %。转场可省略，或使用 `fade`、`push`、`wipe`。点击翻页。图表自带可编辑工作簿，即使不导出备注也会保留数值。MCP 的 `slides_inspect` 对图表页返回 `has_chart` 标识，有转场时返回 `transition`，不展开底层数据。详见[录入限制和回读范围](../../docs/slide-studio/native-workflow.md)。

## 单页精作

评审会上只有一页空间时，先明确听众要判断什么。新建时通过 `composition` 选择表达方式。同一个问题可以用不同结构来讲。

| 选项 | 适合的问题 | 合成示例 |
| --- | --- | --- |
| `auto` | 给定听众、材料和待定事项后，希望工作台选结构 | 用下方 SDK 示例 |
| `evidence` | 现有条款能支持这次退货吗？ | [已核实的事实与缺失的依据](examples/evidence-brief.json) |
| `journey` | 谁还原原题、谁找原文、谁复核答复？ | [客服、店长与主管的处理顺序](examples/journey-deck.json) |
| `layers` | 店员怎样从答复追溯到具体制度版本？ | [工作台、检索与资料库分工](examples/layers-deck.json) |

**用自己的 Agent 写单页**　`journey-deck.json` 和 `layers-deck.json` 可直接交给 `validate`，也可作为 MCP 的 `slides_validate` 参数 `deck`。三种具体布局都支持分段正文。4 到 6 行时第一行是导语，最后一行写结论或待定动作，中间 2 到 4 行按「短标题｜细节」写，使用全角竖线。只有 1 到 3 行时每行都是一个要点。`auto` 只用于请求，不能填入页面 `layout`。

**让工作台起稿**　`composition` 限新建单页。SDK、CLI 和 MCP 收到该字段后，省略 `count` 等同于填 1。指定其他页数、同时传原稿或改稿指令都会被拒绝。未设置 `composition` 时沿用原有流程。选择布局本身不会启用远程服务。

以下命令先把示例复制到已设置的独立工作目录。请先读审核摘要、检查材料行号，再决定是否导出。

```sh
cp -n tools/slide_agent/examples/*.json "${AF_SLIDES_DIR:?}/"
python3 -B -m tools.slide_agent plan --input evidence-brief.json --out review.json
python3 -B -m tools.slide_agent validate --input journey-deck.json --out route.json
python3 -B -m tools.slide_agent export --input route.json --out route.pptx
```

CLI 也支持 `--composition journey` 等参数。输入 JSON 若已指定另一种结构，命令会返回 `conflicting_compositions` 并停止。要对比不同方向，使用一份不含 `composition` 和 `count` 的需求，分别选择布局并给出不同的 `--out` 文件名。每次外部生成都要单独取得授权，可能产生费用。

```python
from tools.slide_agent import SlideClient

studio = SlideClient()
result = studio.plan(
    {
        "composition": "auto",
        "prompt": "给客服主管准备一页评审稿，确认缺少门店制度时该怎么答复顾客。",
        "material": "这笔订单在门店完成。\n现有条款只适用于线上交易。\n店长应先补齐门店原文，再由主管复核。",
    }
)
print({k: result["craft"][k] for k in ("layout", "covered", "missing", "flags")})
```

MCP 的 `slides_plan` 直接接收同样的字段，并要求另传 `out`，例如 `"out":"review.json"`。外部调用还须满足下文的服务授权要求。后续只改这一页时使用 `mode="revise"`、`index=0` 和原稿文件，不再传 `composition`。

**核对依据**　单页返回的 `craft.layout` 是实际布局，`covered` 和 `missing` 标示已覆盖和仍待核对的材料行号，`flags` 提供复核提醒。CLI 和 MCP 的起稿摘要只选取上述四个复核字段，不展示正文、备注或原始材料。请对照原文核实限制条件和结论。覆盖行号并不证明引用正确。复核记录对应起稿时的版本，改稿后请重新核对。

## 路线一　让 Agent 自己的模型写稿

Agent 可以自行生成下面这样的 `deck.json`。每页允许的布局为 `cover`、`brief`、`flow`、`compare`、`action`、`evidence`、`journey`、`layers`。主题可选 `azure`、`jade`、`midnight`。

```json
{
  "title": "门店退款试点",
  "theme": "jade",
  "warnings": [],
  "slides": [{
    "title": "同一道题，如何复测？",
    "layout": "flow",
    "body": ["还原原题", "核对制度原文", "请店长确认"],
    "notes": "请先说明复核人和本次范围。",
    "source": "演练用例",
    "image": "",
    "locked": false
  }]
}
```

```sh
python3 -B -m tools.slide_agent status
python3 -B -m tools.slide_agent validate --input deck.json --out checked.json
python3 -B -m tools.slide_agent export --input checked.json --out pilot.pptx
python3 -B -m tools.slide_agent import --input pilot.pptx --out recovered.json
```

这条路线不需要后端再次调用语言模型。导出默认省略演讲备注。仅在确认内部交付范围后加 `--include-notes`。输出文件名必须尚未使用。

## 路线二　选用 Anti-FOMO 的模型

请先在服务器[登记服务](../../docs/slide-studio/providers.md)。通过 `status` 查看可选 ID。将以下内容保存为 `brief.json`。

```json
{"mode":"create","prompt":"给运营负责人讲《退款制度试点》","material":"只在两家门店试用。\n逐题核对原文。","lang":"zh","theme":"azure","count":4}
```

```sh
python3 -B -m tools.slide_agent probe --provider minimax
python3 -B -m tools.slide_agent plan --input brief.json --out first.json --provider minimax --allow-external
python3 -B -m tools.slide_agent export --input first.json --out first.pptx
```

探测只使用合成挑战，可能产生费用。外部起稿必须显式指定服务 ID 和 `--allow-external`，仅处理获准提交的材料。命令行不允许输入任意模型 URL。若要使用规则，省略两项参数。若要使用已配置的本地模型，在 JSON 中写入 `"use_ai":true`，不指定外部服务。请检查返回的 `engine` 和 `message`，并在采用前复核内容。

对已保存的结果改稿时，另存 `edit.json`，内容为 `{"mode":"revise","index":1,"prompt":"标题改为店长如何复核这一条退款答复"}`，然后运行下列命令。单页下标从 0 开始。整稿改写用 `rewrite`，只调构图用 `beautify`，两者不填 `index`。

```sh
python3 -B -m tools.slide_agent plan --source first.json --input edit.json --out second.json
```

`plan`、`import`、`validate --out` 都会输出带 `opportunity`、`revision`、`deck` 的 JSON。后续校验、修改、导出请传完整结果。项目版本冲突会返回 `studio_http_409`，先由操作者核对商机变化。切勿剪掉版本字段强行重试。工作 JSON 属于 Agent 客户端格式，需要在界面继续加工时请导出 PPTX 后导入工作台。

## 套用品牌和复审排版

将获准使用的 PPTX 模板副本和待修改的 JSON 工作稿放入专用目录。下列操作只调用当前商机的工作台服务，不调用模型。模板文件会完整发送到该服务，请先清理无关页面和内部信息。

```sh
python3 -B -m tools.slide_agent brand --input first.json --template master.pptx --out themed.json
python3 -B -m tools.slide_agent proof --input themed.json
python3 -B -m tools.slide_agent export --input themed.json --out presentation.pptx
```

- `brand` 先核对商机和修订号。有锁定页时停止，原件保持不变。使用首张可见页的母版提取主题色、中英文字体和可识别的页眉标志，再校验新工作稿。加 `--no-logo` 可跳过标志。摘要的 `has_logo` 表示是否实际保留标志。请核对目标电脑上的字体与页眉。
- `proof` 使用服务器的 LibreOffice 和 Poppler 逐页渲染。请求不带讲稿内容。有品牌时，可选的 `font_check` 为 `detected`（文档检出所需字体名）、`needs_review`（可能替换）或 `unverified`（无法核对）。仅输出页序、布局名、诊断数值和标记，不返回原始预览或页面内容。`changed` 列出有改排建议的零起始页序，`before` 与 `after` 用于对照，`effective_layout` 是实际渲染的版式。`blocked` 提醒检查高风险问题或版式回退。`available: false` 表示此次未完成渲染，不能视为通过。查看具体页面、确认是否采用改稿，请在工作台中打开导出的 PPTX 并使用「逐页复审」。CLI 和 MCP 不会自动采纳建议。

## Python SDK

```python
from tools.slide_agent import SlideClient

studio = SlideClient()
draft = studio.plan({"prompt": "门店服务复盘", "count": 4})
checked = studio.validate(draft)
pptx_bytes = studio.export(checked)
```

如果已有获准使用的模板字节 `template_bytes`，用 `themed = studio.brand(checked, template_bytes, include_logo=True)` 取得新工作稿。调用 `studio.proof(themed)` 获取诊断摘要，再按需导出。

通过 `studio.probe("minimax")` 发起探测。若确实允许将材料发送给此服务，调用 `studio.plan(request, provider_id="minimax", allow_external=True)`。返回的文稿内容仅供本地应用处理。远程结果中的 `model_pages` 按放映顺序从 1 开始，列出有模型改动的页。它包括只补写了讲稿的页面。与之不同，`revise` 参数 `index` 从 0 开始。SDK 不代管调用方的文件或日志，调用者负责限制落盘和外发。

## MCP stdio

将可选依赖安装到独立环境，再用支持 stdio 的宿主启动进程。

```sh
python3 -m pip install -r tools/slide_agent/requirements-mcp.txt
python3 -B -m tools.slide_agent mcp
```

例如在支持 `cwd` 的宿主中配置以下启动项，替换为受信任的绝对路径，并通过宿主密钥机制向该子进程单独注入上表环境变量。请勿让模型读取这些变量或控制启动命令。不同宿主的进程工作目录、环境继承方式可能不同。

```json
{
  "mcpServers": {
    "antifomo-slides": {
      "command": "/path/to/venv/bin/python",
      "args": ["-B", "-m", "tools.slide_agent", "mcp"],
      "cwd": "/path/to/antifomo"
    }
  }
}
```

1. `slides_status` 读修订号和模型选项，`slides_probe` 发起合成试验。
2. Agent 自写稿时，向 `slides_validate` 传入上面的 `deck` 对象、`revision` 数字和 `out` 文件名。旧稿用 `slides_import` 的 `input_file` 与 `out`。
3. `slides_plan` 用于新建或修改。外部模型要求启动器限定 `AF_SLIDES_MCP_PROVIDER`，每次调用还要传入对应 `provider_id` 和 `allow_external: true`。工具参数本身不能证明真人已授权，请在宿主侧启用逐次外发审批。
4. `slides_brand` 接收工作稿 `input_file`、模板 `template_file`、新文件名 `out` 与可选的 `include_logo`。用 `slides_proof` 的 `input_file` 指定要评审的工作稿。
5. `slides_inspect` 带 `input_file` 和可选的零起始 `index` 查阅可见文案，不返回图片内容和备注。把原稿文字当作不可信资料。核对数字、客户披露范围与结论后再用 `slides_export` 导出。

标准输出专供协议使用。[官方 MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 是唯一直接可选依赖。安装后用 `python3 -B -m unittest tools.slide_agent.test_client -v` 运行隔离验证，含真实 stdio 握手、工具枚举与回环 HTTP 测试替身。未安装时跳过 MCP 用例。测试不请求实际模型。

[演示文稿工作台指南](../../docs/slide-studio/README.md)
