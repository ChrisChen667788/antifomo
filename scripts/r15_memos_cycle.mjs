/** Temporary synthetic training archive. No generated draft is ever sent back to Anti-FOMO. */
import assert from "node:assert/strict";

const text = { type: "string" };
const confidence = { type: "number", minimum: 0, maximum: 1 };
const array = (items, maxItems = 2) => ({ type: "array", items, maxItems });
const object = properties => ({ type: "object", properties, required: Object.keys(properties), additionalProperties: false });
const triple = array(object({label: text, description: text, evidenceIds: array(text)}), 1);

function schema(op, prompt) {
  if (op.startsWith("retrieval.")) {
    const count = [...prompt.matchAll(/^\d+\. \[/gm)].length || 10;
    return object({ranked: array({enum: Array.from({length: count}, (_, i) => i + 1)}, 4),
      sufficient: {type: "boolean"}});
  }
  if (op.startsWith("l2.")) return object({title: text, trigger: text, action: text, rationale: text,
    caveats: array(text), confidence, support_trace_ids: array(text)});
  if (op.startsWith("l3.")) return object({title: text, domain_tags: array(text), environment: triple,
    inference: triple, constraints: triple, body: text, confidence, supersedes_world_ids: array(text, 0)});
  if (op === "skill.crystallize") return object({name: text, display_title: text, summary: text,
    parameters: array(text, 0), preconditions: array(text), steps: array(object({title: text, body: text})),
    examples: array(object({input: text, expected: text}), 1), tools: array(text, 0),
    decision_guidance: object({preference: array(text), anti_pattern: array(text)}), tags: array(text)});
  throw new Error("Unsupported synthetic experiment operation");
}

function completionClient(port, calls) {
  assert(/^\d+$/.test(port));
  return {provider: "llama.cpp", model: "local-gguf", async completeJson(messages, options) {
    const op = options.op;
    const record = {op, ok: false};
    calls.push(record);
    const start = performance.now();
    const prompt = messages.map(m => "<|im_start|>" + m.role + "\n" + m.content + "<|im_end|>\n")
      .join("") + "<|im_start|>assistant\n<think>\n\n</think>\n\n";
    try {
      const response = await fetch("http://127.0.0.1:" + port + "/completion", {
        method: "POST", redirect: "error", signal: AbortSignal.timeout(90000),
        headers: {"content-type": "application/json"},
        body: JSON.stringify({prompt, json_schema: schema(op, prompt), temperature: 0, seed: 178,
          n_predict: op.startsWith("retrieval.") ? 80 : 500, cache_prompt: true, stream: false}),
      });
      assert(response.ok, "Local completion status " + response.status);
      const body = await response.json();
      const value = JSON.parse(body.content);
      options.validate?.(value);
      Object.assign(record, {ok: true, generated: body.tokens_predicted, value});
      return {raw: body.content, value, provider: this.provider, servedBy: this.provider, model: this.model};
    } catch (error) {
      record.error = error.name;
      throw error;
    } finally {
      record.elapsed_ms = Math.round(performance.now() - start);
    }
  }};
}

export async function runCycle({db, load, cards, queries, config, now, vector, cycle, port}) {
  const {makeRepos} = await load("core/storage/repos/index.ts");
  const {turnStartRetrieve} = await load("core/retrieval/retrieve.ts");
  const {runTier2} = await load("core/retrieval/tier2-trace.ts");
  const {backprop} = await load("core/reward/backprop.ts");
  const {applySkillFeedback} = await load("core/skill/skill.ts");
  const {runFeedbackExperience} = await load("core/experience/feedback-builder.ts");
  const {DEFAULT_CONFIG: {algorithm}} = await load("core/config/defaults.ts");
  const {rootLogger: log} = await load("core/logger/index.ts");
  const repos = makeRepos(db);
  const namespace = {agentKind: "openclaw", profileId: "org-synthetic"};
  const calls = [];
  const llm = port ? completionClient(port, calls) : null;
  const history = [];
  const mapping = new Map();
  const ids = new Set(cycle.approved);
  const seed = [];
  for (const [i, card] of cards.entries()) {
    const {id, title, content, months, trace, project, world, stage} = card;
    assert(ids.has(id) && project !== cycle.destination);
    if (cycle.paired && id.startsWith("B")) {
      mapping.set(id,id);
      continue;
    }
    const idx = cards.length + queries.length + i * 3;
    const ts = now - months * 30 * 86400000;
    const sessionId = "se_" + id;
    const episodeId = "ep_" + id;
    const policyId = "po_" + id;
    const worldId = "wm_" + id;
    const traceIds = ["tr_" + id + "_1", "tr_" + id + "_2"];
    for (const ref of [id, episodeId, policyId, worldId, ...traceIds]) mapping.set(ref, id);
    repos.sessions.upsert({id: sessionId, agent: "openclaw", startedAt: ts, lastSeenAt: ts + 100, meta: {project}});
    repos.episodes.insert({id: episodeId, sessionId, startedAt: ts, endedAt: ts + 100, traceIds,
      status: "closed", rTask: 1, meta: {project}});
    const traces = [trace, content].map((summary, j) => ({
      id: traceIds[j], episodeId, sessionId, ts: ts + j, turnId: ts + j, userText: title, agentText: summary,
      summary, toolCalls: [], reflection: null, alpha: 0.5, rHuman: 1, tags: [stage],
      vecSummary: vector(idx + j), vecAction: null, schemaVersion: 1,
    }));
    const {updates} = backprop({traces, gamma: 0.95, rHuman: 1, decayHalfLifeDays: 365, now});
    for (const [j, row] of traces.entries()) {
      Object.assign(row, {value: updates[j].value, priority: updates[j].priority});
      repos.traces.insert(row);
    }
    const feedbackId = "fb_prior_" + id;
    repos.feedback.insert({id: feedbackId, ts: ts + 100, episodeId, traceId: traceIds[1],
      channel: "explicit", polarity: "positive", magnitude: 1, rationale: content, raw: {}});
    const policy = {id: policyId, title, trigger: trace, procedure: content, verification: "回看当前项目原件",
      boundary: "不得直接套用旧客户事实", support: 1, gain: 0.3, status: "active",
      sourceEpisodeIds: [episodeId], sourceTraceIds: traceIds, sourceFeedbackIds: [feedbackId], inducedBy: "approved-synthetic",
      decisionGuidance: {preference: [content], antiPattern: []},
      vec: vector(idx + 1), createdAt: ts, updatedAt: ts};
    repos.policies.insert(policy);
    repos.worldModel.insert({id: worldId, title, body: world, structure: {
      environment: [{label: stage, description: world, evidenceIds: [policyId]}], inference: [], constraints: []},
      domainTags: [stage], confidence: 0.8, policyIds: [policyId], sourceEpisodeIds: [episodeId],
      inducedBy: "approved-synthetic", vec: vector(idx + 2), createdAt: ts, updatedAt: ts,
      version: 1, status: "active"});
    const skill = repos.skills.getById(id);
    repos.skills.upsert({...skill, sourcePolicyIds: [policyId], sourceWorldModelIds: [worldId],
      createdAt: ts, updatedAt: ts});
    history.push({id, project, months, rewards: updates.map(u => ({value: u.value, priority: +u.priority.toFixed(4)}))});
    seed.push({traces, policy});
  }

  const options = {...algorithm.retrieval, ...config, lightweightMemory: false};
  if (cycle.paired) {
    const raw=repos.skills.searchByVector.bind(repos.skills);
    repos.skills.searchByVector=(v,k,opts)=>raw(v,k,{...opts,hardCap:10000});
    // One mutable factor: update two reviewed skill weights. Candidate content is immutable.
    const read = async (i, client) => {
      const ctx = {agent:"openclaw", reason:"turn_start", userText:queries[i], sessionId:"new-"+i};
      const start = performance.now();
      const {stats, packet} = await turnStartRetrieve({repos,namespace,now:()=>now,config:options,
        embedder:{embed:async()=>vector(cards.length+i)},llm:client},ctx);
      assert(stats.embedding.ok);
      const refs = [...new Set(packet.snippets.map(s=>mapping.get(s.refId)))];
      assert(refs.every(ref=>ids.has(ref)), "Unexpected source in paired study");
      return {refs,ms:performance.now()-start,filter:stats.llmFilterOutcome,
        counts:[stats.tier1Count,stats.tier2Count,stats.tier3Count]};
    };
    const pairs=[];
    for(const i of queries.keys()){
      const before=await read(i,null);
      const reranked=llm?await read(i,llm):null;
      pairs.push({before,reranked});
    }
    const changes=[];
    const feedbackIds = ids.has("SA") && ids.has("CA") ? ["SA", "CA"] : ["S3", "C2"];
    for(const [id,outcome] of [[feedbackIds[0],"trial.pass"],[feedbackIds[1],"trial.fail"]]){
      const before=repos.skills.getById(id).eta;
      applySkillFeedback(id,outcome,{repos,log,config:algorithm.skill,bus:{emit(){}}});
      const after=repos.skills.getById(id).eta;
      assert(outcome==="trial.pass"?after>before:after<before);
      changes.push({id,before,after});
    }
    for(const i of queries.keys())pairs[i].after=await read(i,null);
    return {pairs,changes,llm_calls:calls.length,llm_valid:calls.filter(c=>c.ok).length};
  }
  const trials = [];
  for (const [i, query] of queries.entries()) {
    const vec = vector(cards.length + i);
    const ctx = {agent: "openclaw", reason: "turn_start", userText: query, sessionId: "new-" + i};
    const deps = {repos, namespace, now: () => now, config: options, embedder: {embed: async () => vec}};
    const rollup = await runTier2(deps, {queryVec: vec, tags: [], structuralFragments: [], includeLowValue: false});
    async function recall(client) {
      const {stats, packet} = await turnStartRetrieve({...deps, llm: client}, ctx);
      const counts = [stats.tier1Count, stats.tier2Count, stats.tier3Count];
      assert(stats.embedding.ok && counts.every(c => c > 0), "Missing retrieval tier");
      assert(cycle.denied.every(item => !JSON.stringify(packet).includes(item.canary)));
      const refs = packet.snippets.map(s => {
        const ref = mapping.get(s.refId);
        assert(ids.has(ref), "Unreleased candidate");
        return {kind: s.refKind, ref, origin: s.refId};
      });
      return {counts, filter: stats.llmFilterOutcome, refs};
    }
    const mechanical = await recall(null);
    const filtered = llm ? await recall(llm) : null;
    trials.push({query, expected: cycle.expected[i], actor: cycle.actors[Math.floor((i % 8) / 2)],
      vector_only_episode_candidates: rollup.episodes.length, mechanical, filtered});
  }
  assert(trials.some(t => t.vector_only_episode_candidates > 0));
  // Outcomes are synthetic observations after evaluation. They never train the test queries.
  const feedback = [];
  const deps = {repos, log, config: algorithm.skill, bus: {emit() {}}};
  for (const [i, passed] of [[0, true], [6, false]]) {
    const id = cards[i].id;
    const trace = seed[i].traces[1];
    const before = repos.skills.getById(id).eta;
    const after = applySkillFeedback(id, passed ? "trial.pass" : "trial.fail", deps);
    assert(passed ? after.eta > before : after.eta < before);
    const row = {id: "fb_" + id, ts: now, episodeId: trace.episodeId, traceId: trace.id,
      channel: "explicit", polarity: passed ? "positive" : "negative", magnitude: 1,
      rationale: passed ? "复核成功，下次应先查立项和标包再判断两条记录是否重复。" :
        "本次失败，不要把另一份合同的首响时限直接沿用到本工单。", raw: {}};
    repos.feedback.insert(row);
    const result = await runFeedbackExperience({feedback: row, trace,
      episode: {id: trace.episodeId, traceIds: [trace.id], rTask: passed ? 1 : -1}},
    {repos, namespace, embedder: null, now: () => now});
    const learned = repos.policies.getById(result.policyId);
    assert(learned && learned.skillEligible === passed);
    feedback.push({skill: id, passed, before, after: after.eta, policy_type: learned.experienceType,
      eligible_for_skill: learned.skillEligible, created: result.created});
  }
  // Confirm that next-session retrieval actually reads the updated rows.
  const {runTier1} = await load("core/retrieval/tier1-skill.ts");
  for (const item of feedback) {
    const index = cards.findIndex(card => card.id === item.skill);
    const candidates = await runTier1({repos, config: options},
      {kind: "embedded", queryVec: vector(index), rawText: cards[index].title});
    const readback = candidates.find(c => c.refId === item.skill);
    assert.equal(readback?.eta, item.after);
    item.retrieved_eta = readback.eta;
  }
  const drafts = {};
  if (llm) {
    const {induceDraft} = await load("core/memory/l2/induce.ts");
    const {abstractDraft} = await load("core/memory/l3/abstract.ts");
    const {crystallizeDraft} = await load("core/skill/crystallize.ts");
    const {verifyDraft} = await load("core/skill/verifier.ts");
    const subset = seed.slice(6, 8);
    const evidence = subset.flatMap(item => item.traces);
    const policies = subset.map(item => item.policy);
    const l2 = await induceDraft({evidenceTraces: evidence, episodeIds: policies.flatMap(p => p.sourceEpisodeIds),
      signatureLabel: "服务核查", charCap: 500}, {llm, log});
    const l3 = await abstractDraft({cluster: {key: "service", policies, domainTags: ["服务"],
      centroidVec: null, avgGain: 0.3, cohesion: 0.5, admission: "loose"},
    evidenceByPolicy: new Map(subset.map(item => [item.policy.id, item.traces]))},
    {llm, log, config: algorithm.l3Abstraction});
    const skill = await crystallizeDraft({policy: policies[0], evidence: subset[0].traces,
      namingSpace: cards.map(c => c.title)}, {llm, log, config: algorithm.skill});
    drafts.l2 = l2.ok;
    drafts.l3 = l3.ok;
    drafts.skill = skill.ok;
    if (skill.ok) drafts.verification = verifyDraft({draft: skill.draft, evidence: subset[0].traces}, {log});
  }
  return {history, trials, feedback, drafts, calls, generated_published: 0};
}
