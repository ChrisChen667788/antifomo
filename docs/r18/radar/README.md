# 2.199.1–2.204.2 商机核读与漏项回查

销售打开 **情报雷达 → 赛道监测 → 跨订阅核读**，选择有最新成功批次的订阅。在「软件核读」里先看软件、混合包和待核项，再抽查设备与订阅。切换到「查漏 · 未命中原文」可以核对同批已经读过、却没有命中订阅的原件。所有建议保留人工判断，查漏不修改订阅，不创建商机。

[查看设备与订阅分流](secondary.png) · [查漏清单](recheck.png) · [核读原文](proof.png) · [窄屏原文](proof-mobile.png) · [境外公告预检](public-preview.png) · [窄屏预检](public-preview-mobile.png)

## 从上一轮遗留项到产品选择

[旧样本](../../r16/2.163.3-radar/README.md)有两条误报，分别为文献组合订购、机房设备配套集成。上一轮可以标记风险，但表头和交付明细分行时，核读者仍需打开全文自行判断。从 [Stotles 的采购前机会与客户情报](https://www.stotles.com/platform)及 [BidStats 的采购前情报和提醒](https://app.bidstats.uk/pricing/)借鉴按信号分阶段复核的做法，把“首轮该读什么”“漏掉什么”“为何保留”拆开。国内核心路径继续使用登记来源、当前权限、原件修订和标包编号。

[欧盟 TED Search API](https://docs.ted.europa.eu/api/latest/search.html)强调采购分类有层级。[OCDS 字段规范](https://standard.open-contracting.org/latest/en/schema/reference/)区分标包明细、提问和响应窗口，[修订指引](https://standard.open-contracting.org/latest/en/guidance/map/amendments/)保留同一采购过程的多次发布。实际接入选用[英国政府公布的 Find a Tender 接口](https://www.gov.uk/government/publications/open-contracting)。先支持固定来源、最少字段和本地比对，未接入欧盟采集或供应商画像。

## 逐项验收

| 子版本 | 操作与通过条件 |
| --- | --- |
| 2.199.1 | 展开换行的「采购需求」后可定位正文原句。最多延续 64 行，资格、合同等章节会中止。占位语不充当标的。 |
| 2.199.2 | 按包号表头拆分 01、02 包，保留同版原文偏移量。一般序号与品目号不变成包号。 |
| 2.200.1 | 选择「后读 · 设备与订阅」核查组合订购、设备及附随集成。仅有单件设备或附件待查仍保留。 |
| 2.200.2 | 「设备中含软件」可看到软硬件同包线索。原文另有定制、模型部署或软件交付时回到先读。 |
| 2.201.1 | 命令行从固定 HTTPS 端点读取单页，最多 100 条、4 MiB。阻断任意地址、重定向和超量响应，不下载附件，不输出联系人。 |
| 2.201.2 | 用 relatedLot 对应采购分类。仅项目级 CPV 另列。未能对应的明细计数告警，不绑定其他标包。 |
| 2.202.1 | 同一采购过程和包号比较版本。撤销、结果、更正优先，新版未列旧包时提示复核。相同发布编号与包号出现冲突整批拒绝。 |
| 2.202.2 | 提问、响应时间分别换算北京时间。时区缺失时保留待核，冲突、过期或仅提问截止分别提示。 |
| 2.203.1 | 编辑及以上角色在「赛道监测 → 英国公告预检」选一至两份精简 JSON。文件在浏览器内解析，每份最多 512 KiB，切后台清空。陌生字段及非法链接格式拒绝。 |
| 2.203.2 | 按包级 IT 分类、软件交付文本、仅项目分类和其他采购筛选。可只看多版本或更正，并从固定域名回到官方公告。 |
| 2.204.1 | 「查漏」只核对已读未匹配、仍能访问的当前修订，最多 200 件。跨订阅已命中和明确排除的记录不重复计入。地区、阶段和排除词仍有效。核对原文或转岗位协作需走已有授权。 |
| 2.204.2 | 招投标系统报名、开标等操作性提及单独去噪，保留采购系统本身的开发需求。缺通用公告标题时，按明确邀标正文和行业、标的联合证据补入人工复核。 |

## 国内真实公告对照

2026-12-18 使用既有受限网络读取器，按目录顺序各取前 20 条，保留 TLS、robots、域名、路径及字节预算。读取[中央第一页](https://www.ccgp.gov.cn/cggg/zygg/gkzb/)、[地方第一页](https://www.ccgp.gov.cn/cggg/dfgg/gkzb/)、[河北工业大学](https://zbcg.hebut.edu.cn/cggg/)及[中央第二页](https://www.ccgp.gov.cn/cggg/zygg/gkzb/index_1.htm)、[地方第二页](https://www.ccgp.gov.cn/cggg/dfgg/gkzb/index_1.htm)共 100 份。与历史 249 份及本轮前页按正文哈希去重，剔除 46 份重复，新增 54 份。目录滚动会改变结果。按公告正文计，转载的不同正文可能是同一项目。

使用「AI 与业务系统建设」「数字化建设与基础软件」两套词表。旧样本沿用此前标签。新增样本由本轮根据公开正文复核，明确软件平台建设、升级或技术服务且有响应路径列为有效。只有摘要、需另看附件才能判断的 5 条不参加分类指标。没有真人双盲评审。下表的三项计数依次为 **有效命中 / 误报 / 漏报**。

| 样本 | 初次观察 | 最终词表匹配 | 先读加查漏回放 |
| --- | --- | --- | --- |
| 历史 249，18 有效、179 无关 | 18 / 2 / 0 | 18 / 2 / 0 | 18 / 0 / 0 |
| 新增首页 40，4 有效、34 无关 | 4 / 1 / 0 | 3 / 0 / 1 | 4 / 0 / 0 |
| 新增第二页 14，1 有效、10 无关 | 0 / 0 / 1 | 0 / 0 / 1 | 1 / 0 / 0 |

- 历史[外文文献组合订购](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261215_27884703.htm)和[机房设备](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261215_27882709.htm)移入后读，未删除。按本版两词表所有命中计，首轮 26 份降到 24 份，含需查附件、过期或跟踪材料。假定每份 4 人分钟，首轮由 104 降至 96 人分钟。读完后读队列仍需相同总工时。此前 21 份记录已排除部分非销售阶段，不能与 26 份直接比较。
- 首页[食材采购](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_27906853.htm)因网上投标的管理系统误入。去掉这类词后，[税收平台升级](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_27907297.htm)也失去原先的巧合命中，需由平台升级与内部数据归集证据补回。后读页面唯一有效的[通关资讯平台技术服务](https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_27905725.htm)首次漏掉，补充行业与正式邀标联合条件后恢复。
- **末列是看过样本并修正后的回放。** 初次观察也分两次读取，期间修正过规则。新增样本没有足够多的独立阳性，不能推出未来零误报或零漏报。附件、未采集内容、实际销售转化与人工工时均未验证。

[初次命中摘要](initial.json) · [新增样本标签](labels.json) · [公开网址和逐条回放](public.json) · [离线重算](recount.py) · [结果与分母](results.json)

## 英国接口与复现

[接口实读汇总](fts.json)含 100 条发布和 172 个标包，按浏览器相同逻辑分为 9 个包级 IT 分类、1 个软件交付文本、1 个仅项目分类和 161 个其他采购。只验证适配，未评价英国项目有效率或跨境准入。文件指纹不证明来源真实性。仅在获准使用公开数据时运行采集命令，核实新公告前不进入团队业务库。

```sh
python3 docs/r18/radar/recount.py | cmp - docs/r18/radar/results.json
(cd backend && WECHAT_AGENT_AUTO_START=false .venv311/bin/python -m pytest -q \
  tests/test_r18_radar.py tests/test_r17_screening.py tests/test_r16_topics.py \
  tests/test_r16_radar_quality.py tests/test_r15_reasons.py tests/test_r15_manifest.py \
  tests/test_commercial_track_candidates.py tests/test_commercial_track_handoff.py tests/test_r10_track_scan_window.py)
npx --no-install vitest run src/components/commercial/{r18-fts,r17-screening,track-work,track-reasons,sector-rules}.test.tsx
node scripts/r18_radar_ui.mjs

# 以下为可选实时读取，输出到本地忽略目录，需指定新文件名
mkdir -p output/r18/radar
backend/.venv311/bin/python scripts/r18_radar_study.py --capture latest.json --page 1
(cd backend && .venv311/bin/python -m app.services.commercial_track_fts --limit 100 --output ../output/r18/radar/uk.json)
node --experimental-strip-types scripts/r18_fts_report.mjs output/r18/radar/uk.json
```

原始正文、联系人与附件不随仓库分发。离线脚本可复算计数，完整逐篇重跑需原时间点本机缓存和标签。浏览器截图为合成场景，使用独立临时库、模拟账号及键盘操作。[6 张截图的页面宽度和异常记录](radar.json)覆盖桌面 1440 与窄屏 390 CSS 像素。

本轮以上九组后端测试共 85 个用例通过，五组前端测试共 24 个用例通过。TypeScript 和改动文件 ESLint 校验通过。六个无头浏览器检查均无横向溢出，未运行微信公众号或桌面采集器测试。
