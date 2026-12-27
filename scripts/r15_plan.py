"""Check the R15 plan and keep its offline handoff exercises and CSV in sync."""
import argparse
import ast
from functools import lru_cache
import csv
import io
import json
from pathlib import Path
import re

HOME = Path(__file__).resolve().parents[1] / "docs/r15"
PLANS = HOME / "plan"
INDEX = PLANS / "index.html"
CSV = PLANS / "backlog.csv"
FIELDS = ("交付", "判断", "交互", "实现", "验收", "留证", "回退")
EXPECTED = {f"2.{n}.{i}" for n in range(134, 157) for i in (1, 2)}
BASE = {f"2.{n}" for n in range(127, 134)}
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def require(test, detail):
    if not test:
        raise ValueError(detail)


def plain(s):
    return LINK.sub(r"\1", s).replace("`", "")


def content(path):
    doc = path.read_text(encoding="utf-8")
    for label, href in LINK.findall(doc):
        target = (path.parent / href.split("#")[0]).resolve()
        if target == BOOK:
            if "#" in href:
                require(href.split("#")[1] in {"v"+v.replace(".", "") for v in EXPECTED}, href)
        elif target not in (INDEX, CSV, ISSUES, CASES):
            require(target.is_file(), f"{path}: {label} -> {target}")
            if "#v2" in href:
                anchor = href.split("#", 1)[1]
                require(f'<a id="{anchor}"></a>' in target.read_text(encoding="utf-8"), href)
    return doc


def check_effort(text, rows):
    active = [r for r in rows if r["批次"] != "延期"]

    def span(items):
        return "–".join(str(sum(r[key] for r in items)) for key in ("最少人日", "最多人日"))

    require(f"合计 {span(active)} 人日" in text, "Update the total (excluding deferred work)")
    first = [r for r in active if r["批次"] == "01"]
    require(f"第一批两项合计 {span(first)} 人日" in text and len(first) == 2, "First batch")
    for area in {r["详情"].split("#")[0] for r in rows}:
        estimate = span([r for r in active if r["详情"].startswith(area + "#")])
        summary = [line for line in text.splitlines() if f"]({area})" in line and line.startswith("| P")]
        require(len(summary) == 1 and summary[0].split("|")[-2].strip().split("，")[0] == estimate,
                f"{area}: expected {estimate} person-days")


def collect():
    cards = {}
    for path in sorted(set(PLANS.glob("*.md")) - {BOOK}):
        for part in re.split(r"^## ", content(path), flags=re.M)[1:]:
            base, *children = re.split(r"^### ", part, flags=re.M)
            ver, title = base.splitlines()[0].split(" ", 1)
            owner, team = re.findall(r"^\*\*主责\*\* (.+) · \*\*协作\*\* (.+)$", base, re.M)[0]
            current = re.findall(r"^\*\*现状\*\* (.+)$", base, re.M)[0]
            require(LINK.search(current) and len(children) == 2, ver)
            for idx, block in enumerate(children, 1):
                sub, goal = block.splitlines()[0].split(" ", 1)
                anchor = "v" + sub.replace(".", "")
                require(sub not in cards and sub == f"{ver}.{idx}", sub)
                require(f'<a id="{anchor}"></a>\n\n### {sub} ' in part, sub)
                tasks = re.findall(r"^- \*\*(.+?)\*\* (.+)$", block, re.M)
                require(tuple(k for k, _ in tasks) == FIELDS, sub)
                cards[sub] = {"业务版本":ver, "主题":title, "目标":goal,
                              "主责":owner, "协作":team, "现状":plain(current),
                              **{k: plain(v) for k, v in tasks}, "详情":f"plan/{path.name}#{anchor}"}
    require(set(cards) == EXPECTED, set(cards) ^ EXPECTED)
    rows, order = [], {}
    roadmap = content(HOME / "roadmap.md")
    for line in roadmap.splitlines():
        if not re.match(r"^\| (?:\d\d|延期) \| P[012] \|", line):
            continue
        wave, p, link, goal, state, deps, effort, note = map(str.strip, line.strip("|").split("|"))
        ver, url = LINK.fullmatch(link).groups()
        c = cards[ver]
        require(ver not in order and url == c["详情"] and goal == c["目标"], line)
        num = 99 if wave == "延期" else int(wave)
        inputs = deps.split("、")
        require(all(x in BASE or order.get(x, 100) < num for x in inputs), line)
        require(ver.endswith(".1") or ver[:-1]+"1" in inputs, line)
        require(ver.startswith("2.151.") or all(not x.startswith("2.151.") for x in inputs), line)
        require((wave == "延期") == (ver == "2.154.2"), line)
        low, high = map(int, effort.split("–"))
        require(0 < low <= high and num >= max(order.values(), default=0), line)
        order[ver] = num
        rows.append({"小版本":ver, "批次":wave, "优先级":p, "状态":state, "前置输入":deps,
                     "最少人日":low, "最多人日":high, "约束":note, **c})
    require(set(order) == EXPECTED, set(order) ^ EXPECTED)
    check_effort(roadmap, rows)
    return rows


