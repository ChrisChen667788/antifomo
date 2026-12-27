# 本机交接与分项发布

**2.193.2 · 2026 年 12 月 18 日**　GitHub 与 ModelScope 的 `commercial-workbench` 是同一条商业工作台产品线。海报、视频、安装链接按平台处理。AtomGit 从 GitHub 取镜像。经典版分支不变。

## 安装或复演

日常启动按[团队版指南](../../r5/team-quickstart.md)操作。建议第一次使用只导入合成项目。安装归档按[依赖说明](../../r16/handoff.md)准备 Node 22、Python 3.11、本机匹配的锁定 wheel、字体和文档转换工具。无需安装 MemOS。以下命令仅适用于独立空目录。

```bash
set -e
out=$(mktemp -d)
zip="$out/workbench.zip"
python3.11 scripts/r15_handoff.py pack "$zip" --version 2.193.2
sha=$(shasum -a 256 "$zip" | cut -d' ' -f1)
python3.11 scripts/r16_native.py doctor "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/doctor.json"
python3.11 scripts/r16_native.py recover "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/recover.json"
python3.11 scripts/r16_native.py install "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/install.json" --destination "$out/accepted"
```

本次 GitHub 候选包 SHA-256 为 `0b2eee49adfe5ff9bee0582ecf0692e6fa79fa9633f270823a91a8f3f493264d`。重新构建后要比对实际输出。ModelScope 首页文件和媒体路径不同，不能沿用本包摘要。原生交接归档按白名单选取运行源文件和安装脚本，不含宣传片、外部模型、字体或依赖包。阅读全部截图和报告请使用完整仓库。自行构建算出的摘要仅便于复现，接收外部归档前应从可信渠道核对。

- [安装](install.json)核对归档、离线后端依赖、前端锁文件和新目录。[恢复与回退](recover.json)核对相同摘要。空库、恢复后和回退各完成七步，包含备份后撤销与中断隔离。
- [商用分支回归](final.json)记录测试文件、命令退出码和源文件摘要。仅用隔离数据库运行 `npm run check:commercial`，需全新测试用 PostgreSQL。不能连接业务库。微信相关文件及桌面鼠标测试继续跳过。
- [容量复演](../capacity/README.md)保留修复前后各轮，覆盖独立候选快照。无目标部署签收。两个 24 小时验证仍按要求延期。

## 按岗位核对

空间负责人在试点发布审阅页输入候选构建摘要。按销售、售前、交付、服务分别看经典、原生、CRM、跨设备、混合检索、组织记忆和扩围。缺回执、回执签名人与审阅者相同、证据范围不一致或已过期不能视作齐备。未建立真实评审目录时应显示待核或暂缓。工程演练不等于四岗的正式决定。

- [核验逻辑](../../../backend/app/services/commercial_release_review.py)按产品线、空间、试点、构建、范围和岗位匹配评审目录中的凭据。新版本不继承旧决定。
- [附加字段](../../../backend/app/services/commercial_release_controls.py)列出 CRM、移动与 MemOS 的逐项要求。CRM 只读确认、沙箱与生产权限分开。只有沙箱证据时标为「仅限沙箱」。关闭真实发布和跨设备功能，保留本地办理与未决清单。
- 组织经验另看[72 题的成本与误推](../memory/README.md)。未满足质量和成本条件时保持本地。按构建下载的脱敏决定单只用于复核，不能用来授予账号权限或启动连接器。

## 本轮复核

本机商业分支共执行前端 414 项、后端 1,527 项，全部通过。构建、静态检查、竞品监测和公开网址边界测试均退出成功。首次运行在同名交接项的按钮与详情之间定位不唯一，已限定测试点击详情摘要，保留两个入口和原有提交断言，完整重跑。核查订阅覆盖率时发现目录操作和缺口面板共用同一 React 标识，已分别加前缀并保留按版本重新加载的行为。静态检查的五条警告来自开发机上未纳入发布的旧片脚本。测试前后 1,632 个文件的校验摘要一致。该摘要、原生安装归档摘要、平台提交号和容量快照分别代表不同对象。
