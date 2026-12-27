"""Static discovery and explicit dispatch for Anti-FOMO review tools.

No business modules, entry points or remote help are loaded for discovery.
"""

import json
import os
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
DOCS = SCRIPTS.parent / "docs" / "next-wave"


@dataclass(frozen=True)
class Tool:
    key: str
    area: str
    goal: str
    tags: str
    doc: str
    usage: tuple[str, ...]
    caution: str = ""
    network: bool = False
    writes: bool = False
    acceptance: bool = False

    @property
    def path(self):
        root = SCRIPTS / "acceptance" if self.acceptance else HERE
        return root / (self.key + ".py")

    @property
    def command(self):
        return self.key.replace("_", "-")

    def info(self):
        return {
            "command": self.command,
            "area": self.area,
            "goal": self.goal,
            "script": self.path.relative_to(SCRIPTS.parent).as_posix(),
            "guide": "docs/next-wave/" + self.doc + ".md",
            "may_connect": self.network,
            "may_write": self.writes,
            "caution": self.caution,
            "usage": list(self.usage),
        }


# Adding a file does not register it. Add a reviewed descriptor and dispatch
# test here before offering any program through this entry point.
TOOLS = (
    Tool(
        "handoff",
        "销售协同",
        "代岗接单、逐条退回与归还，提醒跨岗位重复联系",
        "工单 责任 交接 接触 代班 到期 销售 售前 服务 contacts owner",
        "handoff",
        (
            "example {snapshot,journal,contacts}",
            "handoff --space UUID --project UUID --snapshot FILE --journal FILE [--simulate-at ISO]",
            "contacts --space UUID --project UUID [--project UUID ...] --snapshot FILE --hours 1..720 [--simulate-at ISO]",
        ),
    ),
    Tool(
        "sales_bridge",
        "销售协同",
        "从已确认的本机工作台只读核对负责人商机、沉默回访与预测基线",
        "回访 预测 负责人 名单 本机 授权 快照",
        "sales-bridge",
        (
            "--port PORT --space UUID --actor UUID --prepare",
            "--port PORT --space UUID --actor UUID --pin UUID",
            "--port PORT --space UUID --actor UUID [--contacts FILE] [--baseline FILE --closing UUID] [--opening UUID --cutoff ISO] [--reasons FILE] [--thresholds FILE]",
        ),
        "只连接受信任的本机端口。会话凭据只在终端隐藏输入。",
        network=True,
    ),
    Tool(
        "forecast_silence",
        "销售协同",
        "筛选客户沉默和超期未跟进商机",
        "漏跟进 销售 联系 联络 客户跟进 管道 线索 停滞 pipeline",
        "forecast",
        (
            "--pipeline FILE --contacts FILE --space UUID --project UUID [--project UUID ...] --captured-at ISO [--zone IANA] [--thresholds FILE]",
        ),
    ),
    Tool(
        "forecast_review",
        "销售协同",
        "对比期初与期末销售预测，复盘商机输赢原因",
        "预测偏差 销售 复盘 漏斗 快照 赢单 丢单 归因",
        "forecast",
        (
            "--opening FILE --closing FILE --space UUID --baseline UUID --cutoff ISO [--reasons FILE]",
        ),
    ),
    Tool(
        "regions",
        "商机雷达",
        "多地区 TED 采购检索、CPV 筛选与覆盖日历",
        "公开 商机 标讯 公告 海外 欧盟 招投标 分页 恢复",
        "regions",
        (
            "plan FILE --country AAA [--country AAA ...] --cpv CODE --start DATE --end DATE [--skip-date DATE ...] [--pages N] [--limit N]",
            "status FILE",
            "review FILE [--include CPV ...] [--exclude CPV ...]",
            "pause FILE",
            "run FILE --confirm DIGEST [--requests 1..4]",
            "resume FILE --confirm DIGEST [--requests 1..4]",
            "retry FILE --confirm DIGEST --cell AAA/YYYY-MM-DD",
        ),
        "plan 新建检查点，pause 更新。run、resume、retry 会联网并更新进度，需手动提供本次确认串。status、review 只读。",
        True,
        True,
    ),
    Tool(
        "radar_recheck",
        "商机雷达",
        "复访中国政府采购网，核对公告迁移和正文变化",
        "中国 境内 标讯 公开渠道 政采网 营销 线索 CCGP",
        "radar",
        ("--recheck-first 1..5", "--compare-location 1..48 --candidate URL"),
        "读取公开政府采购网站，不自动跟随迁移。",
        network=True,
    ),
    Tool(
        "radar_quality",
        "商机雷达",
        "复盘有效线索率、盲评和人工筛选成本",
        "线索 招采 误报 漏报 工时 销售 商机 样本 ROI",
        "radar",
        (
            "--day DATE --blind NEW_FILE",
            "--day DATE --labels FILE [--seconds N --hourly-fen N --capture-fen N]",
            "--replay [--day DATE] [--seconds N --hourly-fen N --capture-fen N]",
        ),
        "--blind 新建盲评文件，其他模式读取本地材料。",
        writes=True,
    ),
    Tool(
        "notices",
        "商机雷达",
        "多语言公告更正、标包截止和投标主体资格核对",
        "TED 海外 采购 招投标 售前 证书 资质 顺延 标书 XML",
        "notices",
        (
            "example {xml,plan}",
            "review --plan FILE --xml FILE [--xml FILE ...] [--simulate-at ISO] [--json]",
        ),
        "仅解析支持的本地公告子集。",
    ),
    Tool(
        "clauses",
        "售前投标",
        "将跨页标书条款追溯到分卷原页",
        "标包 招投标 表格 续表 合并 阅读 售前 PDF",
        "clauses",
        ("--volumes FILE --plan FILE [--include-text]",),
        "--include-text 会在标准输出显示证据原文。",
    ),
    Tool(
        "clauses_lots",
        "售前投标",
        "按标包排查证明、授权缺口和复核人",
        "跨包 资质 有效期 招投标 授权 材料 标书",
        "clauses",
        ("--volumes FILE --ledger FILE",),
    ),
    Tool(
        "amendment",
        "售前投标",
        "答疑定位报价行、技术条款并推演延期后的证明到期风险",
        "标包 招标 投标 澄清 责任岗 有效期 标书 证书 资格 顺延",
        "amendment",
        (
            "example {view,ledger,answers,books,plan}",
            "review --view FILE --ledger FILE --answers FILE --plan FILE [--books FILE] [--simulate-at ISO]",
        ),
        "仅列待通知责任岗位，不发送消息。",
    ),
    Tool(
        "quotes",
        "售前投标",
        "核对报价单小计、舍入、税基和含税口径",
        "报价 金额 商务 财务 税率 销售 单价",
        "quotes",
        (
            "demo [matched|unknown|difference]",
            "example [matched|unknown|difference]",
            "check FILE",
        ),
    ),
    Tool(
        "pagination",
        "投标复核",
        "逐章核对 DOCX、印刷目录、PDF 书签和实际页码",
        "Word WPS LibreOffice 标书 导出 分页 目录",
        "pagination",
        (
            "COMMIT DOCX --pdf {libre,word,wps} VERSION PDF [--pdf ENGINE VERSION PDF ...]",
        ),
        "只读本机导出。未提供的软件单列，章节一致仍需人工复核。",
    ),
    Tool(
        "office_review",
        "售前投标",
        "核对签章位置与合作方答卷变更",
        "标书 盖章 PDF 页码 回传 Excel XLSX 伙伴 签发",
        "office",
        (
            "positions LAYOUT_JSON SOURCE_PDF",
            "responses VIEW_JSON BEFORE_XLSX AFTER_XLSX",
        ),
    ),
    Tool(
        "release_archive",
        "交付与服务",
        "冻结交付承诺快照，核对三卷七文件并恢复归档包",
        "投标 承诺 签发 ZIP 交接 恢复 归档 范围",
        "archive",
        (
            "VIEW TERMS --manifest DIGEST --package FILE [--expected DIGEST [--restore-to NEW_FILE]]",
        ),
        "标准输出包含交付范围，--restore-to 新建文件并要求已有快照摘要。",
        writes=True,
    ),
    Tool(
        "kickoff",
        "交付与服务",
        "开工条件、例外事项、关键路径和验收复测",
        "交付 启动会 排期 进度 条件 依赖 复验 交接",
        "kickoff",
        (
            "example {blocked,exception,cycle,failed,corrected,changed,rechecked} [--part release|plan|scope|report]",
            "review --release FILE --plan FILE --space UUID --project UUID --lot LOT --expected DIGEST [--previous FILE]",
        ),
    ),
    Tool(
        "service_review",
        "交付与服务",
        "核对跨班计时、投诉升级、续约与客户回顾",
        "交付 售后 值班 服务 工单 升级 续费 复盘 导出 SLA",
        "service",
        (
            "demo",
            "example {queue,plan}",
            "check --queue FILE --plan FILE",
            "export --queue FILE --plan FILE --confirm DIGEST --output NEW_FILE",
        ),
        "仅 export 在手动确认后新建客户版文件，不代发。",
        writes=True,
    ),
    Tool(
        "v5_settlement",
        "财务与成效",
        "逐笔比对银行流水、换汇证据和冲正",
        "对账 付款 财务 回款 到账 外币 汇率 结算",
        "settlement",
        (
            "demo",
            "example {plan,statement,fx,bank-original,fx-original}",
            "compare --organization UUID --account UUID --plan FILE --statement FILE [--fx FILE] [--bank-original FILE] [--fx-original FILE ...]",
        ),
        "只读核对，不自动过账。",
        acceptance=True,
    ),
    Tool(
        "v5_audit",
        "财务与成效",
        "组织 ROI 复算及离线 CRM 快照比对",
        "工时 提效 费用 成本 组织 投入产出 费率 销售 绩效",
        "roi",
        (
            "--organization UUID --plan FILE roi",
            "--organization UUID --plan FILE crm --snapshot SQLITE --instance UUID",
        ),
        "模型回报与现金收益分列。CRM 需要脱离业务系统的独立快照。",
        acceptance=True,
    ),
    Tool(
        "references",
        "证据与发布",
        "预演旧文档引用迁移，核对修订及范围",
        "证据 旧引用 授权 文档 裸ID 标包 来源 恢复",
        "references",
        ("plan FILE", "check FILE"),
    ),
    Tool(
        "ref_store",
        "证据与发布",
        "原件抽检、断点续传与影子索引回退",
        "修订 标包 旧引用 恢复 迁移 抽样",
        "ref-store",
        (
            "init DB FILE",
            "step DB FILE [--size N]",
            "{compare,switch} DB FILE",
            "rollback DB",
            "read DB FILE --request REQUEST",
            "audit DIRECTORY FILE [--size N]",
        ),
        "仅针对专用演练库。原生工作台仍需鉴权。",
        writes=True,
    ),
    Tool(
        "retention",
        "证据与发布",
        "识别销毁冲突和过期副本，校验独立恢复",
        "依赖 证据 删除 保留 备份 恢复 审计",
        "retention",
        ("example", "review FILE", "restore REFERENCE BACKUP"),
        "只生成复核清单，不销毁文件或通知外部。",
    ),
    Tool(
        "scan",
        "标书证据",
        "复核图像方向、跨页表格、手写与印章遮挡",
        "扫描 金额 复核 OCR 双栏 日期 标包",
        "scan",
        ("example NEW_DIRECTORY", "review MANIFEST --out NEW_DIRECTORY"),
        "需已授权转录和标注，输出含页面图像。",
        writes=True,
    ),
    Tool(
        "find",
        "标书证据",
        "按标包查询证据、核对金额与回跳原文",
        "搜索 引用 词库 金额 检索 岗位 证据",
        "find",
        ("{query,compare,edit,amounts,locate,score,relax} FILE",),
        "仅读取已授权的本地导出，原文需经原服务复核。",
    ),
    Tool(
        "inference",
        "本地推理",
        "预检本地模型，对比固定题，检查建议金额和资源配额",
        "模型 资源 预算 评测 队列 降级 本地 Ollama",
        "inference",
        (
            "{baseline,probe,compare}",
            "{slices,claims} FILE",
            "{init,status,rollback} DB",
            "{interactive,batch} DB --job UUID",
        ),
        "仅 probe、compare、batch 会连接本机 Ollama，模型只接收内置题目。",
        network=True,
        writes=True,
    ),
    Tool(
        "mentor",
        "岗位经验",
        "新人训练、导师复核及经验增益试验",
        "岗位 案例 脱敏 审核 训练 记忆 本地 MemOS",
        "mentor",
        (
            "example {case,trial,outcomes}",
            "case FILE [--confirm DIGEST --checked person customer quote project]",
            "train [ANSWER ...]",
            "plan TRIAL",
            "score TRIAL OUTCOMES",
            "exit-drill",
        ),
        "试验记录供复核，无法证明真人收益。",
    ),
    Tool(
        "partner",
        "跨企业协作",
        "伙伴授权范围复核与双方审计",
        "企业 邀请 临时 伙伴 合同 权限 共享 法人",
        "partner",
        ("example", "{binding,exposure} FILE", "audit {host,partner} FILE"),
        "使用授权导出，无在线授权。",
    ),
    Tool(
        "crm",
        "销售协同",
        "客户合并、CRM 同步提案与分阶段差异账",
        "客户 连接器 只读 游标 查账 回写 冲突 销售管道",
        "crm",
        ("{map,inspect,pull,propose,retry,balance} FILE",),
        "仅核对授权离线快照，无 CRM 连接或写入。",
    ),
    Tool(
        "commerce",
        "财务与成效",
        "核对报价越权、合同变化、分笔到账与退款",
        "商务 付款 会签 审批 银行 开票",
        "commerce",
        (
            "{demo,example} {quote,cash}",
            "quote FILE",
            "cash REVIEW PLAN STATEMENT [FX [BANK_ORIGINAL [FX_ORIGINAL]]]",
        ),
        "只读计算，所有建议待复核，不入账。",
    ),
    Tool(
        "capacity",
        "财务与成效",
        "支持排期冲突、交付工时及收益区间",
        "服务 排班 售前 ROI 续约 归因",
        "capacity",
        ("example", "review SNAPSHOT"),
        "估算依赖工时与成本假设。",
    ),
    Tool(
        "ops",
        "组织与运维",
        "恢复时间、积压与旧插件检查",
        "组织 授权 恢复 导出 安装 依赖 插件",
        "ops",
        (
            "drill [COUNT ...]",
            "export COUNT",
            "verify PACKAGE",
            "preflight",
            "example",
            "plugins FILE",
        ),
        "仅合成快照。演练使用临时数据库。",
        writes=True,
    ),
    Tool(
        "guarded",
        "工具治理",
        "权限声明、试跑、恢复与纠错",
        "受控工具 权限 限额 退役 证据",
        "guarded",
        ("{convert,rollback,preview,draft,resume,review,history} FILE",),
        "只生成本地草案和决策记录，不加载插件或调用外部接口。",
    ),
    Tool(
        "lingua",
        "跨企业协作",
        "核对语言包、营业日与跨境交接",
        "语言 术语 区域 假期 英文 模板 排期",
        "lingua",
        ("catalog", "example", "review SNAPSHOT [--out NEW_DIRECTORY]"),
        "仅指定 --out 时将样张保存到新目录。",
        writes=True,
    ),
    Tool(
        "onboard",
        "岗位协同",
        "四岗首周盲测与匿名汇总",
        "学习 新人 演练 试用 反馈 学习曲线",
        "onboard",
        ("{plan,practice,grade,progress,export} FILE",),
        "仅使用合成题与授权本地记录，不回显作答内容，导出小组受限。",
    ),
    Tool(
        "replica",
        "组织与运维",
        "跨租户重放、掉线和重入演练",
        "隔离 容灾 恢复 节点 数据库",
        "replica",
        ("drill",),
        "单机临时 SQLite 专表，多进程合成故障。",
        writes=True,
    ),
    Tool(
        "soak",
        "本地推理",
        "轮换长短合成材料，记录失败和内存",
        "模型 推理 本地 长稳 压力 降级",
        "stability",
        ("COUNT",),
        "只对本机 Ollama 做 2 至 100 次有限合成请求。",
        network=True,
    ),
    Tool(
        "microbatch",
        "本地推理",
        "用同一题目比较不同分批大小的完整性和正确性",
        "推理 小模型 原生 检索 对照",
        "stability",
        ("trial",),
        "只对本机 Ollama 运行公开的固定题库。",
        network=True,
    ),
    Tool(
        "learning_session",
        "岗位成长",
        "四岗两轮交叉练习与匿名终端计时",
        "新人 训练 提示 交叉 学习 成本 对照",
        "learning-session",
        ("train", "play DIR ROLE [--observe]", "report DIR [--review-terminal]"),
        "仅使用合成题，试用记录保存在指定的私有目录。",
        writes=True,
    ),
    Tool(
        "upgrade_chain",
        "运维与验收",
        "连续核对引用、合作方与插件迁移，回退并复查临时索引",
        "升级 迁移 协议 回退 企业 权限",
        "upgrade-chain",
        ("demo", "check REFERENCES PARTNER PLUGINS"),
        "只写私有临时目录，不操作应用库，结束后清除临时索引。",
        writes=True,
    ),
    Tool(
        "readiness",
        "证据与发布",
        "复核设备、文档、升级与压测回执",
        "实机 试点 真机 分页 事务 升级 商机 ROI",
        "stability",
        ("{matrix,upgrade,volume,value} FILE",),
        "只核对输入内部一致性，不授予上线资格。",
    ),
    Tool(
        "verify_distribution",
        "证据与发布",
        "核对 GitHub、ModelScope、AtomGit 的远端分支和提交",
        "发布 源码 镜像 同步 开源社区 版本",
        "mirrors",
        ("BASELINE_SHA [--output NEW_FILE]",),
        "联网只读核对三个代码托管站，--output 新建报告。不会推送。",
        True,
        True,
    ),
)
COMMANDS = {name: t for t in TOOLS for name in (t.command, t.key)}
GUIDE = """Anti-FOMO 商业团队工具目录

  run.py list [--offline] [--read-only] [--json]
  run.py search 关键词 [关键词 ...] [--offline] [--read-only] [--json]
  run.py help 工具名
  run.py 工具名 --help
  run.py 工具名 原生参数...

例如  run.py search 售前 证明
      run.py quotes demo matched

目录和帮助只用本地静态说明。工具名支持连字符或下划线。
运行提示写到标准错误，工具结果和退出码保留原格式。详见 docs/next-wave/tools.md。"""
HELP = {"-h", "--help"}


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("_", "-")


