# 2.156.1 与 2.156.2 原生商业工作台隔离交接

本演练用全新合成账号和独立 SQLite 库，验证两条可写路径。第一条从空库执行 Alembic 迁移，办理一单并生成当前候选的业务备份。第二条在另一套 Python 环境恢复它，应用备份后撤权清单，按赢单交付权限校验上次签发件，再在新空间办一单。只读归档单独核验。脚本不接受现有数据库、凭据或真实项目目录。严禁将演练中的迁移中断注入实际业务库。

## 收件核对

- 收到候选 ZIP 后，通过受信渠道另取包 SHA-256，再使用独立可信版本的 `scripts/r15_handoff.py verify`。不要用尚未核验的包内程序自证可信。先比压缩包摘要，再逐一核对包内 `CANDIDATE.json` 的文件摘要、迁移头、模板、依赖锁、交接说明和试点题材。
- 包含商业工作台后端、前端、静态资源、迁移、隔离测试、脚本、合成题材和执行计划。当前候选仅覆盖商业主线。开发机数据库、真实 .env、依赖缓存、浏览器记录、模型权重、中文字体、业务备份、技能插件、旧版工程和发布凭证均不在包内。候选打包器按目录及扩展名清单读盘，不依赖 Git 暂存。开发机已有或修改中的其他文件须另行审查。
- 需要两个独立的 CPython 3.11 虚拟环境。锁文件 `backend/requirements-r15.lock` 对应 macOS Apple Silicon，部署者另备该平台锁定的离线 wheel 目录。以锁文件安装，仅用原生能力，不安装 MemOS、Torch 或向量模型。通用 `backend/requirements.txt` 带可选组件，不能替代本次原生安装锁。
- 确保命令行能找到 LibreOffice 的无界面 soffice，以及 Poppler 的 pdftotext、pdffonts 和 pdftoppm。另备授权可用的简体中文字体目录，至少两份不同文件，含常规体和粗体，如 Noto Sans Hans。初次安装按系统要求核验字体。不要把个人主目录指为字体目录。演练会复制指定目录中的字体到隔离目录，回执仅登记摘要。
- 当前端独立验证时，另需 Node.js、对应 npm 版本及 `package-lock.json` 的离线依赖。前端模板 `.env.local.example` 仅含示例地址和开关，不复制任何现有 .env.local。核对 `package.json` 与 lock 匹配，在全新目录运行 `npm ci --offline --ignore-scripts --no-audit --no-fund`。本节下方的 Python 七步演练通过 TestClient 调用真实服务，未涵盖浏览器、新手独立操作、生产跨机或实际人效。

## 打包与复验

从已核准的候选源码根目录打包。以下命令生成一个独立输出目录，首条输出依次为 ZIP 摘要、迁移头和文件数，不覆盖旧包。

```sh
out=$(mktemp -d)
python3.11 -B scripts/r15_handoff.py pack "$out/candidate.zip" --version 2.156.1
```

如需封装 2.156.2，将版本参数改成 `--version 2.156.2`，并先准备发布审议说明、分项决议与 2.156.1 交接实测。清单中的版本是候选工作流编号，不会将源代码回退到过去版本。最终候选自身的验收回执写到包外，避免自引用。

交接时先设置 BUNDLE、EXPECTED_SHA256、WHEELHOUSE、FONT_DIR，分别指向包、另行核准的摘要、只含离线 wheel 的目录和字体目录。使用可信校验工具核对后，解到空目录再运行。若包、字体或解释器变化，重新生成全套记录。

