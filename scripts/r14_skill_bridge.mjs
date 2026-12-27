/** Test-only loopback facade for the upstream local plugin, not the Python Product server. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, writeFile, appendFile } from "node:fs/promises";
import { createServer } from "node:http";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const root = resolve(process.argv[2]);
const scratch = resolve(process.argv[3]);
const load = (file) => import(pathToFileURL(join(root, file)).href);
const prior = JSON.parse(await readFile(new URL("../docs/r13/memos/upstream-skill-probe.json", import.meta.url)));
const digests = {
  ...prior.upstream.sourceFilesSha256,
  "core/retrieval/ranker.ts": "c3ac5133f9433e0ee312102c6228745ce9250446d418465774b6abfe0e1341df",
};
for (const file of Object.keys(digests)) {
  const digest = createHash("sha256").update(await readFile(join(root, file))).digest("hex");
  assert.equal(digests[file], digest, file);
}
const { openDb } = await load("core/storage/connection.ts");
const { runMigrations } = await load("core/storage/migrator.ts");
const { makeSkillsRepo } = await load("core/storage/repos/skills.ts");
const { buildQuery } = await load("core/retrieval/query-builder.ts");
const { runTier1 } = await load("core/retrieval/tier1-skill.ts");
const { rank } = await load("core/retrieval/ranker.ts");
const db = openDb({filepath: join(scratch, "plugin.db"), agent: "r14-synthetic"});
runMigrations(db, join(root, "core/storage/migrations"));
const skills = makeSkillsRepo(db);
const config = {
  tier1TopK: 3, tier2TopK: 5, tier3TopK: 2, candidatePoolFactor: 4,
  weightCosine: 0.6, weightPriority: 0.4, mmrLambda: 0.7, includeLowValue: false,
  rrfConstant: 60, minSkillEta: 0.1, minTraceSim: 0.25, tagFilter: "auto",
  keywordTopK: 20, relativeThresholdFloor: 0.2, skillEtaBlend: 0.15,
  smartSeed: true, smartSeedRatio: 0.7, multiChannelBypass: true,
};
const cube = "r14-synthetic";
const now = 1800000000000;
async function dispatch(route, body) {
  assert.equal(body.user_id, "r14-synthetic");
  if (route === "/product/add") {
    assert.deepEqual(body.writable_cube_ids, [cube]);
    const id = body.info.antifomo_record_id;
    const content = body.messages[0].content;
    const name = content.match(/^适用情形：(.+)$/mu)[1];
    skills.insert({
      id, name, invocationGuide: content, status: "active",
      procedureJson: { decisionGuidance: { preference: [content], antiPattern: [] } },
      sourcePolicyIds: [body.info.antifomo_digest], sourceWorldModelIds: [], evidenceAnchors: [],
      eta: 0.8, gain: 0, support: 2, trialsAttempted: 0, trialsPassed: 0,
      createdAt: now, updatedAt: now, version: 1, vec: null,
    });
    return [{memory_id: id, cube_id: cube}];
  }
  assert.equal(route, "/product/search");
  assert.deepEqual(body.readable_cube_ids, [cube]);
  const query = buildQuery({reason: "turn_start", userText: body.query});
  const tier1 = await runTier1({repos: {skills}, config}, {
    kind: "embedded", queryVec: null, rawText: body.query, ftsMatch: query.ftsMatch,
    patternTerms: query.patternTerms, exactIdentifiers: query.exactIdentifiers,
  });
  const { ranked } = rank({
    tier1, tier2Traces: [], tier2Episodes: [], tier3: [], config, now,
    limit: Math.min(config.tier1TopK, body.top_k), exactIdentifiers: query.exactIdentifiers,
  });
  const ids = ranked.map(row => row.candidate.refId);
  await appendFile(join(scratch, "queries.jsonl"), JSON.stringify({query: body.query, ids}) + "\n");
  return {text_mem: [{cube_id: cube, memories: ids.map(id => ({id}))}]};
}
const server = createServer(async (req, res) => {
  if (!process.env.R14_TEMP_TOKEN || req.headers.authorization !== "Bearer " + process.env.R14_TEMP_TOKEN) {
    res.writeHead(403).end();
    return;
  }
  try {
    assert.equal(req.method, "POST");
    req.setEncoding("utf8");
    let raw = "";
    for await (const chunk of req) {
      raw += chunk;
      assert(raw.length < 131072);
    }
    const data = await dispatch(req.url, JSON.parse(raw));
    res.writeHead(200, {"content-type": "application/json"});
    res.end(JSON.stringify({code: 200, data}));
  } catch (error) {
    console.error(error);
    res.writeHead(400).end();
  }
});
server.listen(0, "127.0.0.1", async () => {
  await writeFile(join(scratch, "bridge.json"), JSON.stringify({
    node: process.versions.node, sqlite: db.raw.prepare("select sqlite_version() v").get().v,
    upstream: {...prior.upstream, sourceFilesSha256: digests}, config,
  }));
  await writeFile(join(scratch, "port"), String(server.address().port));
});
process.on("SIGTERM", () => server.close(() => db.close()));