def search(words, *, offline=False, readonly=False):
    terms = norm(" ".join(words)).split()
    for tool in TOOLS:
        if offline and tool.network or readonly and tool.writes:
            continue
        haystack = norm(f"{tool.area} {tool.goal} {tool.tags} {tool.key}")
        if all(word in haystack for word in terms):
            yield tool


def effects(tool, args=None):
    network, writes = tool.network, tool.writes
    if args is not None:
        mode = args[0] if args else ""

        # Native argparse parsers also support unambiguous long-option prefixes.
        def flag(option):
            return any(
                x.startswith("--")
                and len(x) > 2
                and option.startswith(x.partition("=")[0])
                for x in args
            )

        if tool.key == "regions":
            network = mode not in {"plan", "pause", "review", "status"}
            writes = mode not in {"review", "status"}
        elif tool.key == "service_review":
            writes = mode not in {"demo", "example", "check"}
        elif tool.key == "learning_session":
            writes = mode not in {"train", "report"}
        elif tool.key == "lingua":
            writes = flag("--out")
        elif tool.key == "ops":
            writes = mode not in {"preflight", "example", "plugins"}
        elif tool.key == "ref_store":
            writes = mode not in {"audit"}
        elif tool.key == "inference":
            network = mode not in {
                "baseline",
                "slices",
                "claims",
                "init",
                "status",
                "rollback",
                "interactive",
            }
            writes = mode not in {"slices", "claims", "baseline", "probe", "compare"}
        elif tool.key == "radar_quality":
            writes = flag("--blind")
        elif tool.key == "verify_distribution":
            writes = flag("--output")
        elif tool.key == "release_archive":
            writes = flag("--restore-to")
    return " · ".join(
        ("可能联网" if network else "离线", "可能写文件" if writes else "只读")
    )