```sh
python3.11 -B scripts/r15_handoff.py verify "$BUNDLE" --sha256 "$EXPECTED_SHA256"
out=$(mktemp -d)
unzip -q "$BUNDLE" -d "$out/application"
cd "$out/application"
for route in empty restored
do
  python3.11 -m venv "$out/$route"
  "$out/$route/bin/python" -Im pip install --no-index --no-cache-dir --no-input --disable-pip-version-check \
    --find-links "$WHEELHOUSE" --require-hashes -r backend/requirements-r15.lock
  "$out/$route/bin/python" -Im pip check
done
python3.11 -B scripts/r15_handoff.py rehearse "$BUNDLE" --sha256 "$EXPECTED_SHA256" \
  --empty-python "$out/empty/bin/python" --restore-python "$out/restored/bin/python" \
  --fonts "$FONT_DIR" --output "$out/rehearsal.json"
```

只接收一次性输出文件名。运行器重新解出每条路径的代码并建立单独 HOME、TMPDIR 和字体目录。子进程用 `-IB`，在 `config/r15-native.env.example` 基础上仅注入隔离路径和运行参数。主业务进程禁止 Python 网络连接，外部记忆关闭，真实中文双格式签发使用本地无界面转换。禁止运行微信桌面采集。结束或异常退出时销毁临时目录、测试账户和材料。只保存脱敏验收回执。依赖锁验证、两条恢复路径和七步脚本中任一未完成，均不能判交接完成。

## 数据和恢复边界

1. A 路在空库执行 `alembic upgrade head`，核验版本、外键、完整性。先对照题材 `scripts/fixtures/r15_pilot_pairs.json` 和七步脚本，再核实认领、核包、建卡、异人审阅、中文签发、交付接收和工单首响。办结记录要求逐步列明帮助次数。用商务签发回执、响应簿版本和 Word、PDF 摘要核对同版签发。
2. 通过 SQLite backup API 取得原库及两份签发件，记录应用、迁移头、附件、题材和签发版本。备份后模拟撤下一名成员，独立保留最新授权清单摘要。沿用 2.154.1 的恢复场景，在当前候选重新生成匹配快照。2.154.1 旧库已销毁，不能把旧压测回执充作备份。
3. B 路恢复前后均校验附件及库摘要，核对旧授权清单，再回放撤权。核对最新授权清单、上一单两份签发件摘要、版次及失权用户拒绝下载。赢单项目沿用已签承诺，原件核对走交接授权与备份摘要。原投标下载入口应保持 409，不能用恢复操作重新开放提交。通过后才办理新单。无法取得最新撤权清单、发生附加权限差异或缺项时，禁止接管。演练仅验证一笔受控撤权，实际迁移还须核准部署环境、备份保管、业务冻结和跨机授权回放。
4. 单独用 r5_workspace_archive.restore 和 open_reader 还原只读目录。读一条视图且写入失败仍缺可写业务库。再损坏一份 PDF，要求恢复前准确报错且不进入业务办理。
5. 故障分支以本次已办单包为安全原点，在隔离副本的下一条合成迁移中断。隔离该库，模拟向原作者求助一次。重新提取原应用，恢复原备份、回放撤权、复验签发件，再办一单。该故障升级保持未通过，不等同于任何历史正式版本的回滚认证。实际事故须从已签字的上个应用和同版本业务备份回退，保留故障副本，禁止在半迁移库上尝试继续办理。

## 交接签字

`paths.empty` 与 `paths.restored` 各需七步，`paths.rollback` 单列故障后的补救结果。两条路径生成各自的新商业单据，新标包的文件摘要不要求相同。恢复前后同一旧单据必须逐字节一致。回执中的 `independent_operator` 与 `release_approved` 固定为 false。如有 `engineering_observations`，它仅按分项审议口径汇总两条路径，固定 `independent=false`，每项摘要对该路径的完整 JSON 按键名排序、紧凑编码后计算 SHA-256。这里的 denied_downloads 是失权账号实际取得文件数，拒绝返回 403 不计作取得文件。不得把工程汇总用作独立部署证明。须由另一名部署者在新环境不求助原作者执行并独立签字，记录每步帮助、额外补救、未判项及重新验收状态，才能另议推广。四岗真人试用、目标部署容量和连续运行验收仍需各自证据。
