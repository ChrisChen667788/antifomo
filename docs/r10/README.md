# 商机雷达试验 · 从行业词到团队收件箱

2026 年 11 月 28 日，在 R9 商业工作台 2.56 的本地分支上，用“知识库、知识图谱、知识检索”实测公开检索与采购渠道。赛道和来源可通过命令行指定。这是开发前的探路记录。现在可在团队版登记赛道、配置 worker 并查看认领项目的变化。[2.57–2.66 实现和验收](releases/README.md)。[2.57–2.62 各版任务、架构与放行条件](iteration-plan.md)

## 本轮实测

| 环节 | 输入和观察 | 对销售的含义 |
| --- | --- | --- |
| 免费搜索索引 | 对中国政府采购网、全国公共资源交易平台、北京市交易平台、深圳医保局四个域名做 8 条查询；360 返回重定向，Bing RSS 有返回但筛选后无目标域结果，DuckDuckGo 返回空结果或页面无法解析。8 条都记录为部分完成，合格 URL 为 0。 | 搜索结果为空时，团队仍可看到哪些入口访问失败，改看已登记的一手栏目。 |
| 全国采购栏目 | 直接读取中国政府采购网中央和地方公开招标栏目各 20 个标题，这两页未命中。中国政府采购网站内检索遇到访问限制；全国公共资源交易平台站内返回 20 行，首轮未核实结果链接；补充相对链接解析后，复测站点访问超时。 | 两页标题与一次站内检索不能估计全国需求。该轮普通栏目只为标题命中项读取详情。 |
| 定向栏目 | 西藏自然资源厅、河北工业大学两个栏目各扫描 20 条，分别在标题发现一条，再核对正文。深圳医保局从固定栏目按列表顺序读取 15 篇正文，找到一条仅正文含赛道词的采购意向。 | “智能监管相关服务”这类真正值得跟踪的项目，可能不会在标题写知识图谱。 |
| 团队接入 | 选取采样得到的深圳公告，用授权团队身份通过现有 HTTP 导入接口向临时数据库提交两次。首次新增 1，重复新增 0；收件箱读取 1 条，空间外访问收件箱和原文均为 403，正式商机数保持为 0。 | 销售可先认领并核实意向，留待有足够证据再立项。本次展示的是已有团队接口接收真实公告摘录的能力。 |

- [全部索引查询与服务响应](acceptance/search-index-sample.json) · [逐栏目、逐请求与证据摘录](acceptance/public-source-sample.json) · [按阶段、标的和期限分流的候选](acceptance/combined-sample.json) · [隔离团队入库回执](acceptance/team-handoff.json)。
- 五个栏目共检查 **95 条列表记录，读取 17 篇详情**。其中 3 条通过原页核验，1 条进入意向跟踪，2 条原公告已过响应期限，优先核查可投的候选为 0。主采样含 robots 在内共 30 个请求，另记 1 次复测超时。全国平台表单返回行数单列，未加入栏目分母。
- 来源选择存在先验信息。西藏、河北、深圳栏目经过公开研究选定，其中深圳栏目参考了已知公告。程序未接收任何公告详情 URL 作为发现输入。另挑了 3 个已核对的公告作为对照，实际重合 1 条。另两个北京平台的历史中标公告未被本轮搜索找到。样本日期和来源范围不同，无法由此计算行业召回率。[独立对照记录](acceptance/reference-notices.json)
- 来源回执只保存少量原文摘录、请求状态和校验值。未下载附件及逐包核对全部后续更正。分类器为软件赛道分别给出“主题命中”和“采购标的匹配”，原文不足时留给售前复核。

### 三个逐条核对的项目

