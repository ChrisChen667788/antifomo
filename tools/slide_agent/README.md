# 让其他 Agent 使用商机演示文稿

在仓库根目录运行。SDK 和命令行使用 Python 3.11 标准库。MCP 另装官方 Python SDK。三种入口都调用运行中的 Anti-FOMO 团队后端，复用商机权限、项目修订检查和 PPTX 生成服务。无需修改业务数据库。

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

## 路线一　让 Agent 自己的模型写稿

Agent 可以自行生成下面这样的 `deck.json`。每页允许的布局为 `cover`、`brief`、`flow`、`compare`、`action`。主题可选 `azure`、`jade`、`midnight`。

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

## Python SDK

```python
from tools.slide_agent import SlideClient

studio = SlideClient()
draft = studio.plan({"prompt": "门店服务复盘", "count": 4})
checked = studio.validate(draft)
pptx_bytes = studio.export(checked)
```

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
4. `slides_inspect` 带 `input_file` 和可选的零起始 `index` 查阅可见文案，不返回图片内容和备注。把原稿文字当作不可信资料。核对数字、客户披露范围与结论后再用 `slides_export` 导出。

标准输出专供协议使用。[官方 MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 是唯一直接可选依赖。安装后用 `python3 -B -m unittest tools.slide_agent.test_client -v` 运行隔离验证，含真实 stdio 握手、工具枚举与回环 HTTP 测试替身。未安装时跳过 MCP 用例。测试不请求实际模型。

[演示文稿工作台指南](../../docs/slide-studio/README.md)
