"""Identify the requested action separately from business terms in its object."""

import re
from unicodedata import normalize

from enterprise_context_transfer import blocked
from enterprise_frames import _DELIVERABLE, _MEASURE, _OFF

_FIELD = re.compile(
    r"快捷键|单击|双击|鼠标|滚轮|光标|输入框|弹窗|导航栏|侧边栏|下拉|控件设置|复选框|开关在哪|管理员权限|"
    r"模板.{0,10}怎么填|改名|改颜色|改成.{0,5}色|字号|字体|字色|底色|列宽|行高|固定列|冻结|置顶|星标|收藏夹|图标|(?:用户|个人|作者|客户|修改|更换)头像|"
    r"(?:字段|按钮|选项|配置项|标签页|提示语|菜单|表单|界面|页面|模板里|这一列|那一栏|筛选器|列表页|仪表盘|设置里|对话框|工具栏).{0,25}(?:怎么|如何|在哪|位置|不见|点击|找不到|看不到|调整|灰|显示|隐藏|在哪|能否|不了|能不能|可以|默认|锁定|改成|改为|设置)|"
    r"(?:点击|点开|点进|哪里|在哪|如何|怎么|哪儿|想把|打开|设置|找不到|显示|隐藏|配置).{0,25}(?:按钮|界面|页面|选项|字段|菜单|栏位|表头|标签|入口|表单|那一列|面板|开关|列名|下拉)|"
    r"点进|怎么关掉|点哪|按哪|哪儿点|哪一栏里|在哪里改|哪里设置|一键切换|操作路径|批量导入|拖拽|保存视图|哪个入口"
)
_REPORT = re.compile(
    r"排名|排行|年报|合计数|月报中|季报中|各多少|分别多少|数据看板|数据表里|按.{0,6}列出|总次数|所占比例|占了多少|占多少|占几成|一共几|排行榜|排名前[十几三五\d]|每.{0,7}一行|清单发|明细|列表|按.{1,8}(?:分组|拆分|汇总|排序|分列|统计|汇报|展示|列出|排一下|归类)|"
    r"分布|占比|百分数|环比|同比|直方图|透视表|饼图|折线图|走势图|趋势图|柱状图|汇总表|总数|条数|单量|家数|人数统计|调用量|超时数|排行榜|总计多少|占.{0,16}多少|"
    r"(?:多少|有几|共几)(?:个|张|条|家|笔|个?项目|份|单|次|宗|项)(?!人|工时|小时|工作日|月|星期|顾问|工程师|开发)|"
    r"(?:通过|提交|转化|利用|达成|退回|复用|完成|执行|返工|超时|重开|占用|增长)率.{0,10}(?:各|是多少|多少|如何|最高|最低|报表|对比|统计)|"
    r"报个数|列出来|列出|拉一份|统计一下|统计下|帮.{0,3}统计|查一下.{0,20}(?:记录|情况|数据|数量)|部门名单|项目名单|筛出|筛选出|"
    r"(?:导出|给我|列个|列一下|查查|下载|显示|看看|查询|整理|汇总|发我|调出|拉出|调一下|查看|列一下).{0,36}(?:一览|名单|前五|报表|清单|明细|单子|列表|哪些|次数|总量|记录|数据|排行|各有)|"
    r"(?:上月|本月|这周|上周|季度|今年|去年|近.{1,4}天|过去.{1,5}月).{0,35}(?:最多|最少|一共|合计|分别|哪几|有哪些|哪家|哪些|是多少|有多少|总额|平均|总共|总量)"
)
_DEFINE = re.compile(
    r"释义|词典|字典里|解释.{0,6}(?:什么|术语|含义|一下|意思)|名词|英文怎么|翻译成|术语|词义|含义|叫[做作]什么|指的是|字面|概念(?!验证)|教材|(?<!自)定义|术语表|何谓|"
    r"什么意思|啥意思|是什么意|是啥意|什么叫|怎么理解|如何理解|怎么读|怎么念|怎么界定|如何界定|用法|通俗|举个例|什么区别|有什么差别|区别在哪|有何不同|"
    r"(?:这个词|这个指标|单位是|这个说法|这个名词|这两个词|这个概念|是指|是说|到底是|究竟是|意思是).{0,27}(?:还是|什么|指|算不算|是[否啥]|吗|呢|\?)|"
    r"(?:怎么|如何|什么情况下)(?:区分|划分|算作|才算是)|(?:返工|复用|增项|重测|依赖|工作量|人天|人月|持平|估算)(?:究竟|到底)?(?:是啥|是什么|指什么)"
)
_PRIVATE = re.compile(
    r"通勤|健身|骑行|自驾|跳绳|郊游|家常菜|驾照|驾校|年假|补考|带饭|骑车|自行车|门票|做饭|种花|养花|盆栽|衣服|玻璃[罐瓶]|矿泉水瓶|纸箱|搬家|薄荷|开工[群祝]|祝福语|开学|考试|考研|春节后|假期后|节后返工|返工路|投影仪|测试图|过年|下厨|食谱|烘焙|奶茶|穿搭|"
    r"羽毛球|球拍|背包|洗衣|剩菜|花盆|鱼缸|乐高|玩具|露营|我爸|我妈|我爸妈|室友|室内装修|健身房|合租|猫粮|小狗|宠物|家装|[我你]家的|小朋友|学生会|社团|运动会|"
    r"依赖关系图|依赖管理|多路复用|复用器|频分|时分|依赖冲突|包管理器|编译器|构建工具|缓存复用|数据库连接|线程池|代码示例|路由器|镜头|单元测试|gradle|maven|node_modules|http/|ip地址"
)
_WORK = re.compile(
    r"(?:甲方|客户|对方|厂商|业主|用户|采购).{0,12}(?:又|要|要求|想|提出|希望|还没|不肯|迟迟|临时|免费|顺便|加做|另加)|"
    r"合同外|原合同|范围外|不在合同|超出约定|额外.{0,6}(?:做|开发|加|接入)|免费.{0,6}(?:做|加|提供)|"
    r"(?:导致|因此|没法|无法|不能|不让).{0,10}(?:进场|联调|上线|开工|验收|部署)|"
    r"(?:交付|验收|接口|看板|报表|上线|送审|联调|测试).{0,16}(?:没过|退回|打回|驳回|失败|算错|有误|做错|错位|乱码|报错|漏了|错了)|"
    r"(?:评估|预估|估下|估算下|要几|要多少|需要多少|得多少|得几).{0,10}(?:工时|工作量|人日|顾问|工程师|人天|个人|人手)|"
    r"(?:拿|借|套用|沿用|沿袭|套|搬|改造|接着用).{0,8}(?:旧|老|先前|之前|去年|上次|上回|上个)|省[了下去].{0,6}(?:时间|[天周]|工夫|人日|工时)"
)


