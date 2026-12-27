# 2.132 签发承诺移交

销售推进至赢单并指定交付负责人后，在商机的“交付与服务 → 承诺与验收 → 从签发稿移交”办理。展开标包子项，可以读到采购原句、签发章节、对客措辞和版本。选经办人、填验收方法，即可把原承诺带进交付清单。交付可逐项接受或退回补件。客户或服务用途的冻结会核对每条签发承诺的接收与依据。

## 本轮交出的东西

- 同一笔合成商机的两个签发段落使用真实应用接口进入交付。首轮接收一条、退回一条；补好验收样本后再次提交，保留原交接项 ID、来源和对客措辞。第二次提交相同请求返回既有记录，换请求号重复加入也保持两条。
- 记录绑定到标包、标包版、响应簿版、回执、章节、验收子项及签发文件 SHA-256。传入错误的章节会被拒绝；客户端自行改写的对客句子不会覆盖签发原句。从已赢单项目移交时可核对提交期内签发的承诺，仍可处理后续到期或中标结果公告。已截止项目的投标下载保持截止限制。
- 当独立证明对接手人撤权时，两条在办项均提示复核，隐藏原文，旧冻结内容无法继续读取，服务冻结被阻止。负责人可注明移出理由；授权恢复后可沿原 ID 发起重新接收。后续出现本包资格更正时，旧签发承诺也需重新核实。跨空间身份无法查看候选。[合成办理和回归回执](handoff-acceptance.json)

## 给销售与交付负责人的量化反馈

旧版观察到一笔签发后的赢单仍需手录承诺。新版试用了两个有签发依据的段落，交付录入两项验收方法和一次补件，人工誊写对客措辞的字段降为零。该计数描述这两份合成材料。实际每月交接笔数、人工审阅用时、重叠承诺率、交付退回后的追踪时间以及机会成本仍需另行观测。

候选读取在本机 FastAPI TestClient 与独立 SQLite 上做了三个并发档位。每档 16 次请求，包括 12 次授权读取与 4 次跨空间拒绝。每次授权读取都拿到两条签发候选。并发 1、4、8 时，授权读取 P95 分别为 36.4、206.5、482.3 毫秒。三档共 48 请求。计时包含实际接口执行，外网往返和使用者操作另计。三档样本量较小，仅适合复现变化方向。[负载与耗时原始数据](handoff-load.json)

建议在 2.147 提前加入签发候选的多标包、长文档、同一证明跨段复用及撤权并发样本。将摘要分页与来源复核分开计时，以目标部署的 PostgreSQL、真实授权结构、目标并发作为扩量依据。2.138 做标包专项更正时还应按受影响子项列出处置理由；本轮会保守停止使用整体签发依据已变化的旧内容。

## 可复验入口

从仓库根目录运行，使用隔离配置。以下命令运行签发与原交付回归。设置环境变量 `AF_R13_HANDOFF_BENCHMARK=/tmp/handoff-load.json` 会在新签发交付用例中另跑三档并发。未启用公众号、桌面采集或长稳运行。

```sh
cd backend
WECHAT_AGENT_AUTO_START=false COMMERCIAL_TEAM_MODE=true DATABASE_URL=sqlite:////tmp/af-r13-handoff-import.sqlite \
  LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock PYTHONPATH=.:tests .venv311/bin/python -m pytest -q \
  tests/test_commercial_r13_signed_handoff.py tests/test_commercial_delivery.py tests/test_commercial_r12_bid.py
```

前端在仓库根目录运行 `npm run test:frontend -- src/components/commercial/signed-handoff.test.tsx src/components/commercial/project-delivery.test.tsx`。前端用例观察 React 表单实际送出的选项、验收条件和失效处置；后端用例覆盖真实 API 事务、独立认证身份与签发回执。[后端业务及负载用例](../../backend/tests/test_commercial_r13_signed_handoff.py) · [前端表单用例](../../src/components/commercial/signed-handoff.test.tsx)
