# R32 · GitHub、ModelScope 与 AtomGit 首页改版依据

2026-12-26 按提交号核读十份公开 README。只比较源码中的信息顺序、演示和导航，未测转化率。产品操作对照另见[四项同题评审](./comparison.md)。

## 读者先要判断什么

**这套工作台能帮我接手哪一单，能看到哪些依据，如何跑出同一页面？** 首页按这个顺序组织。先看双端实机封面，再用 动图展示如何从 80 条标书要求中定位目标条款，随后给出角色分工、精选原图和部署入口。技术细节、完整验收与历史版本保留可追溯链接。

## 十份固定版本的取舍

| README 源码 | 可复核的做法 | Anti-FOMO 的选择 |
| --- | --- | --- |
| [Dify](https://github.com/langgenius/dify/blob/85d663b363fb1197e08261872549cd51fdb52b78/README.md#L1-L55) | 首段给出试用、自部署和文档入口，工作流用一张工单讲清分派与复核。 | 开篇点明四个岗位和要做的决定，给出看演示、启动、读文档的路径。 |
| [Twenty](https://github.com/twentyhq/twenty/blob/b2182fd7938659c5678b0affb13f76d403f9684c/README.md#L11-L37) | 浅深色封面后解释选用理由，再分流云端与开发者。 | 用桌面和移动端应用截图组成一张宽幅封面，分支选择用可复制文字保留。 |
| [Frappe CRM](https://github.com/frappe/crm/blob/033a9e2fec183464ded75f2f28e14ac5aa95ed0c/README.md#L16-L75) | 主图后列商机动作，更多截图收在折叠区。 | 首屏只选代表场景，原图另建图廊，避免依赖平台对折叠标签的支持。 |
| [LobeHub](https://github.com/lobehub/lobehub/blob/19ad285fd2c7012d1b4bf170e22e0ff28661c5a8/README.md#L103-L196) | 用入职、首项任务和回顾串起功能。 | 让新人沿同一笔机会看到销售确认、售前补证、交付签收与服务复验。 |
| [RAGFlow](https://github.com/infiniflow/ragflow/blob/03efdff6e74dd460f9ddf7f9defcb1b4100a6167/README.md#L74-L95) | 演示紧邻启动入口，近况摘要另链完整记录。 | 动图只演示一项定位任务。首页只列重要变化，小版本留在归档。 |
| [n8n](https://github.com/n8n-io/n8n/blob/9afb6e50e2a942f10a6cd2a9fb1f402a9c0e50fd/README.md#L1-L34) | 从截图到能力摘要，再到启动命令，总共 34 行。 | 把最短可执行路径放在技术细节前，明确启动成功后去哪里。 |
| [Open WebUI](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/README.md#L5-L42) | 多语导航、演示动图与安装说明相邻。 | 中英文互链，动图另配文字步骤和静态原图。减少首屏徽章。 |
| [AnythingLLM](https://github.com/Mintplex-Labs/anything-llm/blob/14df84ade8d8e830a5f1b15e99245c87d312e586/README.md#L183-L246) | 自托管、开发、遥测和外部连接分节。 | 说明默认本地经验库、可选 MemOS 与外部模型的边界，避免误读为全部离线。 |
| [Documenso](https://github.com/documenso/documenso/blob/1af80278910157ec04783552cfeafd2ce017fbad/README.md#L1-L20) | 一句定位后直达文档、问题和路线图。 | 把产品说明、已交付证据和计划分开，读者能按目的直达。 |
| [Flowise](https://github.com/FlowiseAI/Flowise/blob/9291856d1ea4a4ceea9f8fef8ce14f4f6c81e8eb/README.md#L16-L39) | 该快照把归档提示置于演示和快速启动之前。 | 借鉴状态提示的位置。明确工作台与经典版各自入口，勿把经典版标成已归档。 |

## 三站发布验收清单

以下是复查方法。每个平台分别记录分支、提交号、实际显示结果与未验证项。

1. **从默认页找对版本。** 匿名打开仓库，按页面指引进入 `commercial-workbench`，核对版本、克隆命令和分支。经典版入口单独标注。镜像同步后再核对目标分支和资源文件，不能只看推送回执。
2. **中英文讲清同一件事。** 从中文进入英文再返回，核对版本、安装前提、角色产出与样本口径。图片禁用时，正文仍能说明目标、结果和下一步。
3. **看得清也点得开。** 分别检查窄屏与桌面宽度、浅深背景。封面无裁切，图廊原图能独立打开，动图能解码并看清定位前后。若平台只显示首帧，静态图与文字仍能复现操作。
4. **数字有出处。** 80 条为合成演示量，定位成功不等于整份标书已复核。截图不得暴露真实客户或密钥。只保留大版本、重要能力及可追溯的性能变化，性能对照需列环境、样本和基线。
5. **从首页走到工作台。** 用干净目录按说明启动隔离实例，验证登录后能到 `/commercial`，区分空库与演示数据。逐项打开指南、许可证、验收和历史记录，检查三站相对路径。
