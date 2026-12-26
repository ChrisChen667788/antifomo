import { launch, open, cases } from "./session.mjs";
import fs from "node:fs";
const paired = process.argv.includes("--paired");
const head = process.argv.includes("--r27") ? "R27" : "R26";
if (paired && head !== "R26")
  throw Error("Pairing uses the historical R25/R26 fixtures only");
const profiles = {
  admin: [
    "林岚",
    "销售",
    "仅保留未结的两项客户行动",
    "核对安全评审，取消后回原控件",
  ],
  editor: [
    "陈晗",
    "售前",
    "找出唯一的断网复核条款并查阅",
    "单独核对验收表三条原文",
  ],
  finance: ["周远", "财务", "核对付款条件及金额", "查找回款办理凭据和经办人"],
  legal: ["余晴", "法务", "找出范围外事项及非标限制", "确认法务会签意见与版本"],
  delivery: [
    "宋唯",
    "交付",
    "核对验收条件和客户责任",
    "查阅签收依据并回到会签摘要",
  ],
  manager: [
    "顾衡",
    "负责人",
    "查阅三个部门的通过意见",
    "追溯签发到交付预审的处理顺序",
  ],
  service: [
    "沈悦",
    "服务",
    "找出工单首响至关单记录",
    "查验复测改善幅度与复核人",
  ],
  backup: [
    "郑帆",
    "代岗",
    "查找灰度切换的回退方法",
    "核对接收人及工单复开权限边界",
  ],
};
export async function trial(p, role, task, touch, repeat, path, version) {
  const w = p.locator("[data-workflow]").first();
  const label = (s) => w.getByRole("button", { name: s }).first();
  const disclosure = (s) => w.locator("summary").filter({ hasText: s }).first();
  const out = {
    version,
    role,
    persona: profiles[role][0],
    job: profiles[role][1],
    task: profiles[role][2 + task],
    device: touch ? "390 dark touch" : "1440 mouse",
    round: repeat ? 2 : 1,
    actions: [],
    miss: 0,
    hint: false,
    ok: false,
  };
  const click = async (l, s) => {
    out.actions.push(s);
    await (touch ? l.tap() : l.click());
  };
  const words = async (...xs) => {
    const visible = await w.innerText();
    return xs.every((x) => visible.includes(x));
  };
  const read = async (a, ...xs) => {
    if (!(await words(...xs))) {
      // Read summary labels first. Only prioritise an entry if the rendered label
      // contains one of the requested facts. Do not inspect collapsed text.
      const keywords =
        role === "service" && !task
          ? ["首响", "关单"]
          : role === "backup" && !task
            ? ["回退方法"]
            : role === "manager" && task
              ? ["签发", "预审"]
              : [];
      const scores = [];
      for (const name of a) {
        const link = disclosure(name);
        const caption = (await link.isVisible()) ? await link.innerText() : "";
        scores.push({
          name,
          score: keywords.filter((t) => caption.includes(t)).length,
        });
      }
      const names =
        repeat && path
          ? [path]
          : scores.sort((a, b) => b.score - a.score).map((e) => e.name);
      for (let n of names) {
        if (!(await disclosure(n).isVisible())) continue;
        await click(disclosure(n), n);
        if (await words(...xs)) {
          out.path = n;
          break;
        }
        out.miss++;
      }
    }
    return await words(...xs);
  };
  if (role === "editor") await w.locator("[aria-label=搜索条款]").waitFor();
  else if (role === "admin")
    await w.getByText("客户与我方行动", { exact: true }).first().waitFor();
  else
    await disclosure(
      ["service", "backup"].includes(role)
        ? "最近的正式工单状态"
        : "最近办理记录",
    ).waitFor({ timeout: 9000 });
  const waitFocus = async () => {
    await p
      .waitForFunction(
        () => {
          const t = document.activeElement,
            r = t.getBoundingClientRect();
          return (
            t.tagName === "BUTTON" &&
            r.top >= 0 &&
            r.bottom <= innerHeight &&
            document
              .elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)
              ?.closest("button") === t
          );
        },
        null,
        { timeout: 2000 },
      )
      .catch(() => {});
  };
  const start = performance.now();
  try {
    if (role === "admin" && !task) {
      await click(label(/^未结行动/), "未结行动");
      let only = label(/^只看未结/);
      if ((await only.getAttribute("aria-pressed")) !== "true")
        await click(only, "只看未结");
      const list = w.locator("[data-section=steps]");
      out.observed = await list.locator("li:visible").count();
      out.ok =
        out.observed === 2 &&
        !(await list.innerText()).includes("已核回执") &&
        (await list.innerText()).includes("安排财务和采购联合评审");
    } else if (role === "admin") {
      if (!repeat || !path) await click(label(/^待跟进角色/), "待跟进角色");
      const target = label(/核对客户角色.*安全评审/);
      await click(target, "核对安全评审");
      const entered = await label(/^取消$/).isVisible();
      await click(label(/^取消$/), "取消");
      await waitFocus();
      out.ok =
        entered &&
        (await target.evaluate(
          (e) =>
            document.activeElement === e &&
            e.getBoundingClientRect().top >= 0 &&
            e.getBoundingClientRect().bottom <= innerHeight,
        ));
      if (out.ok) out.path = "安全评审";
    } else if (role === "editor") {
      const lots = w.locator("select").first(),
        rows = w.locator('[aria-label="标包条款"] button');
      const lot = await lots
        .locator("option")
        .filter({ hasText: "专项长标" })
        .innerText();
      out.actions.push("专项长标");
      await lots.selectOption({ label: lot });
      await rows.nth(79).waitFor();
      const search = w.locator('[aria-label="搜索条款"]');
      if (
        task &&
        (await w.locator('[aria-label="按原件筛选条款"]').isVisible())
      ) {
        out.actions.push("原件筛选");
        await w
          .locator('[aria-label="按原件筛选条款"]')
          .selectOption({ label: "服务验收.xlsx" });
      } else {
        let q = task ? "服务验收.xlsx" : repeat && path ? path : "断网 复核";
        out.actions.push(q);
        await search.fill(q);
        if (!task && (await rows.count()) !== 1) {
          out.miss++;
          out.hint = true;
          q = "夜间断网";
          out.actions.push(q);
          await search.fill(q);
        }
        if (!task) out.path = q;
      }
      out.observed = await rows.count();
      if (!task && out.observed === 1) {
        await click(rows.first(), "查阅条款");
        out.ok =
          (await words("园区夜间断网演练", "注明恢复时间")) &&
          (await label(/^返回条款/).isVisible());
      } else if (task)
        out.ok =
          out.observed === 3 &&
          (await rows.allInnerTexts()).every((e) =>
            e.includes("服务验收.xlsx"),
          );
    } else if (role === "finance") {
      out.ok = task
        ? await read(
            ["最近办理记录"],
            "周远 · 财务 · 登记回款",
            "一期回款凭据已核对",
          )
        : await read(
            ["查看付款条件"],
            "付款日期与条件",
            "验收后 30 日内付款",
            "360000.00",
          );
    } else if (role === "legal") {
      out.ok = task
        ? await read(
            ["查看通过意见", "最近办理记录"],
            "余晴 · 法务 · v2 · 已核对首批门店范围",
          )
        : await read(
            ["查看付款条件"],
            "未含二期门店与外部系统改造",
            "服务范围以首批门店清单为准",
          );
    } else if (role === "delivery") {
      if (!task)
        out.ok = await read(
          ["查看付款条件"],
          "提供脱敏问题集及测试环境",
          "50 路并发复测合格，客户服务中心签字",
        );
      else {
        await click(label("前往办理"), "前往办理");
        let valid = await words("客户验收单已签收", "宋唯 · 交付 · v8");
        await click(label("返回会签摘要"), "返回会签摘要");
        await waitFocus();
        out.ok =
          valid &&
          (await label("前往办理").evaluate(
            (e) =>
              e === document.activeElement &&
              e.getBoundingClientRect().top >= 0 &&
              e.getBoundingClientRect().bottom <= innerHeight,
          ));
      }
    } else if (role === "manager") {
      out.ok = task
        ? (await read(
            ["查看通过意见", "最近办理记录"],
            "提交交付预审",
            "签发当前版本",
          )) &&
          (await w.innerText()).indexOf("提交交付预审") <
            (await w.innerText()).indexOf("签发当前版本")
        : await read(
            ["查看通过意见", "最近办理记录"],
            ...["财务 · v3", "法务 · v2", "交付 · v4"].map(
              (x) => x + " · 已核对首批门店范围",
            ),
          );
    } else if (role === "service") {
      out.ok = task
        ? await read(
            ["变更、验收"],
            "680 → 238",
            "65.00%",
            "复核续约依据 · 顾衡",
          )
        : await read(
            ["变更、验收", "最近的正式工单状态"],
            "核实并关单",
            "登记首响",
            "新建正式工单 ·",
          );
    } else {
      out.ok = task
        ? (await read(["变更、验收"], "销售接收依据 · 林岚", "复测通过")) &&
          !(await label("重新打开").isVisible())
        : await read(
            ["最近的正式工单状态", "变更、验收"],
            "回退方法 · 切回原索引并恢复旧分片配置",
            "风险 · 高",
          );
    }
  } catch (e) {
    out.error = e.message.split("\n")[0].slice(0, 115);
  }
  out.ms = Math.round(performance.now() - start);
  return out;
}
const b = await launch(),
  results = { R25: [], [head]: [] };
