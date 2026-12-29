# 演示稿的选样、复审与个人偏好

[试用多方案选稿台、个人偏好与本地视觉复审](choiceboard.md)　支持退回条件、四层架构、独立选稿记录与可撤回的改判。

工作台默认保留本地选版与已有品牌。这里的素材筛选、双稿评审、个性化拟合和 MemOS 对照是本地命令。前端可以导入生成的 style.json。没有启用浏览器自动收集、个人记忆服务或后台训练。

## 选择先后顺序

1. 新材料先在外置盘准备特征。按 [本地学习操作说明](local-learning.md) 创建私有临时目录并设置 TMPDIR。以下命令均从仓库根目录运行。使用 Python 3.11 和后台依赖，不要替换用户已有的全局环境。
2. 挑选用户真正认可的模板。用可编辑格式做候选，锁定受众、事实、出处和未决条件。若关键条件在标题或图形中被弱化，先修复再比较。
3. 先浏览匿名候选，再核对作者。投票时区分整页偏好和排版偏好，后者要求两页标题相同。只从明确选择学习，打平、跳过、未作答、整页投票和脚本票均不进入版式模型。
4. 只有需要模糊搜索历史场景时才启用可选检索。复读历史经验不能替代本人确认。个人风格只按选定的受众与场景更新。

## 训练材料

用 LAB 表示现有私有实验目录。训练、验证、留出划分应与基线完全相同。如试跑用过排除清单，两轮均用同一清单。若没有试跑，删掉两行的 --exclude-from-test 参数。

~~~sh
python -m tools.slide_lab.curate --work "$LAB/features" --exclude-from-test "$LAB/pilot-ids.json" --out "$LAB/selection"
python -m tools.slide_lab.curate --work "$LAB/features" --exclude-from-test "$LAB/pilot-ids.json" --verdicts "$LAB/review.json" --out "$LAB/selection-2"
~~~

首次运行只对训练集做结构筛选。缺少显式字号是信息不足，不代表原设计质量差。单稿设定上限，按版式和字量分层取样。private/review.json 给出文稿摘要和物理页码。可手工标记 choice 为 approve、reject 或 pending，确认本人审核后把 confirmed_by_person 设为 true。在可信渲染器已有预览时也可调用 tools.slide_lab.shortlist.write_review，传入原队列、按摘要和页码索引的本地文件名与不含 EXIF 的 JPEG 数据，以及新 HTML 路径。页面内嵌私人图像，禁止上传。导出的 review.json 交给第二条命令。已确认的批次只从认可页提取正向统计。仅当对应分组有足够样本、验证与验收都达标时才替换原权重，详见 curation.json。验收集重复使用后不能作为全新独立测试。

## 实际渲染和材质试验

~~~sh
python -m tools.slide_lab.material --root "$ARTWORK" --root "$OBJECTS" --out "$LAB/surface"
python -m tools.slide_lab compare --input "$LAB/source.json" --fit "$LAB/selection" --out "$LAB/render" --inspect --use-palette --material "$LAB/surface/material.json"
~~~

--inspect 读取 Office 导出的原始 PNG，量化留白、重心、边距、弱对比笔画、过小细节及行距。出现新风险或下降超过 2 分时先尝试其他合格版式，合稿复审仍异常则整稿回滚。若原稿存在风险，保持原样时也需人工检查。图表和刻意的非对称构图可能触发误报。材质仅调整支持的原生分组图标的高光与阴影混色，不导出 PSD 图层、3D 网格或品牌原件。要求未锁定、无既有品牌、启用色板及可用光学参数。目标完整保留品牌时去掉 --use-palette 和 --material。

可选的视觉相似性实验使用本地 CLIP 权重目录。参考与待测路径均为 duel 命令生成的单侧目录，含 checks.json 与 page-N.png。仅加载可信本地权重，使用包含 CLIP 支持的 PyTorch 与 Transformers。查询保留完整画面，没有自动审美评分或自动批准。

~~~sh
python -m tools.slide_lab.visual_reference --gallery "$LAB/old/private/first" --trial "$LAB/new/private/second" --weights "$CLIP_PATH" --out "$LAB/visual.json"
~~~