| 公告 | 业务研判 | 团队下一步 |
| --- | --- | --- |
| [深圳市医保局智能监管相关服务采购意向](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13050968.html) | 正文第二项明确采购知识图谱与大数据筛查服务。预计 12 月采购，300 万元是含生物识别等内容的整个项目预算。12 月 2 日为意向公告期末。 | 销售跟踪后续正式公告；售前提前核实监管知识图谱范围、数据接入及分包方式。 |
| [河北工业大学 AI 知识库及资源中心](https://zbcg.hebut.edu.cn/cggg/0e05a9243646447ea4fabcefffd49245.htm) | 软件采购范围明确，预算 155 万元。原公告投标截止为 11 月 25 日 09:00，北京时间；在测试日已过期。 | 退出可投队列，观察结果公告、供应商和后续运维需求。 |
| [西藏自治区测绘院时空智能体研究项目设备采购](https://zrzyt.xizang.gov.cn/gk/gsgg/202611/t20261125_570567.html) | “大模型和知识库”属于上层研究项目，标的是 GPU 服务器、图形工作站等设备，原公告提交窗口截至 11 月 27 日。 | 软件团队标注为硬件采购，保留客户情报。 |

### 回归中修复的漏报

2.47 的已保存搜索会把同正文公告合组后的代表项写入个人比较基线。同一时刻、不同 URL 的公告可能因此漏掉一条。现按每个可读信号的 ID 和修订比较，再由普通检索界面合组展示。已有旧基线的用户首次重跑可能看到之前从未逐条确认的同文公告。[修复处](../../backend/app/services/commercial_r9_intake.py) · [确定性回归](../../backend/tests/test_commercial_r9_intake.py)

## 复跑

在仓库根目录执行。示例使用已安装后端依赖的 Python 3.11 环境；如路径不同，可换为该环境的 python。本地快照重放不会访问公告网站。采样器默认用第一个赛道词访问各官方查询表单，用全部赛道词筛选栏目。

```sh
p=backend/.venv311/bin/python
samples=docs/r10/acceptance

# 合并两条渠道的真实采样，按采样日判断是否仍可投。对照公告只在得到结果后比对。
"$p" scripts/r10_track_pilot.py \
  --term 知识库 --term 知识图谱 --term 知识检索 \
  --domain www.ccgp.gov.cn --domain www.ggzy.gov.cn --domain ggzyfw.beijing.gov.cn \
  --domain hsa.sz.gov.cn --domain zrzyt.xizang.gov.cn --domain zbcg.hebut.edu.cn \
  --index-receipt "$samples/search-index-sample.json" \
  --source-receipt "$samples/public-source-sample.json" \
  --references "$samples/reference-notices.json" \
  --as-of 2026-11-28T15:26:00+08:00 --output /tmp/anti-fomo-combined.json

# 创建临时团队、实际登录、授权来源、投递并读回；仅可选择已发现且有原文证据的条目。
"$p" scripts/r10_team_handoff.py --sample "$samples/public-source-sample.json" \
  --url https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13050968.html \
  --receipt /tmp/anti-fomo-isolated-inbox.json
```

**重新在线采样。** 下列命令各自访问公开来源，并将新回执写入临时目录。第一条采样内置的五个栏目及两个官方站内表单，第二条按给定域名发起主动索引查询。更换主题时，两条命令使用同一组词。站点限制、页面内容和公告阶段都会随时间改变。

```sh
"$p" scripts/r10_public_source_pilot.py --term 知识库 --term 知识图谱 --term 知识检索 \
  --output /tmp/anti-fomo-columns.json
"$p" scripts/r10_track_pilot.py --term 知识库 --term 知识图谱 --term 知识检索 \
  --domain www.ccgp.gov.cn --domain www.ggzy.gov.cn --domain ggzyfw.beijing.gov.cn \
  --domain hsa.sz.gov.cn --max-queries 8 --per-query 6 --timeout 24 \
  --save-index /tmp/anti-fomo-index.json --output /tmp/anti-fomo-index-classified.json
```

**验收范围。** 本轮只测单次公开数据采样、固定日期的候选判断与隔离团队接收。161 项后端回归通过，覆盖分类、限域检索、采样、修订、权限和既有雷达。[各测试套件计数](acceptance/regression.json)。团队网页配置、连续运行、新人采纳和提前发现天数仍需对应版本验证。微信公众号和桌面交互测试继续延期。
