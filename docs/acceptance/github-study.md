# GitHub 项目首页设计复核

目标是让第一次接触项目的销售经理能判断是否值得试用，让售前能沿着一份真实公告继续核实，让工程师能判断哪些功能适合在本地验证。

## 两版原稿的取舍

对照同一分支的 [短版](https://github.com/ChrisChen667788/antifomo/blob/e79d774/README.md)、[多图版](https://github.com/ChrisChen667788/antifomo/blob/e44181e/README.md) 和 [早期图册](https://github.com/ChrisChen667788/antifomo/blob/2fc9494/README.md)。短版只有 5 个二级标题、3 处图片引用，去安装很快，判断交付质量却要多次跳转。多图版有 13 个二级标题、32 处图片引用，缺少折叠层，第一次阅读要经过多代界面和重复的历史成绩。统计对象是 Markdown 中的图像引用，同图复用也计次。

保留所有原有主流程、实机图、可下载样件、影片和历史基准。首屏先说用户及交付物，下一屏给出真实检索，重要业务问题旁保留一张大图。旧界面与支线、历史测试、详细说明放入可展开区。把移动端原图放在独立图册，避免把手机和桌面缩到同一高度导致无法阅读。

## 同类项目与上下游的实查记录

以下是对公开 README 信息组织的观察和设计选择。没有用星标数估算销售转化。

| 项目 | 读者容易找到的内容 | 在 Anti-FOMO 的取舍 |
|---|---|---|
| [Frappe CRM](https://github.com/frappe/crm#readme) | 封面后有体验入口，线索列表、详情、邮件和通话各有画面 | 将检索、资格判断和交接拆开，保留独立原图。没有开放试用租户时给本地复现路径 |
| [Twenty](https://github.com/twentyhq/twenty#readme) | 定位、使用路径与分主题图片衔接 | 稳定版、预览版、技术入口分开。按读者选择入口，不在首屏堆部署命令 |
| [ERPNext](https://github.com/frappe/erpnext#readme) | 使用动机、业务模块、自托管分别组织 | 将交付件和业务判断放在架构前面，财务示例同时说明币种和试算条件 |
| [Odoo](https://github.com/odoo/odoo#readme) | 应用入口简洁，跨模块导航直达 | 岗位导航共享固定锚点，同时保留一条可读完的示例路径 |
| [Plane](https://github.com/makeplane/plane#readme) | 功能、安装、截图和文档分层 | 首屏图和完整图库分工，手机原图、调试场景放在图册 |
| [Dify](https://github.com/langgenius/dify#readme) | 用能完成的工作来组织编辑器截图，快速上手在前 | 图片说明讲“谁要判断什么”，附复现步骤和接手人，避免图名仅重复功能名 |
| [RAGFlow](https://github.com/infiniflow/ragflow#readme) | 强调资料处理与引用依据，更新记录单列 | 真实采购给公告号，标书给原件定位，迭代细目从首页移到逐版记录 |
| [Open WebUI](https://github.com/open-webui/open-webui#readme) | 安装方式和故障处理有直接入口 | 最小本地路径优先，BGE、MemOS 和推理运行时独立说明 |
| [GraphRAG](https://github.com/microsoft/graphrag#readme) | 快速开始、使用指导和版本边界可分别查阅 | 给出小样本模型对照与未验证条件，保留本地词法路径 |
| [Unstructured](https://github.com/Unstructured-IO/unstructured#readme) | 安装与输入处理演示分开 | 文件输出、转换引擎、页数校验和样件分开陈述 |
| [Maxun](https://github.com/getmaxun/maxun#readme) | 先说明采集任务再进入使用方式 | 公开雷达展示查询输入、读取上限、筛选结果和原文，避免把首屏条数写成已发现商机数 |

## 验收方式

遵循 [GitHub README 链接规则](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes)，同一分支的截图和文档使用相对链接，经典版和稳定版使用明确分支。每张图能打开原图，中英文指向相同回执。检查两种语言的标题锚点、相对文件、图片文件头、桌面和窄屏渲染。图册只展示运行中界面。模拟业务、真实公开信息、工程负载与真实客户成果分别标注。
