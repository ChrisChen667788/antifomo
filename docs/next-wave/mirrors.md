# 四个平台的一次性发布核对

在有对应提交对象的开发仓库执行。参数是要核对的 GitHub 完整提交号，例如当前检出的发布提交。

```sh
python3 scripts/next_wave/verify_distribution.py "$(git rev-parse HEAD)"
```

可追加 `--output 新文件.json` 留下回执。命令只读取 Git 公开分支和本地对象，禁用终端输入，不会推送、改变镜像配置、计划下次检查或自动获取缺失对象。故障输出不回显 Git 错误原文。

- GitHub、GitCode、AtomGit 同时检查默认分支、main 和完整提交号。旧提交、新于基线的提交都记为不一致。relationship 用本地提交图区分 behind（远端落后）、ahead（远端领先）、diverged（已分叉）、same（相同）。没有本地对象、无法证明继承关系时记 unknown，不请求镜像写权限。比较时以指定推送基线为准，允许本地已继续开发。
- ModelScope 要求默认分支是 master、main 与 master 相同，并在本地对两个提交的完整树做差异检查。22 个既有的 README、说明文档和 LFS 适配文件按清单核对。新版实机图集另行逐字核对，只有将相对链接转换为指定 ModelScope 路径才算一致，文字、图片、文件模式和文件删除均不豁免。陌生文件、重命名和删除应用代码都无法通过。展示文件内容仍需发布者另行检查。
- 退出码 0 表示四个站点满足以上条件，1 表示至少一方不同或证据不足，2 表示本地基线或输出路径错误。未持有 ModelScope 提交对象时返回 unverified_tree。单个站点的连接错误不阻止核验其他站点。
- `python3 -m pytest scripts/next_wave/test_distribution.py` 覆盖默认分支错位、镜像滞后、主分支分叉、缺失对象、网络失败和独立 Git 仓库的代码差异。

这里核对源代码分发。流水线、安装包、数据库、运行中的服务版本和生产验收分别核查。