STEPS = "ABCD"
PHASES = ("冻结样例和接口", "实现核心逻辑", "接入使用入口", "联调及移交")
BOOK = PLANS / "execution.md"
ISSUES = PLANS / "tickets.csv"
CASES = PLANS / "checks.csv"
ROOT = HOME.parents[1]


@lru_cache(maxsize=None)
def symbols(path):
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        return {node.name for node in ast.walk(ast.parse(source)) if isinstance(node, definitions)}
    return set(re.findall(r"\b(?:const|function|class|type|interface|let)\s+(\w+)", source))


def one_of_each(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def validate_work(rows):
    work, actions, checks = {}, set(), set()
    owners = {r["小版本"]: Path(r["详情"].split("#")[0]).stem for r in rows}
    for path in sorted((PLANS / "work").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=one_of_each)
        for key, card in data.items():
            require(owners.get(key) == path.stem and key not in work, key)
            require(set(card) == {"limit","basis","contract","jobs","checks","handoff","hours"}, key)
            require(len(card["jobs"]) == len(card["hours"]) == 4 and len(card["checks"]) == 3, key)
            for field in ("limit", "basis", "contract", "handoff"):
                require(isinstance(card[field], str) and card[field].strip(), (key, field))
            for triple in card["jobs"] + card["checks"]:
                require(len(triple) == 3 and all(isinstance(x,str) and x.strip() for x in triple), key)
            for _, action, entry in card["jobs"]:
                file, sym = entry.split("#")
                target = (ROOT / file).resolve()
                require(file.startswith(("src/", "backend/", "scripts/")) and
                        ROOT in target.parents and target.is_file() and sym in symbols(target), (key,entry))
                require(action not in actions, f"Duplicated work in {key}")
                actions.add(action)
            for scenario in card["checks"]:
                require(tuple(scenario) not in checks, f"Duplicated scenario in {key}")
                checks.add(tuple(scenario))
            work[key] = card
    require(set(work) == EXPECTED, set(work) ^ EXPECTED)
    for r in rows:
        k = r["小版本"]
        hours = work[k]["hours"]
        for lo,hi in hours:
            require(type(lo) is int and type(hi) is int and 0 < lo <= hi, k)
        require([sum(bound) for bound in zip(*hours)] ==
                [8*r["最少人日"],8*r["最多人日"]], f"{k}: job hours do not sum to estimate")
    return work


def prepare(rows, work):
    jobs, tests, seen = [], [], set()
    for r in rows:
        v = r["小版本"]
        entry = work[v]
        deps = [[x if x in BASE else x+"-D" for x in r["前置输入"].split("、")],
                [v+"-A"], [v+"-A"], [v+"-B", v+"-C"]]
        # The two teams can build against the same fixture; the count needs a committed reference.
        if v == "2.149.1":
            deps[3] += ["2.138.1-B", "2.138.1-C"]
        entry["requires"] = ["、".join(xs) for xs in deps]
        state = {"延期":"延期，不启动","隔离":"仅隔离","条件":"先核条件"}.get(r["状态"],"待开发")
        entry["mode"] = state
        common = {key:r[key] for key in ("小版本","批次","优先级","目标")}
        for i, (role, action, loc) in enumerate(entry["jobs"]):
            code = v+"-"+STEPS[i]
            require(all(x in BASE or x in seen for x in deps[i]), f"{code}: invalid predecessor")
            seen.add(code)
            low, high = entry["hours"][i]
            jobs.append({"工单":code, **common, "执行范围":state,"岗位":role, "环节":PHASES[i],
                         "前置":entry["requires"][i], "工时下限":low,"工时上限":high,
                         "具体任务和产物":action,"代码定位":loc,"范围和前提":entry["limit"],
                         "拟议契约":entry["contract"],"交接标准":entry["handoff"],
                         "负责人":"","进度":"延期" if state.startswith("延期") else "未登记","证据位置":""})
        for i,(given,when,then) in enumerate(entry["checks"],1):
            tests.append({"用例":f"{v}-T{i}","关联工单":v+"-D",**common,"执行范围":state,
                          "给定":given,"操作":when,"预期":then,"本版完整验收要求":r["验收"],
                          "留证":r["留证"],"实测版本":"","实测结果":"","证据位置":"",
                          "结论":"延期" if state.startswith("延期") else "未执行"})
    return jobs,tests


def as_csv(rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        require(all(not str(value).lstrip().startswith(("=", "+", "-", "@")) for value in row.values()),
                f"Unsafe CSV cell in {next(iter(row.values()))}")
        writer.writerow(row)
    return "\ufeff" + output.getvalue()


def markdown(rows, work):
    lines = ["# 逐版开发与验收手册 · 2.134–2.156", "",
             "[执行说明](../start.md) · [看板](index.html) · [工单表](tickets.csv) · [用例表](checks.csv) · [业务计划](../roadmap.md)", "",
             "每版先做 A，再并行做 B、C，最后由 D 联调。代码定位指向现有实现或测试入口。下列变更与结论均待实施和验证。小时按每人日 8 小时分配，已包含在版本估算内。", "",
             "| 批次 | 联调范围 | 预计人日 |", "|---|---|---:|"]
    for wave in dict.fromkeys(r["批次"] for r in rows):
        batch = [r for r in rows if r["批次"] == wave]
        versions = " · ".join('[{}](#v{})'.format(r['小版本'],r['小版本'].replace('.','')) for r in batch)
        estimate = "–".join(str(sum(r[x] for r in batch)) for x in ("最少人日","最多人日"))
        lines.append(f"| {wave} | {versions} | {estimate} |")

    def cell(value):
        return value.replace("|", "&#124;").replace("\n", " ")

    for r in rows:
        v = r["小版本"]
        w = work[v]
        page = r["详情"].removeprefix("plan/")
        lines.extend(["",f'<a id="v{v.replace(".","")}"></a>',"",f'## {v} {r["目标"]}',"",
                      f'批次 {r["批次"]} · {r["优先级"]} · {r["主责"]} · {w["mode"]} · {r["最少人日"]}–{r["最多人日"]} 人日 · [原规格]({page}) · [看板](index.html#{v})',"",
                      f'**交付**　{r["交付"]}',"",f'**业务判断**　{r["判断"]}',"",f'**现有基础与缺口**　{w["basis"]}',"",
                      f'**开工边界**　{w["limit"]}',"",f'**拟议接口与数据约定**　{w["contract"]}',"",
                      f'**交互**　{r["交互"]}',"",f'**实现要求**　{r["实现"]}',"",
                      "| 工单与岗位 | 前置 | 任务及产物 | 预计工时 |","|---|---|---|---:|"])
        for i,(role, action, loc) in enumerate(w["jobs"]):
            f,sym = loc.split("#")
            a,b = w["hours"][i]
            lines.append(f'| {v}-{STEPS[i]} · {role} | {w["requires"][i]} | {cell(action)} [`{Path(f).name} · {sym}`](../../../{f}) | {a}–{b} h |')
        lines.extend(["","| 编号 | 给定 | 操作 | 预期 |","|---|---|---|---|"])
        for i,triple in enumerate(w["checks"],1):
            lines.append(f"| {v}-T{i} | " + " | ".join(map(cell,triple)) + " |")
        for label,value in [("完整验收",r["验收"]),("留证",r["留证"]),("交接",w["handoff"]),("回退",r["回退"])]:
            lines.extend(["",f"**{label}**　{value}"])
    return "\n".join(lines)+"\n"


def main(check):
    rows = collect()
    work = validate_work(rows)
    jobs, cases = prepare(rows, work)
    page = INDEX.read_text(encoding="utf-8")
    require(len(jobs) == 184 and len(cases) == 138, "Incomplete execution plan")
    guide = (HOME / "start.md").read_text(encoding="utf-8")
    for label, states in (("原生新增、续做、复验", {"新增","续做","复验"}), ("条件任务", {"条件"}),
                          ("组织记忆独立实验", {"隔离"}), ("延期另列", {"延期"}), ("本轮合计", {"新增","续做","复验","隔离","条件"})):
        included = [r for r in rows if r["状态"] in states]
        budget = "–".join(str(sum(r[x] for r in included)) for x in ("最少人日","最多人日"))
        require(f"| {label} | {len(included)} | {4*len(included)} | {budget} |" in guide, label)
    exercises = json.loads((PLANS / "exercises.json").read_text(encoding="utf-8"))
    require(len(exercises) == len({item["version"] for item in exercises}) == 8, "Expected 8 different exercises")
    for item in exercises:
        require(item["version"] in EXPECTED and all(item[k].strip() for k in ("title", "role", "prompt", "ask")), item["version"])
        branches = item["paths"]
        require(len(branches) == 2 and branches[0][0] != branches[1][0], item["version"])
        require(all(len(b) == 4 and all(v.strip() for v in b) for b in branches), item["version"])
    content(HOME / "practice.md")
    content(HOME / "start.md")
    updated = page
    for name, data in (("releases", rows), ("exercises", exercises), ("work", work)):
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
        start = f'<script id="{name}" type="application/json">'
        head, sep, rest = updated.partition(start)
        require(sep and "</script>" in rest, INDEX)
        updated = head + sep + payload + "</script>" + rest.partition("</script>")[2]
    for path, value in ((INDEX, updated), (CSV, as_csv(rows)), (ISSUES, as_csv(jobs)),
                        (CASES, as_csv(cases)), (BOOK, markdown(rows, work))):
        if check:
            require(path.read_bytes() == value.encode(), f"Refresh {path} with python3 scripts/r15_plan.py")
        else:
            path.write_bytes(value.encode())
    print(f"{len(rows)//2} milestones, {len(rows)} releases, {len(rows)*len(FIELDS)} fields, "
          f"{len(exercises)} exercises, {len(jobs)} tickets, {len(cases)} checks, "
          f"{symbols.cache_info().currsize} source files, dependencies and effort verified")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    main(cli.parse_args().check)