_UI_ACTION = re.compile(
    "单元格|换行|按键|组合键|鼠标|键盘|触控|拖动|拖到|滚动|按回车|光标|全屏|制表键|焦点|小箭头|浏览器|输入框|文本框|页面上|表头|必填框|勾选|附件控件|选项卡|版面|右键|右上|左上|编辑状态|侧栏|主题色|列宽|界面上|表单里|首选项|切换语言|对齐|个人偏好|点击|入口在哪|怎么打开|哪个入口|误触|首页|在哪配|怎么关掉|编辑框|设置成|显示不全|定位到|右侧栏|页面里|工具栏|那一列|提示语|滚轮|筛选器|导航条"
)
_COUNT = re.compile(
    "汇总成|百分比|项目数|哪几[个家笔条]|统计一下|列出|导出.{0,18}(?:明细|名单|列表|记录)|有几[笔家条张]|占全部|排行|中位数|均值|最[高低多]|合计数|单量|总数|记录数|筛出|筛一下|按.{0,6}(?:分组|排序|统计|汇总)|各.{0,5}(?:占比|多少|数量)|哪些项目|分布|报表中|名单列表|比率|比例|占比|汇总表|报个数就|按月|按季度|按行业|按地区|每月.{0,10}金额"
)
_TERM = re.compile(
    "字眼|释义|词义|名词|英文|英语|全称|缩写|别称|术语|概念(?!验证)|怎么区分|指的是|指代|词条|具体指|两种叫法|有什么差别|有何不同|同义|用法|等同|是什么意思|什么意思|怎么理解|通俗|词典|是一个意思|等价|指什么|单位还是|课程里|短语|含义|说的是什么|大白话|有啥区别|有何区别|描述什么|字面|是指|这个词|叫做|什么叫|这两种说法|指哪种"
)
_OFF_TASK = re.compile(
    "我家|家里|家庭|生活费|个人预算|车票|周末去|天气|通勤|年夜饭|烘焙|营地|玩具|聚餐|早餐|晚饭|烤箱|冰棍|纸袋|球赛|山路|宠物猫|过年|球拍|拼图|自行车|跑步|手工课|徒步|骑车|种菜|钓鱼|衣服|面团|牛仔裤|毛线|羊毛|毛衣|衣柜|厨艺|花盆|爬山|生日|厨房|露营|背包|陶艺|剪纸|写首|绕口令|押韵|台词|唱歌|小说|段子|诗歌|俏皮话|写诗|笑话|游戏|桌游|数学题|练习题|教学账号|五笔|输入法|造句|笔画|拼音|改写成|翻成|算术题|模拟题|题目中|写作业|小朋友|小游戏|老师让|按键|个人消费|健身|做饭|旧物|手工制作|自驾|郊游|零花钱|买菜"
)
_REAL = re.compile(
    "甲方|约定|原来只|只签|客户|业主|工厂|顾问|门店|项目|预算申请|工单|工程|费用|结算|工时单|试点|集成商|审批|实施|去年的|售前|服务团队|交付|现场|投标|招标|开工|验收|联调|上线|行业|工程师|超出合同|收尾|累计|人天|人日|生产环境|采购|测试库|信息科|网络组|原厂|厂商|签收|合同|供货商|签了|收工|核准|工作量|签字|供应商|投产|部署|劳务|售后|同事|开发|客户现场|团队|咨询|承诺|授权|服务商|公司|采购|校方|预留|交接|软件|合同额"
)
_LIVE = re.compile(
    "明确要求|需要重|得重|重做.{0,7}(?:复测|再测|工作量)|修改后|验收失败|客户.{0,8}(?:要求|想|要做|还没|又|让|希望)|额外开发|开发一|我们交|原合同没|错[了位]|出错|上线后|字段映射|用错|漏掉|漏算|不在原|合同没|修复|没给|一直没开|未给|得修|交付后|没法|卡住|做不了|进不去|验收.{0,5}(?:没过|打回)|得花|要多少|多少工时|多少人天|预留多少|另行收费|沿用|还没发|联调.{0,7}等|发票还没|要估|报个工期|少开发|省[下了点去]|省得|白名单.{0,8}没"
)


