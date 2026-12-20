# 2.252.2 本地工程验收

本地候选为六个业务里程碑的共同快照。商业工作台基线 2.246.2，数据库沿用仓库现有迁移。npm 的历史包版本不用于判定业务里程碑。请以源代码提交、候选清单与摘要为准。

## 最终结果

2026 年 12 月 20 日在本机运行商业工作台检查集，前端 139 个测试文件中的 513 项、后端 281 个文件中的 1,719 项全部通过，两组 Node 检查分别通过 4 项与 5 项。ESLint 无错误，Next 生产构建通过。检查前后 1,789 个文件的内容摘要一致。按约定排除 34 个含微信公众号相关内容的测试文件及两个 Node 组。没有将排除项记作通过。

修复了英文邮件选项的状态函数命名，路由矩阵改用公开 OCID 示例且新增非公开编号和写入拒绝测试。英国历史长包号改成仅供核对的代号，取样时失败的原始成绩继续留档。修复后重跑完整检查和安装演练。前端五条警告来自工作树内既有、未打包的影片工程。

## 如何看结果

- [全量记录](verified.json)列出实际选中与排除的文件、各步骤返回码及前后代码摘要。范围为商业工作台检查集。用户延后的微信公众号、桌面鼠标操作和连续 24 小时运行均不在范围内。终端中旧版未跟踪视频工程产生的五条 ESLint 警告与本次工作台文件无关。
- [空目录安装](install.json)和[恢复演练](recover.json)均在当前机器的临时目录完成。安装时确认 Python 3.11、Node 22、锁定的依赖和两份字体。恢复演练的空库、还原、回退各包含 7 个既有业务步骤。同时验证只读限制、损坏副本隔离与过期授权拒绝。该演练没有逐一覆盖所有新增对象的跨机迁移。
- [安装后再测](installed-cases.json)直接使用刚安装的源文件、依赖和 Python 环境，以临时数据库重跑 34 项后端、19 项前端新用例。与主回归重叠，不重复加总。覆盖项目撤权、代岗、工作时段冲突、退回、会签、冻结服务时间、操作卡撤销、地区与伙伴办理等。
- [并发授权](../people/contention.json)在 SQLite 和 PostgreSQL 各进行六轮同版竞争。96 个不同写请求中 12 次成功、84 次版本冲突，成功重试 12 次未增加版本。
- [跨岗位演练](../promises/contract.json)另外以隔离的真实 API 逐步推进项目。模拟岗位反馈为“未见变化”。可验证可追溯性与撤销，不提供人员生产率或投资回报结论。
- [浏览器检查](../global/report.json)在本机隔离服务下完成，临时账号、合成情报、模拟剪贴板。产品页面只访问本地前后端。截图不加文字或标注。[离线图集检查](offline.json)分别在 1440×990 浅色和 390×844 深色窗口打开 18 张原始图的中英说明，检查原图尺寸、关闭、切换及页面宽度。
- [新加坡演练](../global/sg.json)检查 37 组交接案例的中、英、双语格式与时点。英国[两批公开索引](../channels/public.json)与[沿革比对](../channels/history.md)是两种口径。28 次沿革请求中 26 个完成比对，1 个因早期包号异常进入人工核对，另 1 个遇限流。修复包号兼容后已在[脱敏重建](../channels/labels.json)中复算，未联网复验。官方附件、资格判读、真人团队试点与正式伙伴系统操作均未验收。

## 本地复核

在完整源码根目录运行以下命令。离线复核无需连接任何外部服务。校验脚本读取本版本的文件清单，不适用于后续已修改源码的工作区。

```sh
python3.11 docs/r21/release/verify.py
python3.11 docs/r21/channels/compare.py | diff -u docs/r21/channels/comparison-summary.json -
python3.11 docs/r21/channels/check_comparison.py
```

如同时持有原生候选包，可用下列命令将其中 1,928 个文件逐一与源码对照，清单文件另计。校验通过后再执行解包和安装。源码压缩包附完整文档与截图，原生候选包按白名单收录运行工程、测试和特定文档。原生候选还需要本地工具、依赖目录与字体，不包含虚拟环境、私钥、客户数据或已登录的账号。

```sh
python3.11 docs/r21/release/verify.py /path/to/Anti-FOMO-commercial-native-2.252.2.zip
python3.11 docs/r21/release/bundle.py output/r21/Anti-FOMO-2.252.2.html
node docs/r21/release/check-gallery.mjs output/r21/Anti-FOMO-2.252.2.html
```

重新安装请用全新临时目录及匹配本机的 wheels、字体、已缓存的 npm 依赖，勿指向现有服务目录。安装示例使用完整源码中的脚本。首次运行前参见[团队引导](../../r5/team-quickstart.md)。原生安装脚本不提供生产托管、身份同步或正式发布授权。

```sh
work=$(mktemp -d)
archive=/path/to/Anti-FOMO-commercial-native-2.252.2.zip
digest=$(python3.11 -c 'import json;print(json.load(open("docs/r21/release/install.json"))["archive_sha256"])')
export WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1
python3.11 scripts/r16_native.py install "$archive" --sha256 "$digest" --wheels "$WHEELS" --fonts "$FONTS" --output "$work/install.json" --destination "$work/accepted"
python3.11 scripts/r16_native.py recover "$archive" --sha256 "$digest" --wheels "$WHEELS" --fonts "$FONTS" --output "$work/recover.json"
(cd "$work/accepted/source" && node_modules/.bin/vitest run src/components/commercial/r21-*.test.tsx)
(cd "$work/accepted/source/backend" && DATABASE_URL="sqlite:///$work/temporary.sqlite" "$work/accepted/empty-env/bin/python" -m pytest -q -p no:cacheprovider tests/test_r21_*.py)
```

复跑完整项目检查需要仓库依赖、Node 22、backend/.venv311 和全新临时 PostgreSQL。请使用专用空实例，测试会写入并清理测试数据库。禁止使用生产连接。可阅读[结果摘要](evidence.json)，每项业务的独立试用步骤见[目录](../README.md)。

```sh
export WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1
export COMMERCIAL_TEST_POSTGRES_URL="${ISOLATED_POSTGRES_URL:?set an empty scratch database}"
export COMMERCIAL_CHECK_OUTPUT="output/r21/recheck.json"
export COMMERCIAL_CHECK_PROVENANCE=1 COMMERCIAL_CHECK_GROUPS=4 NEXT_DIST_DIR=.next-r4-check
npm run check:commercial
```