## 同题复审和偏好模型

使用工作台的模型适配器或独立的作者会话准备两组候选。brief.json 为含 pages 的对象，每页只含 page、audience、question、body。两组答案分别为数组，每项只含 page、title、layout，无权改写正文。顺序从 1 开始。匿名页生成命令本身不发网络请求。不要将含个人信息的材料发给外部模型，也不要公开 private 目录。

~~~sh
python -m tools.slide_lab.duel build --brief "$LAB/brief.json" --first "$LAB/a.json" --second "$LAB/b.json" --out "$LAB/pair"
python -m tools.slide_lab.duel tally --key "$LAB/pair/private/key.json" --votes "$LAB/duel-votes.json" --out "$LAB/tally.json"
~~~

只将 duel.html 给有权阅读该内容的评审人。本人填写后点击「导出评审记录」。密钥映射文件 key.json 只含批次、题号、顺序、版式等核对信息，无模型凭据。它校验投票的一致性，不认证投票人的身份。每题只计最后一个选项。cues.json 是按原题顺序列出场景的 JSON 数组，可取 architecture、handover、tender、service、decision、acceptance、general。确认整批适用于指定听众才导入。每个操作系统账号维护独立的私有目录，示例的本地别名只做分区，不能作为跨用户安全边界。

~~~sh
mkdir -p "$LAB/prefs"
preferences() {
  python -m tools.slide_lab.personal --library "$LAB/prefs" --owner local01 --space demo --audience review "$@"
}
preferences record --key "$LAB/pair/private/key.json" --votes "$LAB/duel-votes.json" --cues "$LAB/cues.json" --confirm-human
preferences profile --cue tender --fit "$LAB/selection" --out "$LAB/tender-style"
~~~

偏好采用带正则化的 Bradley–Terry 两两比较模型，按场景和字数分组，单个分值最多修正 3 分，总分限制在 −8 至 8。应从未加权的基线拟合，每个批次重导时覆盖上一选择。导出后可在「设计与复审」导入 tender-style/style.json。使用 preferences forget --batch 加 24 位批次编号撤回原记录，再从初始配置重建风格并替换已导出副本。撤回不会修改已经交付的 PPT 或已下载的风格文件。

## 可选的 MemOS 试验

只在隔离试验中运行 [开源 MemOS](https://github.com/MemTensor/MemOS) 2.0.36 的 NaiveTextMemory 与 EnhancedBM25。源码目录摘要复用 scripts/acceptance/v4_memos.py 的固定值。设置 AF_TRIAL_MEMOS_SRC 为已核实源码的 src 目录，AF_SLIDE_MEMOS_DEPS 可指定隔离依赖目录。依赖说明见 [本地组件验证](../next/v4-local.md)。临时子进程不继承服务凭据，阻止常见 Python 网络及外部执行操作，结束前验证删除和重载。此限制不能代替操作系统沙箱。不会访问当前账号的 MemOS 云端、CLI 记忆或本机历史会话。

~~~sh
printf '%s\n' '"投标截止日期更正后，怎么核对授权原件"' > "$LAB/question.json"
preferences suggest --question "$LAB/question.json" --mode memos --strict
preferences suggest --question "$LAB/question.json" --mode dense --bge "$BGE_PATH"
python -m tools.slide_lab.experiment --bge "$BGE_PATH" --out "$LAB/benchmark"
~~~

question.json 仅填不含业务秘密的简短任务。检索词与去重后的通用场景说明会进入所选本地组件，不传递姓名、文件、原文、投票输赢或工作区名。建议只返回候选场景，不直接覆盖个人偏好。local 为字符及相邻字对检索，dense 为本地 BGE，hybrid 为两者排名融合，memos 为上游词项检索，combined 追加 MemOS 排名。无权重时不启用向量路径。组件不可用时保留本地路径，--strict 用于验证，遇到异常直接报错。实验中候选召回、设计选择、真人生产力是不同指标。

可用 python -m pytest -q tools/slide_lab 验证离线模块。工作台已有的正常生成与导出不依赖可选模型。