# Craft terms such as a borrowed sketch or a repair can be literal.
# Require a personal context and material, and preserve commissioned jobs.
_CRAFT = re.compile(
    "釉色|上釉|陶杯|陶罐|陶瓷|拉坯|烧窑|木雕|刺绣|油画|国画|画框|装裱|水彩|书画|素描"
)
_PERSONAL = re.compile(
    "家人|爷爷|奶奶|爸爸|妈妈|外公|外婆|家里|亲戚|我做的|我画的|自己|爱好|手作|业余|好看"
)


def meta_request(text, ledger, margin=0, actions=0):
    """Use the speech act, not a financial or workflow noun, as the gate.

    A local margin is supporting evidence, never the source of a financial
    decision. A second affirmative event can keep a mixed question live.
    """
    body = normalize("NFKC", text).casefold()
    if _CRAFT.search(body) and _PERSONAL.search(body) and not _REAL.search(body):
        return "unrelated"
    if re.search(
        "算术题|这句话翻|造句|教学账号|按键组合|练习中文|别在纪要|模拟题|老师让|押韵|写首|绕口令|俏皮话|翻成英文|五笔|不聊",
        body,
    ):
        return "unrelated"
    # A data-centre lease is not a household rent request. Declared line
    # items supply evidence, unlike requests to export a transaction list.
    if ledger:
        body = re.sub("机房租", "机柜租", body)
        body = re.sub(
            r"明细(?:为|包括|如下)(?=[^,。;]{0,12}(?:[0-9]|[一二三四五六七八九十]))",
            "分项为",
            body,
        )
    figures = len(_MEASURE.findall(body.replace(" ", "")))
    numbers = ledger or (
        figures >= 2
        and re.search(
            "原定|计划|批了|批的|预算|实耗|工时|实际|实付|费用|结算|支付|额度|核定|批复|批准|审批通过|花费|收尾|已结",
            body,
        )
    )
    if re.search(
        "没实际项目|角色扮演|模拟.{0,8}练习|只是(?:演示|演习|培训|演戏)|虚构案例|演练中|培训.{0,7}(?:扮演|演一|假设)|例句.{0,10}(?:改写|翻译)|纯属假设|不是真的|没有实际|没有真实|照讲义",
        body,
    ):
        return "unrelated"
    if blocked(body) and not (
        numbers
        or re.search(
            "巡检剧本|演练(?:筹备|工时|计划)|生产演练|演练预计|演练要安排|演练要几|白送.{0,6}演练",
            body,
        )
    ):
        return "unrelated"
    ui = _FIELD.search(body) or _UI_ACTION.search(body)
    word = _DEFINE.search(body) or _TERM.search(body)
    report = _REPORT.search(body) or _COUNT.search(body)
    domestic = _OFF_TASK.search(body) or _PRIVATE.search(body) or _OFF.search(body)
    activity = _LIVE.search(body) or (actions >= 2 and _REAL.search(body))
    operational = bool(
        numbers
        and not re.search(
            "假设|例句|示例|指标里|表头|术语|提示语|要查|定义|统计表|列名|占比|报表里|总笔数|多少个项目|有哪些|筛选出|筛出|明细|我家|个人预算|家庭预算|家用",
            body,
        )
    )
    if re.search(
        "健身房|户外|徒步|骑行|露营|家庭|个人出游|小朋友|做饭|自驾|我家|玩具|周末去|游戏里|年夜饭|买菜|零花钱|猫粮|菜市场|生日聚会|房租|周末聚餐|海钓|我自己的|私人开销|旅行",
        body,
    ) and not re.search(
        "客户|门店|项目|接口|上线|系统|合同|甲方|软件|交付|工程师", body
    ):
        return "unrelated"
    if (
        re.search(
            "都有哪些|哪些单子|一共几单|数量是多少|占多大比例|一共多少条|有几家|有多少家|名单发|谁的.{0,6}最多|按部门列|哪几个项目|按行业汇总",
            body,
        )
        and not activity
    ):
        return "report"
    if re.search(
        "孩子|作业题|一家人|包饺子|厨房|纸模型|胶水|手工时|剪纸|纸片|输入法|中文输入|挪到.{0,7}键|测试.{0,5}打字|打出这些字|小学数学|家长会|排队买|打游戏|旅游攻略|假期|暑假|寒假|假期去|猫咪|洗衣机|手工制作",
        body,
    ) and not re.search("甲方|客户|项目|合同|交付|软件|方案|供应商", body):
        return "unrelated"
    if operational or (
        re.search("汇率|折合人民币|兑换", body)
        and re.search("实付|实收|实际|住宿|费用|已付", body)
        and figures
    ):
        return ""
    if (activity and margin > 0.06) or (
        margin > 0.42
        and len(body) > 10
        and not re.search(
            "我家|家里|字段在哪|是啥意思|鼠标|词典|名词解释|筛选器|工具栏|提示语|点哪个|复选框|按钮在哪|日常生活|演练里",
            body,
        )
    ):
        return ""
    if word and (not activity or margin < 0):
        return "definition"
    if ui and (not activity or margin < 0):
        return "field"
    if report and (not activity or margin < 0) and not (margin > 0.45 and actions):
        return "report"
    if domestic and not (_REAL.search(body) and (margin > 0.08 or activity)):
        return "unrelated"
    if (
        len(body) > 10
        and not actions
        and margin < -0.12
        and not (_WORK.search(body) or _DELIVERABLE.search(body))
    ):
        return "unrelated"
    if margin < -0.3 and not ledger and len(body) > 9:
        return "unrelated"
    return ""


