# 3.18 境内公告迁移与失联复检

工作台进入「情报雷达 → 赛道监测 → 采购跟进 → 跨页核查采购过程 → 商机复核 → 来源复检」。只有获授权的编辑或空间负责人能复核当前公告。留空时核读原址，迁移候选须在已授权的中国政府采购网公开招标栏目中。详见[工作台权限与动作](native-radar.md)。

## 官方样本与阴性对照

2026 年 12 月 28 日 03:32 至 03:33（北京时间），按[前期脱敏记录](../r19/radar/fresh.json)首两行再次读取原网页。两份公告均返回 HTTP 200，按原有 ccgp 解析规则提取的正文 SHA-256 与各自的历史值完全一致。

| 官方样本 | 本次摘要前 16 位 | 与自身比对 |
| --- | --- | --- |
| [27909003](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_27909003.htm) | c1397eb4a9a9dfbe | 一致 |
| [27908953](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_27908953.htm) | a9c6931214d99dc4 | 一致 |

将第二份不同公告作为第一份的错误候选，复用第二次响应，得到 `changed`、`review=true`、`replacement_approved=false`。这两份公告都未观察到真实迁移或失联。该结果检验了实站访问以及错配时的处理，不能推断招标仍可参与、附件完备或其他栏目可用。

## 迁移与异常演练

独立 HTTP 服务只绑定动态分配的本机回环端口。每次请求限定为此次服务上的一个精确 URL，禁用代理。复用原生拒绝跳转处理器、robots 规则解析、正文解码与 ccgp 页面解析，跨域响应目标为专用无效域名。即使拒绝跳转实现出现回归，第二次请求也会被独立校验拦截。模拟器不改动生产 DNS、证书、安全访问策略或空间授权。

| HTTP 情形 | 结果 |
| --- | --- |
| 原址 200，正文一致 | `same`，原址不变 |
| 跨域 301、302、303、307、308，以及站内 301 | 6 项均停止，转人工复检。没有跟随 Location |
| 原地址 404、410 | 均判为 `unavailable`，保留原来源 |
| 候选 200 但缺少公告正文 | `unreadable`，转人工复检 |
| 单独确认的新地址，正文相同 | `same`，仍需人工核定迁移 |
| 单独确认的新地址，正文改变 | `changed`，不得自动替换 |

以上 12 个情形加一次 robots 请求和一次含附件链接页面请求，共 14 次 HTTP 连接。测试逐次记录目标套接字，均为同一 `127.0.0.1` 端口。附件仅标记为 `not_fetched`，未主动访问附件，不能据此判定其是否存在。模拟用例验证了迁移响应和失联的判定逻辑，身份与来源授权另由[原生接口集成测试](../../backend/tests/test_commercial_wave_radar.py)覆盖。

## 复现与核对

在仓库根目录运行，默认只使用本机模拟服务。

```sh
mkdir -p output/rollout-100/recheck
backend/.venv311/bin/python -B scripts/next_wave/source_recheck.py \
  > output/rollout-100/recheck/loopback.json
WECHAT_AGENT_AUTO_START=false DATABASE_URL=sqlite:// \
  backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider \
  scripts/next_wave/test_source_recheck.py scripts/next_wave/test_radar_quality.py
```

显式添加 `--public` 才会访问上述两个固定地址及对应 robots 规则。脚本校对历史 URL 与摘要，拒绝任意输入地址，使用原生公共地址校验、连接端校验和证书检查。按每页 262144 字节上限读取，第二次正文请求至少间隔两秒。来源不可用时提前停止，任何现场检查不符合预期均返回非零退出码。验证文件只包含 URL、摘要、状态和时间，不保存正文、凭据或附件。

```sh
backend/.venv311/bin/python -B scripts/next_wave/source_recheck.py --public \
  > output/rollout-100/recheck/public.json
```

该项境内复检沿用 [radar_recheck.py](../../scripts/next_wave/radar_recheck.py) 和原生 ccgp 解析器。[notices_source.py](../../scripts/next_wave/notices_source.py) 处理 TED XML，未将其字段规则套用到境内 HTML。无定时任务、无公众号操作、无来源自动换绑。
