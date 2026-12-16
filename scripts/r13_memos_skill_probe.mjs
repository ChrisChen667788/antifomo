/**
 * Probe upstream MemOS local-plugin Tier-1 on synthetic commercial skills.
 * Invoke with the upstream package directory and output JSON path, using tsx.
 * Only temporary databases created here are written, archived or deleted.
 */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [root, output] = process.argv.slice(2);
if (!root || !output) throw new Error("Expected upstream package directory and output JSON path");
const fromSource = (...parts) => path.join(path.resolve(root), ...parts);
const load = (file) => import(pathToFileURL(fromSource(file)).href);
const { openDb } = await load("core/storage/connection.ts");
const { runMigrations } = await load("core/storage/migrator.ts");
const { makeSkillsRepo } = await load("core/storage/repos/skills.ts");
const { buildQuery } = await load("core/retrieval/query-builder.ts");
const { runTier1 } = await load("core/retrieval/tier1-skill.ts");

const {fixtures, queries} = JSON.parse(await readFile(
  new URL("../docs/r13/memos/role-skill-cases.json", import.meta.url), "utf8"));
const sha = (s) => createHash("sha256").update(s).digest("hex");
const temp = await mkdtemp(path.join(os.tmpdir(), "antifomo-memos-skill-"));
const opened = new Set();
function open(label) {
  const db = openDb({ filepath: path.join(temp, label + ".db"), agent: "antifomo-synthetic-probe" });
  opened.add(db);
  runMigrations(db, fromSource("core/storage/migrations"));
  return { db, skills: makeSkillsRepo(db) };
}
function close(store) {
  store.db.close();
  opened.delete(store.db);
}
function insert(store, [id, role, name, step, boundary], status = "active") {
  const now = 1800000000000;
  store.skills.insert({
    id, name, invocationGuide: [role,step,boundary].join("；"), status,
    procedureJson: { decisionGuidance: { preference: [step], antiPattern: [boundary] } },
    sourcePolicyIds: ["synthetic-source-" + id], sourceWorldModelIds: [],
    evidenceAnchors: [], eta: 0.8, gain: 0, support: 2, trialsAttempted: 0, trialsPassed: 0,
    createdAt: now, updatedAt: now, version: 1, vec: null,
  });
}
async function find(store, text) {
  const compiled = buildQuery({reason: "turn_start", userText: text});
  const t0 = performance.now();
  const hits = await runTier1({
    repos: {skills: store.skills}, config: {
      tier1TopK: 3, candidatePoolFactor: 2, keywordTopK: 20, minSkillEta: 0.25, minTraceSim: 0.2,
    },
  }, {kind: "embedded", queryVec: null, rawText: text, ftsMatch: compiled.ftsMatch,
    patternTerms: compiled.patternTerms, exactIdentifiers: compiled.exactIdentifiers});
  const elapsedMs = Number((performance.now() - t0).toFixed(3));
  return {elapsedMs, candidates: hits.map(h=>({
    id: h.refId, status: h.status, sources: h.sourcePolicyIds,
    preference: h.decisionGuidance.preference, antiPattern: h.decisionGuidance.antiPattern,
    channels: h.channels.map(c=>c.channel),
  }))};
}
const countRate = (rows) => ({
  queries: rows.length, top1: rows.filter(r=>r.top1).length, inFirst3: rows.filter(r=>r.inFirst3).length,
});
try {
  let main = open("A");
  const control = open("B");
  const empty = await find(main, "标包答疑");
  assert.equal(empty.candidates.length, 0);
  for (const f of fixtures) insert(main, f);
  const trials = [];
  for (const [expected, query, type] of queries) {
    const result = await find(main, query);
    const ids = result.candidates.map(h=>h.id);
    const first = result.candidates.find(h=>h.id===expected);
    if (first) {
      assert(first.sources.includes("synthetic-source-" + expected));
      const correct = fixtures.find(row=>row[0]===expected);
      assert(first.preference.includes(correct[3]) && first.antiPattern.includes(correct[4]));
    }
    trials.push({expected, query, type, top1: ids[0]===expected, inFirst3:ids.slice(0,3).includes(expected), ...result});
  }
  const unrelated = await find(main, "古代乐器箜篌");
  const foreign = await find(control, "签发承诺");
  assert.equal(foreign.candidates.length,0);
  insert(main, ["draft","售前","候选示例草稿","候选示例草稿仅供评审。","尚未由责任岗批准。"], "candidate");
  const unapproved = await find(main, "候选示例草稿");
  assert(unapproved.candidates.some(h=>h.id==="draft" && h.status==="candidate"));
  main.skills.setStatus("delivery","archived",1800000000001);
  const archived = await find(main, "验收口径");
  assert(!archived.candidates.some(h=>h.id==="delivery"));
  assert.equal(main.skills.getById("delivery").status, "archived");
  close(main); main = open("A");
  const reopened = await find(main, "验收口径");
  assert(!reopened.candidates.some(h=>h.id==="delivery"));
  main.skills.deleteById("delivery");
  close(main); main = open("A");
  assert.equal(main.skills.getById("delivery"), null);
  const deleted = await find(main, "签发承诺");
  assert(!deleted.candidates.some(h=>h.id==="delivery"));
  const untouched = await find(main,"技术偏离表");
  assert(untouched.candidates.some(h=>h.id==="presales"));
  const manifest = JSON.parse(await readFile(fromSource("package.json"),"utf8"));
  const files = await Promise.all(["core/retrieval/query-builder.ts","core/retrieval/tier1-skill.ts",
      "core/storage/connection.ts","core/storage/migrator.ts","core/storage/repos/skills.ts"]
    .map(async file=>[file,sha(await readFile(fromSource(file)))]));
  const expectedSource = {
    "core/retrieval/query-builder.ts": "6782f300976eb634812364b66a5804f9cea771e10cb253ece006d5625e9ef0c3",
    "core/retrieval/tier1-skill.ts": "aa598c6998dce7ad12bb227ba9ca4692ec670450d239a15d9fb2f1308cdab6a6",
    "core/storage/connection.ts": "302e8f4844b4ebd3c8adb1794aee3e9a8ee4a9f91dc29dd0c167b91438c2009c",
    "core/storage/migrator.ts": "6e4d0ae88a7e73aa8a3d15a52a6729b6b2572cbad4ae4299bf287375402f4450",
    "core/storage/repos/skills.ts": "2e5d90a23d71d1618c48a14bdc1951f77eba49c792c334bb0bd8906e4e3b46bc"
};
  assert.deepEqual(Object.fromEntries(files),expectedSource,"Pinned MemOS sources differ");
  const report={
    observedAt:new Date().toISOString(), product:"Anti-FOMO isolated feasibility probe",
    upstream:{ commit:"3a16e5fe3048a209f722806f4123fa2e533588fd", package:manifest.name, version:manifest.version, sourceFilesSha256:Object.fromEntries(files) },
    runtime:{node:process.versions.node, sqlite:main.db.raw.prepare("select sqlite_version() v").get().v},
    mode:"Upstream local-plugin SQLite Tier-1 candidate retrieval using FTS5 and pattern matching; no embeddings, hosted API, LLM, automatic extraction or final injector",
    input: {activeSyntheticSkills:fixtures.length, skillFixtureSha256:sha(JSON.stringify(fixtures)), querySha256:sha(JSON.stringify(queries))},
    summary: {all:countRate(trials), term:countRate(trials.filter(r=>r.type==="term")),
      paraphrase:countRate(trials.filter(r=>r.type==="paraphrase"))},
    trials,
    controls:{emptyRows:empty.candidates.length,unrelatedQueryResultIds:unrelated.candidates.map(h=>h.id),
      isolatedSecondDatabaseIds:foreign.candidates.map(h=>h.id), unapprovedCandidateReturned:true,
      archivedNotRetrieved:true, archivedRowRetained:true, archiveSurvivedReopen:true,
      deletedRowAbsentAfterReopen:true,deletedNotRetrieved:true,otherActiveSkillPreserved:true},
  };
  await writeFile(path.resolve(output),JSON.stringify(report,null,2)+"\n");
  console.log(JSON.stringify(report.summary));
} finally {
  for (const db of opened) db.close();
  await rm(temp,{recursive:true,force:true});
}
