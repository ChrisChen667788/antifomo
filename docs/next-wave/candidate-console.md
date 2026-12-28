# 候选操作台 · 本地隔离试用

[操作台](../../scripts/next_wave/candidate_console.html) 随 [团队候选应用](../../scripts/next_wave/team_candidate.py) 提供。它没有独立后端。请从候选服务的 `/console` 进入，直接打开 HTML 文件会保持锁定。页面只接受本机回环地址，按响应头核对当前大版本与访问域，所有业务请求限定在当前服务和指定项目内。

## 先跑一次完整办理

不需要任何现成账号、业务库或服务进程。使用已安装后端依赖的 Python 3.11 和本地 Playwright 环境，在仓库根目录运行 [无头回归](../../scripts/next_wave/candidate_console_test.mjs)。

```sh
node scripts/next_wave/candidate_console_test.mjs
```

Python 默认取 `backend/.venv311/bin/python`。可通过 `AF_TEST_PYTHON` 指定已有解释器，通过 `R26_PLAYWRIGHT` 指定安装了 Chromium 和 WebKit 的 Playwright 模块路径。回归不下载任何依赖。

如需留存本次合成操作的页面截图，可在运行命令前加 `AF_CAPTURE_CONSOLE=1`，四张 PNG 将写入 `output/rollout-100/console-screens/`。

测试创建临时迁移库、合成成员、标书、服务单和审核过的合成 PDF。两种浏览器在独立上下文中操作页面。网络请求被拦截后，通过进程管道转交实际 FastAPI 应用及测试数据库。脚本不监听端口，不请求生产服务，且不会把测试令牌写入报告。每轮结束清理临时下载。

## 自己操作

需要已完成迁移、已有测试账号和项目的隔离数据库。由环境管理人明确设置指向该隔离库的 DATABASE_URL，先通过原生测试登录取得本人短期会话。候选应用不提供登录或权限提升。禁止复用生产数据库和线上令牌。

```sh
: "${DATABASE_URL:?请先设置隔离数据库}"
export PYTHONPATH=backend:scripts:scripts/next_wave COMMERCIAL_TEAM_MODE=true
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false
backend/.venv311/bin/python -B -m uvicorn team_candidate:operations_app --factory \
  --host 127.0.0.1 --port 8033 --no-access-log
```

打开 [本地操作台](http://127.0.0.1:8033/console)，输入项目 UUID 和本人的临时令牌。进入时仅检查格式，首次操作通过服务端授权后才显示“已核验”。切换人员请先点“清空并切换”。更换入口时替换上面的工厂名，分别使用独立端口。

| 工厂函数 | 操作 | 验证方式 |
| --- | --- | --- |
| `operations_app` | [证明提醒](proof-inbox.md) | 经理读取标包并确认延期日期，责任人签收，经理重新读取核对。延期前原证明、页码分工和复核必须有效 |
| `operations_app` | [服务接续](escalate-team.md) | 所有者登记主备和队长，主备分别报到。均超时后由所有者或队长点“检查并接续”。队长可认领站内待办 |
| `evidence_app` | 保留期限冲突 | 复核人按原件所在卷页选择引用，保留日迟于销毁上限时上报。空间所有者签收，原件保持不变。两个日期均取 UTC 零时 |
| `host_app` | [伙伴 PDF 交付](partner-files.md) | 原发起经理核对有效邀请和版本，提交已审文件或撤件 |
| `partner_app` | 伙伴 PDF 接收 | 受邀人下载附件，浏览器核对摘要和字节数。本人确认已收到后签收。主办方回查，换版需重新签收 |

伙伴双方必须先完成绑定，并由隔离服务的装载程序在线下审核后分别配置相同的允许清单，详见 [附件前置条件](partner-files.md)。默认清单为空，页面不能自行放行文件。当有多份邀请时，必须按原邀请编号和准确标包共同定位，不能凭企业名称选择。两项不匹配时页面不会发起附件请求。多标包的保留冲突需填写原卷标包。服务单、邀请和人员编号等输入使用遮蔽显示。无法确定收件人或文件时请停止操作。

## 边界

- 页面只保留当前内存中的会话，不使用 URL 参数、Cookie、LocalStorage 或第三方资源。刷新、清空或空闲十分钟会移除本页凭据。清空本页不会撤销服务端已有会话。手动下载的 PDF 由使用者管理。
- 写入都需要单独确认。发生冲突、断网或超时时，先读取当前状态。清空页面不会撤销已送达服务端的操作。
- 保留期只提供日期冲突上报与签收。值班心跳和检查需手动触发。无自动审批、外部消息、真实销毁或任意接口调试功能。
- 无头测试覆盖真实应用路由和合成数据，不验证线上部署、真机 Safari、人工效率或伙伴企业的生产授权。
