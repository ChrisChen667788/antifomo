// Browser requests are intercepted before network and passed to actual in-process ASGI apps.
// No listener, external credentials, persisted login, screenshot of real data or production store.
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
const root = fileURLToPath(new URL("../../", import.meta.url));
const { chromium, webkit } = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const worker = String.raw`
import base64, contextlib, hashlib, json, sys, tempfile
from pathlib import Path
from contextlib import ExitStack
from pytest import MonkeyPatch
from fastapi.testclient import TestClient
from app.main import app as production
from team_candidate import create_app
from test_r5_commercial_journey import migrated_team
from test_commercial_v3_volumes import channel,desk,reader
from test_commercial_wave_partner import office,lab,partner
from test_commercial_service_cases import service_basis
from test_bid_documents import pdf
import escalate_team_acceptance as duty
import proof_inbox_acceptance as proof

def no_network(event,args):
    if event=="socket.connect":
        raise PermissionError("offline")
sys.addaudithook(no_network)

def fixture(stack,fn,*args):
    return stack.enter_context(contextlib.contextmanager(fn.__wrapped__)(*args))

def init(stack,mode):
    tmp=Path(stack.enter_context(tempfile.TemporaryDirectory()))
    patch=stack.enter_context(MonkeyPatch.context())
    team=stack.enter_context(contextlib.contextmanager(migrated_team)("sqlite:///"+str(tmp/"r5.sqlite"),patch))
    request=team[0]
    result={}
    apps={}
    if mode=="proof":
        r=reader.__wrapped__(desk.__wrapped__(channel.__wrapped__(team,patch),patch))
        fixture(stack,proof.lab,r)
        oid=r.desk.url.split("/")[-2]
        apps={"proof":create_app(3),"freeze":create_app(4)}
        names=("admin","editor","external")
    elif mode=="service":
        w=fixture(stack,duty.lab,service_basis.__wrapped__(team,tmp),team,tmp,patch)
        oid=w.route.split("/")[4]
        result["caseId"]=w.detail.split("/")[-1]
        w.send("primary","heartbeat")
        w.send("backup","heartbeat")
        w.advance(90)
        apps={"service":create_app(3)}
        names=("admin",)
    elif mode=="partner":
        p=partner.__wrapped__(lab.__wrapped__(fixture(stack,office,team,tmp)))
        p.bind()
        p.accept()
        second=p.invite("finance","B","new")
        p.bind(invite=second,partner_registration="GB:CCC")
        p.send("accept","finance",invite=second,registration="GB:CCC",confirmed=True)
        names=[r["enterprise"] for r in p.get()["items"] if r["status"]=="active"]
        assert len(names)==2 and names[0]==names[1]
        result["invite"]=p.iid
        oid=p.lab.oid
        request=p.lab.request
        first=pdf("Synthetic attachment")
        result["pdf"]=base64.b64encode(first).decode()
        apps={"host":create_app(5,audience="host"),"partner":create_app(5)}
        for app in apps.values():
            app.state.partner_pdf_pins={(oid,p.iid,"A"):frozenset({hashlib.sha256(first).hexdigest()})}
        names=("admin","legal")
    else:
        raise ValueError()
    result.update(oid=oid,tokens={n:request(n,"GET","/api/me").request.headers["authorization"] for n in names})
    clients={}
    for code,app in apps.items():
        app.dependency_overrides.update(production.dependency_overrides)
        clients[code]=stack.enter_context(TestClient(app))
    return result,clients

output=sys.stdout
sys.stdout=sys.stderr
with ExitStack() as resources:
    for line in sys.stdin:
        cmd=json.loads(line)
        if "fixture" in cmd:
            resources.close()
            data,clients=init(resources,cmd["fixture"])
        else:
            c=clients[cmd["screen"]]
            res=c.request(cmd["method"],cmd["path"],headers=cmd["headers"],content=cmd["body"].encode())
            data=dict(status=res.status_code,headers=dict(res.headers),body=base64.b64encode(res.content).decode())
        print(json.dumps(data),file=output,flush=True)
`;
const py = spawn(
  process.env.AF_TEST_PYTHON || "backend/.venv311/bin/python",
  ["-B", "-u", "-c", worker],
  {
    cwd: root,
    env: {
      ...process.env,
      PYTHONPATH: "backend:backend/tests:scripts:scripts/next_wave",
      AF_TEST_CLONE_SCHEMA: "1",
      DATABASE_URL: "sqlite://",
      COMMERCIAL_TEAM_MODE: "false",
      PENDING_ITEM_RECOVERY_ENABLED: "false",
      RESEARCH_JOB_WORKER_ENABLED: "false",
      WECHAT_AGENT_AUTO_START: "false",
      WECHAT_URL_SEARCH_ENABLED: "false",
      LLM_PROVIDER: "mock",
      STRATEGY_LLM_PROVIDER: "mock",
      LANGSMITH_TRACING: "false",
      LANGCHAIN_TRACING_V2: "false",
    },
  },
);
let tail = [];
py.stderr.on("data", (chunk) => {
  tail.push(
    ...chunk
      .toString()
      .split("\n")
      .filter((l) => /^  File |^[a-zA-Z.]+Error:/.test(l))
      .map((l) =>
        l.startsWith("  File ") ? l.split("/").at(-1) : l.split(":")[0],
      ),
  );
  tail = tail.slice(-9);
});
const lines = createInterface({ input: py.stdout })[Symbol.asyncIterator]();
let chain = Promise.resolve();
function send(payload) {
  chain = chain.then(async () => {
    py.stdin.write(JSON.stringify(payload) + "\n");
    const line = await lines.next();
    if (line.done) throw new Error("ASGI worker exited: " + tail.join(" / "));
    return JSON.parse(line.value);
  });
  return chain;
}
const origin = "http://127.0.0.1:39721";
const tmp = await mkdtemp(join(tmpdir(), "af-console-"));
const results = [];
async function exercise(browser, engine) {
  const ctx = await browser.newContext({
    viewport: { width: 320, height: 720 },
    locale: "zh-CN",
    colorScheme: "light",
    serviceWorkers: "block",
    acceptDownloads: true,
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  let fixture,
    screen,
    writeCount = 0,
    postCount = 0;
  page.on("pageerror", (err) => errors.push(err.name));
  await ctx.route("**/*", async (route) => {
    const r = route.request(),
      url = new URL(r.url());
    if (
      url.origin !== origin ||
      url.search ||
      (!/^\/api\/commercial\/opportunities\/[a-f0-9-]{36}\/review-lab\/(proof-inbox|escalate-team|retention|evidence|partner|partner-pdf\/[a-f0-9-]{36})$/.test(
        url.pathname,
      ) &&
        url.pathname !== "/console")
    ) {
      errors.push("unexpected request");
      return route.abort();
    }
    try {
      if (url.pathname === "/console") assert(!r.headers().authorization);
      const body = r.postData() || "";
      if (r.method() === "POST") postCount++;
      if (body.includes("idempotency_key")) writeCount++;
      const resp = await send({
        screen,
        method: r.method(),
        path: url.pathname,
        headers: {
          "Content-Type": "application/json",
          ...(r.headers().authorization
            ? { Authorization: r.headers().authorization }
            : {}),
        },
        body,
      });
      assert(resp.headers["cache-control"]?.includes("no-store"));
      await route.fulfill({ ...resp, body: Buffer.from(resp.body, "base64") });
    } catch (e) {
      errors.push(e.name);
      await route.abort();
    }
  });
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  const fill = (id, v) => page.locator("#" + id).fill(v);
  const see = (s) => page.getByText(s, { exact: true }).first().waitFor();
  const submit = async (t) => {
    await click(t);
    await page.locator("dialog[open]").waitFor();
    await click("确认");
  };
  async function connect(name, who) {
    screen = name;
    await page.goto(origin + "/console");
    await page.locator("#start:enabled").waitFor();
    await fill("project", fixture.oid);
    await fill("token", fixture.tokens[who]);
    await click("进入工作区");
    assert(!(await page.locator("#token").inputValue()));
    assert(!(await page.locator("#project").inputValue()));
  }
  async function check(title) {
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
      "horizontal overflow " + title,
    );
    const text = await page.locator("body").innerText();
    assert(
      !/[a-f\d-]{32,}|Sensitive serial|Certificate required/.test(text),
      "unexpected identifying data",
    );
    assert(!Object.values(fixture.tokens).some((t) => text.includes(t)));
    assert(
      await page.evaluate(
        () =>
          !localStorage.length && !sessionStorage.length && !document.cookie,
      ),
    );
    assert.deepEqual(errors, []);
    results.push(engine + " " + title);
  }
  async function capture(name, width, height) {
    if (engine !== "chromium" || process.env.AF_CAPTURE_CONSOLE !== "1") return;
    const folder = join(root, "output/rollout-100/console-screens");
    await mkdir(folder, { recursive: true });
    const size = page.viewportSize();
    await page.setViewportSize({ width, height });
    await page.evaluate(() => {
      document.activeElement.blur();
      window.scrollTo(0, 0);
    });
    assert(
      !(await page.locator("#token").inputValue()) &&
        !(await page.locator("#project").inputValue()),
    );
    await page.screenshot({
      path: join(folder, name + ".png"),
      fullPage: true,
    });
    await page.setViewportSize(size);
  }
  async function proofRead() {
    await fill("lot", "A");
    await click("读取提醒");
  }
  try {
    fixture = await send({ fixture: "proof" });
    await connect("proof", "admin");
    await proofRead();
    await see("延期后的时间节点");
    await fill("deadline", "2026-12-02");
    await fill("opening", "2026-12-12");
    await fill("performance", "2027-01-16");
    await click("更新站内提醒");
    await click("返回核对");
    assert.equal(writeCount, 0);
    await submit("更新站内提醒");
    await see("待签收");
    await check("proof notify");
    await click("清空并切换");
    assert(!(await page.getByText("待签收", { exact: true }).count()));
    await connect("proof", "editor");
    await proofRead();
    await submit("签收提醒");
    await see("已签收");
    await check("proof ack");
    await connect("proof", "admin");
    await proofRead();
    await see("已签收");
    await check("proof readback");
    await capture("01-proof-inbox", 1240, 920);
    await connect("proof", "external");
    await proofRead();
    await see("当前会话无权办理，请核对项目与岗位。");
    assert(!(await page.locator("#output>*").count()));
    await page.emulateMedia({ colorScheme: "dark" });
    await connect("freeze", "editor");
    await click("选择原件");
    await page.getByRole("button", { name: /^标包 1/ }).click();
    await fill("keep", "2035-01-01");
    await fill("erase", "2030-01-01");
    await submit("上报保留冲突");
    await see("已上报冻结记录");
    await check("retention report");
    await connect("freeze", "admin");
    await click("所有者收件箱");
    await submit("签收冻结记录");
    await see("已签收");
    await check("retention ack");
    await capture("02-retention", 412, 850);
    fixture = await send({ fixture: "service" });
    await connect("service", "admin");
    await click("服务接续");
    await fill("case", fixture.caseId);
    await click("读取值班状态");
    await see("主责 · 离线");
    await submit("检查并接续");
    await see("待接续");
    await check("service escalation");
    await capture("03-service-escalation", 1220, 830);
    await page.emulateMedia({ colorScheme: "light" });
    fixture = await send({ fixture: "partner" });
    async function file(name, who) {
      await connect(name, who);
      await click("读取有效邀请");
      if (name === "host") {
        await see("可办理邀请 · 2");
        const before = postCount;
        await fill("invite", fixture.invite);
        await fill("inviteLot", "B");
        await click("核对附件");
        await see("邀请与标包不匹配，请核对原邀请。");
        assert.equal(postCount, before);
        assert(!(await page.locator("#invite").inputValue()));
        if (who === "admin" && writeCount === 5)
          await check("same enterprise mismatch blocked");
        await fill("invite", fixture.invite);
        await fill("inviteLot", "A");
      }
      await click("核对附件");
    }
    await file("host", "admin");
    await page.locator("#pdf").setInputFiles({
      name: "test.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from(fixture.pdf, "base64"),
    });
    await submit("交付附件");
    await see("未签收");
    await check("partner publish");
    await file("partner", "legal");
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      click("下载并校验 PDF"),
    ]);
    assert.equal(await download.failure(), null);
    await submit("签收附件");
    await see("已签收");
    await check("partner receipt");
    await capture("04-partner-ack", 412, 850);
    await page.setViewportSize({ width: 1260, height: 800 });
    await file("host", "admin");
    await see("已签收");
    await submit("撤回附件");
    await see("暂无可领取附件。");
    await check("withdraw");
    await page.reload();
    await page.locator("#start:enabled").waitFor();
    assert.equal(await page.locator("#token").inputValue(), "");
    assert.equal(writeCount, 8);
    assert(postCount >= 16);
  } finally {
    await ctx.close();
  }
}
try {
  for (const [name, engine] of Object.entries({ chromium, webkit })) {
    const browser = await engine.launch({ headless: true, downloadsPath: tmp });
    try {
      await exercise(browser, name);
    } finally {
      await browser.close();
    }
  }
  console.log(JSON.stringify({ checks: results.length, results }, null, 2));
} finally {
  py.stdin.end();
  await rm(tmp, { recursive: true, force: true });
}
