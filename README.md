# Anti-FOMO

[商业工作台 2.304](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.md) · [经典版 2.46.2](./docs/r5/team-quickstart.md) · [English](./README.en.md)

[![Anti-FOMO · 从发现商机到交付验收](./docs/media/workbench-2.304/cover.png)](./docs/media/workbench-2.304/cover.png)

**一个项目，四个岗位，一份能追溯的记录。** Anti-FOMO 是面向销售、售前、交付和服务团队的开源 AI 商业工作台。接手项目的人可以查到客户原话、投标依据和已签承诺，也知道还缺什么、下一步找谁。

[看 14 张实机原图](./docs/media/workbench-2.304/README.md) · [部署工作台](#quick-start) · [查看重要更新](./CHANGELOG.md) · [验收与限制](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md)

当前默认分支 `main` 保留经典版。要运行下图界面，请使用工作台分支。

## 新售前接手一份标书

招标方把验收条件放在了表格里。技术方案有 76 条要求，另有 3 条验收条件和 1 条授权要求。**只看技术文档，就会漏掉 4 条。**

[![按原件筛选，定位第 74 条，清除筛选后保留上下文](./docs/media/workbench-2.304/bid-review.gif)](./docs/media/workbench-2.304/bid-review.gif)

先按原件核对 80 条要求，单看服务验收表，再在技术要求里搜索 `#74`。清除筛选仍停在第 74 条，方便对照上下文、指定补证人。定位条款后仍需逐项复核。

[查看分步原图](./docs/media/workbench-2.304/README.md) · [投标核对指南](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/bids/README.md) · [历史产品片 · 76 秒](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/frontline/film.mp4)

## 团队如何一起跟单

| 岗位 | 打开项目先回答什么 | 留给下一位同事 |
| --- | --- | --- |
| 销售 | 公告值得跟吗？谁能引荐预算负责人？ | 公告原文、引荐路径、首访问题和跟进日期 |
| 售前 | 哪些条款有证明？哪一项还要澄清？ | 逐条响应、原件位置、补证人和复核结论 |
| 交付 | 客户签了哪一版？现场条件齐了吗？ | 已接手范围、退回原因、整改与复验记录 |
| 服务 | 这项支持在承诺范围内吗？续约前还有哪些风险？ | 服务依据、工单处理结果和续约待核事项 |

**带新人时，直接看她的判断依据。** 让新销售在首访前找出一条能接触关键人的路径，让新交付解释一条退回决定。主管能从同一笔商机回看证据和负责人，下一岗也能接着办。[岗位练习](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/coaching/README.md) · [交付与服务](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/service/README.md)

[![财务、法务、交付会签和客户签字分别核对](./docs/media/workbench-2.304/review.png)](./docs/media/workbench-2.304/review.png)

内部会签、客户签字、交付接手和回款凭据分开记录。上图为合成演示，审批通过不会自动对外发送报价。

## AI 在哪一步帮忙

- **发现项目**　按主题、行业和排除词跟踪已获准的公开来源。核对采购主体、截止时间、政策适用条件和公告更正后，由销售决定是否跟进。覆盖取决于来源许可和配置。
- **准备下一步**　结合项目证据和岗位经验整理首访问题、异议答复与补件建议。对客承诺、投标资格和最终签发由团队复核。
- **传递经验**　本地经验库默认可用。经审核的做法可以带上适用条件和原始出处。组织记忆可选接入 [MemOS](https://github.com/MemTensor/MemOS)，个人上下文可选 Memmy。感谢相关开源社区。[断网与回退验证](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/outage/README.md)

<a id="quick-start"></a>

## 快速开始

**工作台 2.304** 使用 `commercial-workbench`。准备 Node.js 22、npm 和 Python 3.11。以下命令在新目录安装依赖。

```sh
git clone --single-branch --branch commercial-workbench https://github.com/ChrisChen667788/antifomo.git antifomo
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

1. 按[团队启动指南](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r5/team-quickstart.md)建立独立数据库、创建空间和分岗账号，启动后端。
2. 在另一终端的仓库根目录运行 `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev`，打开 [本机工作台](http://127.0.0.1:3010/commercial)。星号只用于独立试用，已有团队可按空间 ID 启用。
3. 新空间初始为空。用一份获准的测试材料登记来源、认领商机、安排首访，再用另一岗位账号复核。模型和外部服务按需[单独配置](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/backend/README.md)。

**经典版 2.46.2** 位于 `main`，保留首访行动卡、采购更正与交付签收。[经典版启动指南](./docs/r5/team-quickstart.md)。两条产品线请使用独立目录和数据库。

## 工程与可信边界

Next.js 提供桌面和移动界面，FastAPI 校验团队身份与材料权限，LangGraph 编排多步任务，SQL 保存项目状态与修订。可本地部署，外接模型前请确认资料授权。图中均为合成记录，演示时长不代表真实工时。

[界面验收](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md) · [受控性能测试](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/capacity/README.md) · [后续重点](./docs/public-roadmap.md) · [参与贡献](./CONTRIBUTING.zh-CN.md) · [报告安全问题](./SECURITY.md) · [MIT](./LICENSE)