# In a retrospective, the object can be a **cause** even when phrased as
# "which orders". A request for a count, breakdown, or field remains metadata.
_CASE = re.compile(
    r"(?:哪些|哪几|有没有|有无|找找|找出|找个|找一|有过|类似|有几).{0,35}"
    r"(?:案例|例子|单子|项目|订单|工单|教训|经验|复盘)|(?:变更|增项).{0,9}有几[条项笔]"
)
_OUTCOME = re.compile(
    r"因为|由于|导致|造成|拖累|影响|挤[掉占]|亏[损了的]|赔钱|利润|毛利|"
    r"没收[钱费]|未收[钱费]|白[干做送]|未[付结]款|没有收[钱费]"
)
_META_ONLY = re.compile(
    r"按.{0,6}(?:分组|排名|排序|统计|分类|汇总)|报个数|只要[个数条]|占比|总计|"
    r"报表里|台账里|统计一下|记录数|明细|排行榜|导出.{0,8}(?:记录|清单|名单)|"
    r"鼠标.{0,5}(?:右键|左键)|按钮.{0,6}(?:在哪|怎么点)|快捷键|改颜色|提示语|下拉|"
    r"什么意思|怎么理解|词典|术语|名词解释|字面|举个例子解释|怎么翻译|怎么读|复选框|字段名|翻成|翻译成|"
    r"角色扮演|假扮|模拟题|假设|课堂|讲义|练习题|(?<!有)没有实际|(?<!有)没有真实|没实际项目|"
    r"情景剧|练话术|台词|排练|培训.{0,10}(?:扮|演|练)|演练.{0,9}(?:设定|假想|假装|情节)"
)
_EXERCISE = re.compile(
    r"(?:救灾|灾备|容灾|备份|切换|故障|应急|恢复|安全|上线|生产|实战|迁移|攻防).{0,4}演练"
)
_CASE_PARITY = re.compile(
    r"(?:实际(?:投入|花费|成本|工时|支出|用量)|实耗|决算)(?:与|同|跟|和)?"
    r"(?:原计划|计划|预算|预计(?:成本|投入|工时|支出))(?:完全)?(?:一样|一致|持平|相同)|"
    r"(?:实际(?:投入|花费|成本|工时|支出|用量)|实耗|决算)(?:刚好|正好|恰好)?等于"
    r"(?:预计(?:成本|投入|工时|支出)|原计划|预算)"
)


def discourse_purpose(body):
    """Return a purpose for binding predicates. This never computes a balance."""
    if _META_ONLY.search(body):
        return "skip"
    if blocked(body) and not _EXERCISE.search(body):
        return "skip"
    if _CASE.search(body):
        if (
            _CASE_PARITY.search(body)
            and not re.search(
                r"\d|是否|是不是|未结|未付|未报|待核|(?<!有)没有|不查|别查|忽略|只看|\bnot\b",
                body,
            )
            and not _MEASURE.search(body)
        ):
            return "parity_filter"
        if _OUTCOME.search(body):
            return "retrospective"
    if _EXERCISE.search(body):
        return "exercise"
    return "ordinary"