const tasks = Object.keys(cases).flatMap((role) =>
  [false, true].map((touch) => ({ role, touch })),
);
async function worker() {
  while (tasks.length) {
    const { role, touch } = tasks.shift(),
      memory = { R25: [], [head]: [] };
    for (let round of [0, 1])
      for (let i of [0, 1]) {
        const order =
          (Number(touch) + round + i) % 2 ? ["R25", "R26"] : ["R26", "R25"];
        for (const version of paired ? order : [head]) {
          const { ctx, p, faults } = await open(b, role, {
            baseline: version === "R25",
            ...(touch && { touch, dark: true, width: 390, height: 844 }),
          });
          try {
            const row = await trial(
              p,
              role,
              i,
              touch,
              round,
              memory[version][i],
              version,
            );
            if (row.ok) memory[version][i] = row.path;
            if (faults.length) row.faults = faults;
            results[version].push(row);
            console.log(
              version,
              role,
              touch,
              i,
              round,
              row.ok,
              row.actions.join("→"),
              row.observed ?? "",
              row.ms,
              row.error ?? "",
            );
            fs.writeFileSync(
              "personas-" + version + ".json",
              JSON.stringify(results[version], null, 2),
            );
          } finally {
            await ctx.close();
          }
        }
      }
  }
}
try {
  await Promise.all([worker(), worker()]);
} finally {
  await b.close();
}
if (
  results[head].length !== 64 ||
  results[head].some((r) => !r.ok || r.faults || r.error)
)
  process.exitCode = 1;
