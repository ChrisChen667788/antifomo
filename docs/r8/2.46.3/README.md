# 2.46.3 · 商业工作台视觉补丁

这一版安排在 2.46.2 与下一个业务里程碑之间。三个改动分别服务于登录识别、商机档案导航和空工作队列的下一步。

| 入口 | 设计与用途 |
|---|---|
| 浏览器标签、登录、工作台侧栏 | 沿用 Anti-FOMO 原有的双弧雷达标记。标签页使用适合小尺寸的图形，登录页和侧栏保留产品名称。 |
| 商机档案 | 概览、售前投标、交付服务、资料历史各有对应的分区图标。保留文字标签和操作控件；手机选择器显示当前分区。 |
| 工作队列 | 在默认分组读取成功，且当前可见商机、探索候选和行动分派均为空时，显示商机资料夹与「查看情报雷达」入口。筛选无匹配、权限错误和加载中分别保留原有状态。 |

资料夹由 ImageGen 为本项目生成，保留蓝色封面、资料页与夹子的轮廓，以带透明通道的 WebP 随应用提供。两套主题共用同一素材，窄屏减小显示尺寸。配图使用空替代文本，队列状态与下一步由可读标题和原生按钮表达。分区图标沿用项目现有的 Fluent System Icons 体系。[界面配图（WebP）](../../../public/commercial-art/project-folder.webp) · [图标许可](../../../public/licenses/fluent-system-icons-MIT.txt)

## 实际页面

![默认工作台的空队列、资料夹配图和情报雷达入口](empty-light-1366.png)

- [登录与品牌标记](login-light.png)
- [桌面浅色工作队列](empty-light-1366.png) · [桌面夜间工作队列](empty-dark-1280.png) · [手机空队列](empty-light-390.png)
- [桌面商机分区](project-sections-light.png) · [手机夜间分区切换](project-sections-dark-390.png)

截图来自生产构建、隔离团队账号和合成项目。浏览器回放核对登录标记和侧栏标记使用同一 SVG，浏览器同时提供 ICO。桌面与手机均可从空工作队列用键盘打开情报雷达；有记录和筛选无匹配时均不显示队列插图。六张图对应的文档宽度都没有超出视口。[实机回执](browser.json)

商业工作台回归通过前端 196 项、后端 954 项以及两组共 9 项 Node 测试。检查包含 ESLint、Next.js 生产构建及临时 PostgreSQL 实例。[商业回归回执](regression.json)

## 复跑

从仓库根目录运行。脚本会使用独立工作目录、临时数据库和无头 Chrome，截图保存在回执旁边。微信公众号与桌面鼠标测试继续延期。

```sh
R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs /tmp/anti-fomo-2.46.3/browser.json --visual-assets
```
