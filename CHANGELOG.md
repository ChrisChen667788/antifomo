# Anti-FOMO · 重要更新 / Release highlights

商业工作台源码在 `commercial-workbench`。`main` 继续提供经典版 2.46.2。两条分支独立部署。 [工作台](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.md) · [经典版指南](./docs/r5/team-quickstart.md) · [早期完整变更记录](./CHANGELOG.archive.md)

## 2.304 · 2026-12-26　跨岗位工作台体验

- **销售**　看清客户引荐路径，商机速览、跨页返回与撤销筛选保留工作位置。
- **售前**　按原件核查条款，定位长标书中的具体要求并回看上下文，区分已读、已分工和已复核。
- **交付与服务**　并排核对会签、客户签字、交付接手和回款凭据。窄屏切换流程时保留当前项目。
- **管理员**　区分无权、空数据与加载异常。新增成员权限操作回焦和主题撤销。增强并发晨报的文本复用，音频生成期间释放写事务。

[实机图册](./docs/media/workbench-2.304/README.md) · [验收与已知限制](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md) · [体验对照](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/comparison.md)

## 2.302.2　投标、客户决策、履约与岗位练习

把标包逐项响应、客户行动、服务复验和岗位带教放在一次项目交接中检查。[版本记录](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/release/README.md)

## 2.252.2　组织与跨区域协作

增加组织授权、资源排班、非标商务会签、跨班交接及中英协作。[职责与地区边界](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r21/README.md)

## 2.193.2　商机发现与签发性能

按行业主题从获准的公开来源发现项目。该批次的签发件 ZIP 下载，在本机隔离样例、相同内容校验下，三次串行诊断每次从 **282 条 SELECT 降至 40 条**。此数字仅说明数据库查询数的变化。[测量方法和原始记录](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/capacity/README.md)

## 2.46.2　经典版

保留首访行动卡、采购更正核查、证明补件和交付签收。[使用经典版](./docs/r5/team-quickstart.md)
