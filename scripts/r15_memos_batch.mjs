/** Isolated component probe. Called from r15_memos_batch.py with synthetic, pre-approved records. */
import { createInterface } from "node:readline";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [root, scratch, dim, port] = process.argv.slice(2);
const load = (file) => import(pathToFileURL(join(root, file)).href);
const pkg = JSON.parse(await readFile(join(root, "package.json")));
assert.equal(pkg.name, "@memtensor/memos-local-plugin");
assert.equal(pkg.version, "2.0.16-beta.1");
const { openDb } = await load("core/storage/connection.ts");
const { runMigrations } = await load("core/storage/migrator.ts");
const { makeSkillsRepo } = await load("core/storage/repos/skills.ts");
const { buildQuery } = await load("core/retrieval/query-builder.ts");
const { runTier1 } = await load("core/retrieval/tier1-skill.ts");
const { rank } = await load("core/retrieval/ranker.ts");
const { cards, queries, cycle } = JSON.parse(await readFile(join(scratch, "input.json")));
const bytes = await readFile(join(scratch, "vectors.f32"));
const size = Number(dim);
assert.equal(bytes.length, (cards.length + queries.length + (cycle ? 3 * cards.length : 0)) * size * 4);
const vector = i => new Float32Array(bytes.buffer, bytes.byteOffset + i * size * 4, size);
const config = {
  tier1TopK: 3, tier2TopK: 5, tier3TopK: 2, candidatePoolFactor: 4,
  weightCosine: 0.6, weightPriority: 0.4, mmrLambda: 0.7, includeLowValue: false,
  rrfConstant: 60, minSkillEta: 0.1, minTraceSim: 0.25, tagFilter: "auto",
  keywordTopK: 20, relativeThresholdFloor: 0.2, skillEtaBlend: 0.15,
  smartSeed: true, smartSeedRatio: 0.7, multiChannelBypass: true,
};
const now = Date.UTC(2026, 11, 13);
const db = openDb({filepath: join(scratch, "approved.db"), agent: "r15-synthetic"});
try {
  runMigrations(db, join(root, "core/storage/migrations"));
  const skills = makeSkillsRepo(db);
  const names = new Set();
  db.tx(() => {
    cards.forEach(({id, title, content}, index) => {
      let name = title;
      while (names.has(name)) name += " · " + index;
      names.add(name);
      skills.insert({
        id, name, invocationGuide: content, status: "active",
        procedureJson: { decisionGuidance: { preference: [content], antiPattern: [] } },
        sourcePolicyIds: [id], sourceWorldModelIds: [], evidenceAnchors: [],
        eta: 0.8, gain: 0, support: 2, trialsAttempted: 0, trialsPassed: 0,
        createdAt: now, updatedAt: now, version: 1, vec: vector(index),
      });
    });
  });
  const scan=[];
  if (cycle?.paired) {
    const raw=skills.searchByVector.bind(skills);
    for (const i of [0, cards.length-1]) {
      const probe=cap=>raw(vector(i),3,{hardCap:cap}).map(r=>r.id??r.refId);
      scan.push({ordinal:i+1,key:cards[i].id,standard:probe(5000),fixed:probe(10000)});
    }
    skills.searchByVector=(v,k,opts)=>raw(v,k,{...opts,hardCap:10000});
  }
  const results = [];
  async function search(i) {
    const query = queries[i];
    const start = performance.now();
    const compiled = buildQuery({reason: "turn_start", userText: query});
    const tier1 = await runTier1({repos: {skills}, config}, {
      kind: "embedded", queryVec: vector(cards.length + i), rawText: query, ftsMatch: compiled.ftsMatch,
      patternTerms: compiled.patternTerms, exactIdentifiers: compiled.exactIdentifiers,
    });
    const { ranked } = rank({
      tier1, tier2Traces: [], tier2Episodes: [], tier3: [], config, now,
      limit: config.tier1TopK, exactIdentifiers: compiled.exactIdentifiers,
    });
    return {query, ranked: ranked.map(r => r.candidate.refId),
      elapsed_ms: +((performance.now() - start).toFixed(3)),
      channels: ranked.map(r => r.candidate.channels.map(c => c.channel))};
  }
  if (port === "--interactive") {
    assert(!cycle);
    const input = createInterface({ input: process.stdin, crlfDelay: Infinity });
    const next = (value) => process.stdout.write("AF-RESULT " + JSON.stringify(value) + "\n");
    next({ready: true});
    for await (const line of input) {
      const index = Number(line);
      assert(Number.isInteger(index) && index >= 0 && index < queries.length);
      const result = await search(index);
      results.push(result);
      next({index, ranked: result.ranked});
    }
  } else {
    for (const i of queries.keys()) results.push(await search(i));
  }
  const source = {};
  const files = ["core/retrieval/ranker.ts", "core/retrieval/tier1-skill.ts", "core/retrieval/query-builder.ts"];
  if (cycle) files.push("core/retrieval/retrieve.ts", "core/retrieval/tier2-trace.ts",
    "core/retrieval/tier2-experience.ts", "core/retrieval/tier3-world.ts", "core/skill/skill.ts",
    "core/skill/lifecycle.ts", "core/skill/crystallize.ts", "core/skill/verifier.ts",
    "core/experience/feedback-builder.ts", "core/reward/backprop.ts", "core/memory/l2/induce.ts",
    "core/memory/l3/abstract.ts", "core/retrieval/llm-filter.ts", "core/config/defaults.ts");
  for (const file of files) {
    source[file] = createHash("sha256").update(await readFile(join(root, file))).digest("hex");
  }
  const out = {plugin: pkg.version, source, node: process.version, card_count: cards.length, results};
  if (cycle?.paired)out.scan=scan;
  if (cycle) {
    const { runCycle } = await import("./r15_memos_cycle.mjs");
    out.cycle = await runCycle({ db, load, skills, cards, queries, config, now, vector, cycle, port });
  }
  await writeFile(join(scratch, "plugin.json"), JSON.stringify(out));
} finally {
  db.close();
}