def browse(args):
    flags = {"--offline", "--read-only", "--json"}
    words = [word for word in args[1:] if word not in flags]
    if (
        args[0] == "list"
        and words
        or args[0] == "search"
        and not any(w.strip() for w in words)
        or any(word.startswith("-") for word in words)
    ):
        print(GUIDE, file=sys.stderr)
        return 2
    matches = list(
        search(words, offline="--offline" in args, readonly="--read-only" in args)
    )
    if "--json" in args:
        print(json.dumps([t.info() for t in matches], ensure_ascii=False, indent=2))
    else:
        for tool in matches:
            print(f"{tool.area}  {tool.command}  [{effects(tool)}]  {tool.goal}")
        print(f"共 {len(matches)} 项。使用 run.py help 工具名 查看参数与操作边界。")
    return 0


def show(tool):
    print(f"{tool.area} · {tool.goal}\n[{effects(tool)}]")
    for line in tool.usage:
        print(f"  run.py {tool.command} {line}")
    if tool.caution:
        print(tool.caution)
    print("用法与输入说明见", tool.info()["guide"])
    return 0


def dispatch(tool, args):
    path = tool.path
    if path.is_symlink() or not path.is_file() or path.resolve() != path:
        print("工具文件缺失或路径不符合预期。请检查当前检出版本。", file=sys.stderr)
        return 2
    print(
        f"[{tool.command} · {effects(tool, args)}] {tool.caution}".strip(),
        file=sys.stderr,
        flush=True,
    )
    env = dict(
        os.environ,
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(path), *args], env=env, check=False
        )
        return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode
    except KeyboardInterrupt:
        return 130
    except OSError:
        print("无法启动本地工具，请检查 Python 环境。", file=sys.stderr)
        return 2


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args == ["help"] or len(args) == 1 and args[0] in HELP:
        print(GUIDE)
        return 0
    if args[0] in ("list", "search"):
        if HELP.intersection(args):
            print(GUIDE)
            return 0
        return browse(args)
    requested = args[0] == "help" or args[0] in HELP
    if requested:
        args = args[1:]
    tool = COMMANDS.get(args[0])
    if tool is None:
        print("未知工具。使用 run.py list 查看可用命令。", file=sys.stderr)
        return 2
    if requested or len(args) == 1 or HELP.intersection(args):
        return show(tool)
    return dispatch(tool, args[1:])


if __name__ == "__main__":
    sys.exit(main())
