// Run with Node 22 from the checkout, optionally passing an output JSON path.
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import puppeteer from "puppeteer-core";
import { runFieldCheckBrowser } from "./r5_field_check_browser_steps.mjs";
import { runPocInteractionFaults } from "./r5_interaction_browser_steps.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const python =
  process.env.R5_PYTHON || path.join(root, "backend/.venv311/bin/python");
const receipt = path.resolve(
  process.argv[2] ?? path.join(os.tmpdir(), "r5-interaction-faults.json"),
);
const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "af-interaction-browser-"));
const webDir = path.join(tmp, "web");
const run = promisify(execFile);
const env = {
  ...process.env,
  COMMERCIAL_TEAM_MODE: "true",
  WECHAT_AGENT_AUTO_START: "false",
  PENDING_ITEM_RECOVERY_ENABLED: "false",
  RESEARCH_JOB_WORKER_ENABLED: "false",
  DATABASE_URL: "sqlite:///" + path.join(tmp, "delivery.sqlite"),
  LLM_PROVIDER: "mock",
  STRATEGY_LLM_PROVIDER: "mock",
  COMMERCIAL_MEMORY_CONFIG_PATH: "",
  LANGCHAIN_TRACING_V2: "false",
  LANGSMITH_TRACING: "false",
  NEXT_TELEMETRY_DISABLED: "1",
};
const children = [];
let browser;

async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) =>
    socket.once("error", reject).listen(0, "127.0.0.1", resolve),
  );
  const port = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  return port;
}
function start(command, args, cwd) {
  const child = spawn(command, args, {
    cwd,
    env,
    stdio: ["ignore", "pipe", "pipe"],
    detached: true,
  });
  children.push(child);
  let log = "";
  for (const stream of [child.stdout, child.stderr])
    stream.on("data", (chunk) => {
      log = (log + chunk).slice(-2400);
    });
  child.on("error", (err) => {
    log += err.message;
  });
  return { child, log: () => log };
}
async function waitServer(url, proc) {
  const end = Date.now() + 120000;
  while (Date.now() < end) {
    if (proc.child.exitCode !== null || proc.child.signalCode) break;
    try {
      if ((await fetch(url, { signal: AbortSignal.timeout(2500) })).ok) return;
    } catch {}
    await delay(250);
  }
  throw new Error("Local test server did not become ready: " + proc.log());
}
try {
  await fs.mkdir(webDir);
  // Next writes config and types at startup. Run a snapshot of the source so concurrent
  // QA and the user's own dev server can continue using the original checkout.
  for (const name of [
    "src",
    "public",
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "next.config.ts",
    "postcss.config.mjs",
  ]) {
    await fs.cp(path.join(root, name), path.join(webDir, name), {
      recursive: true,
    });
  }
  await fs.symlink(
    path.join(root, "node_modules"),
    path.join(webDir, "node_modules"),
    "dir",
  );
  const apiPort = await freePort();
  let webPort = await freePort();
  while (webPort === apiPort) webPort = await freePort();
  const api = "http://127.0.0.1:" + apiPort,
    web = "http://127.0.0.1:" + webPort;
  env.NEXT_PUBLIC_API_BASE_URL = api;
  env.COMMERCIAL_CORS_ORIGINS = web;
  const webServer = start(
    process.execPath,
    [
      path.join(root, "node_modules/next/dist/bin/next"),
      "dev",
      "--webpack",
      "-H",
      "127.0.0.1",
      "-p",
      String(webPort),
    ],
    webDir,
  );
  const seedCode = [
    "from pathlib import Path",
    "import sys",
    "sys.path.insert(0, 'scripts')",
    "from r5_delivery_replay import run",
    "folder = Path(sys.argv[1])",
    "run(folder, browser_fixture=folder / 'access.json')",
  ].join("\n");
  const webReady = waitServer(web + "/commercial", webServer);
  await Promise.all([
    webReady,
    run(python, ["-c", seedCode, tmp], { cwd: root, env, timeout: 180000 }),
  ]);
  const fixture = JSON.parse(
    await fs.readFile(path.join(tmp, "access.json"), "utf8"),
  );
  assert.equal(fixture.synthetic, true);
  const backend = start(
    python,
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(apiPort),
    ],
    path.join(root, "backend"),
  );
  await waitServer(api + "/healthz", backend);
  browser = await puppeteer.launch({
    headless: true,
    userDataDir: path.join(tmp, "chrome-profile"),
    executablePath:
      process.env.CHROME_PATH ??
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  });
  if (process.argv.includes("--field-checks")) {
    const result = await runFieldCheckBrowser({browser,fixture,web,api});
    await fs.writeFile(receipt, JSON.stringify(result, null, 2) + "\n");
    console.log("2.23 field verification passed");
  } else {
    const summary = await runPocInteractionFaults({ browser, fixture, web, api });
    const audit = [
      "import sqlite3,sys",
      "from contextlib import closing",
      "with closing(sqlite3.connect(sys.argv[1])) as db:",
      '    matches = db.execute(\'SELECT revision FROM commercial_work_record_revisions WHERE record_id = ? ORDER BY revision\', (sys.argv[2].replace("-", ""),)).fetchall()',
      "    assert matches and [r[0] for r in matches] == list(range(1, int(sys.argv[3]) + 1))",
      "    print(len(matches))",
    ].join("\n");
    const { stdout } = await run(
      python,
      [
        "-c",
        audit,
        path.join(tmp, "delivery.sqlite"),
        fixture.local_poc.id,
        String(summary.final_revision),
      ],
      { cwd: root, env },
    );
    summary.stored_revision_count_after_revocation = Number(stdout.trim());
    await fs.writeFile(receipt, JSON.stringify(summary, null, 2) + "\n");
    console.log("2.18 interaction fault rehearsal passed");
  }
} finally {
  try {
    if (browser) await browser.close();
  } finally {
    for (const child of children) {
      try {
        process.kill(-child.pid, "SIGTERM");
      } catch (err) {
        if (err.code !== "ESRCH") throw err;
      }
    }
    await Promise.all(
      children.map((child) =>
        child.exitCode !== null || child.signalCode
          ? undefined
          : new Promise((resolve) => child.once("exit", resolve)),
      ),
    );
    await fs.rm(tmp, { recursive: true, force: true, maxRetries: 5 });
  }
}
