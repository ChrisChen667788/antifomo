# R3 commercial runtime contract

Date: 2026-10-30. Task: R2-212-04 (stable task ID in the R3 plan).

This runtime is opt-in for registered commercial business stages. It uses an actual LangGraph `StateGraph` compiled with a SQL-backed `BaseCheckpointSaver`. The existing `ResearchWorkflowEngine`, three-node research graph, and `ResearchJob` implementation are unchanged. Existing research jobs do not acquire durable recovery guarantees merely because these new tables exist.

## Ownership and storage

- `CommercialRun` is the authoritative business queue, actor, space, frozen request, budget, cancellation and output revision. `queued → running → succeeded/failed/cancelled/reconcile_required` is independent of technical LangGraph thread state.
- `CommercialStageCheckpoint` stores a versioned JSON input, input digest, versioned stage implementation identifier, attempt, fencing generation, and committed JSON output/digest. `schema_version=1` is validated before reusing a result.
- `CommercialGraphCheckpoint` and `CommercialGraphWrite` store actual LangGraph checkpoints and pending writes in SQL. No `InMemorySaver` or pickle is used. Each claim generation has the technical thread ID `<run UUID>:<fence>`; restart creates a new technical thread and rehydrates already committed business stage results.
- `CommercialToolCall` stores a reservation before a metered/external read, then success or unknown outcome. It retains the conservative charge ceiling until a result is receipted or an owner reconciles the outcome.
- Each run has one existing `TaskEnvelope`. The envelope owns the frozen execution proposal and existing `TaskReceipt` chain; the runtime adds read-policy, completion, stop, cancel and reconciliation receipts to that chain. A run is not another approval ledger.

The schema migration and application router/model registration are performed by the integration change. The runtime itself never runs `create_all`, migrates a database, or connects to a model.

## Trusted API contract

All endpoints authenticate `current_principal`. Actor IDs are server-owned, additional request fields are rejected, and each operation rechecks the shared `KnowledgeSpace` ACL. A member/account/space revocation is checked again by the worker before stages, tool reservations, heartbeats, checkpoints and completion.

| Method and path | Minimum role | Result |
| --- | --- | --- |
| `POST /api/commercial/runs` | editor | Create or return the exact idempotent run, automatically create/bind its frozen TaskEnvelope |
| `GET /api/commercial/runs?space_id=<UUID>` | viewer | Up to 100 runs, newest first, from that space only |
| `GET /api/commercial/runs/{id}` | viewer | Run, stage summaries, budget and tool receipts |
| `POST /api/commercial/runs/{id}/cancel` | editor | `{ "reason": "..." }`; fence the current worker, revoke the governing envelope, preserve audit history |
| `POST /api/commercial/runs/{id}/reconcile` | owner | Resolve one unknown call from receipt evidence; never authorize a new external write |

Creation fields: `space_id`, `workflow_key`, `stages:[{key,version}]`, `input_payload`, `idempotency_key`, `budget_minor_units` (default 0), `max_tool_calls` (default 20), `max_runtime_seconds` (default 600), optional `task_envelope_id`. Reusing a key with a different actor, input, stage contract or budget is a conflict. A supplied envelope must have the exact commercial contract, owner, read scope, `ask` mode, plan/content/effects digests and budget. The frozen request includes maximum tool calls.

Automatic envelopes use `deadline=None` so concurrent creation has a stable request digest. The frozen `budget.max_runtime_seconds` is enforced from the envelope's original `created_at`, including queue/reconciliation time; an explicit deadline on a supplied envelope is also enforced. No request replay resets that clock. Callers needing a new deadline must create a new run and idempotency key.

An automatic read-policy receipt identifies `system:commercial.read_policy.v1` and explicitly records `human_approval=false`. It does not insert a `TaskApproval`, impersonate a person, or grant external side effects. A completed run provides `revision` and `output_digest`; material use and approval belong to `CommercialDraft`/revision/ReviewBinding. The response therefore reports `review.status=managed_by_review_binding` and `external_write_supported=false`.

The detail/list response includes `id`, `space_id`, `actor_id`, `task_envelope_id`, `workflow_key`, `status`, `fence`, `revision`, `output_digest`, `output_payload`, `error_code`, `budget_minor_units`, `spent_minor_units`, `reserved_minor_units`, `tool_calls_used`, `max_tool_calls`, `created_at`, `updated_at`, `stages`, `tool_calls`, `execution_engine`, `external_write_supported` and `review`. This release has no HTTP endpoint for executing arbitrary handler names or code.

## Worker and business-stage interface

```python
from app.services.commercial_runtime import StageDefinition, execute_run

def source_snapshot(ctx, stage_input):
    # stage_input = {"request": original_input, "outputs": prior_stage_outputs}
    return ctx.call_tool(
        "official_source.read.v1",
        idempotency_key="source-body-v1",
        input_payload={"source_id": stage_input["request"]["source_id"]},
        call=approved_read_adapter,  # server-defined; never a client-supplied URL executor
        cost_ceiling=0,
    )

execute_run(
    isolated_or_configured_session_factory,
    run_id=run_id,
    worker_id="commercial-worker-1",
    registry={"source_snapshot": StageDefinition("1", source_snapshot)},
)
```

The source/assessment integration owns workflow admission, input schema and input-object ACL checks, its fixed registry and stage ordering, the approved source/tool adapters, and any domain writes. A source ID in input is not permission to read an arbitrary object's content. Every input must belong to the run's authorized scope; derived outputs inherit that scope. Authentication material remains inside configured adapters and must never be passed in stage input/output or tool-result payloads.

`claim_run(factory, run_id, worker_id, lease_seconds=60)` atomically changes `queued` or expired `running` to `running`, increments `fence`, and returns `RunLease` (or `None` if not claimable). All worker writes use a conditional SQL update matching running status, worker ID, fence and a live lease. `heartbeat(factory, lease)` and `StageContext.check_active()` renew a live lease after authorization; an expired worker cannot revive its own lease. A different process can reclaim only an expired generation. `execute_run` performs claim, actual LangGraph invocation, and output commit; it rejects unregistered stage versions.

Stage handlers return finite JSON objects only (maximum 2 MB per serialized object). They must be read-only/pure apart from registered adapters, use `StageContext.call_tool` for all billable/external calls, and use transactionally idempotent domain-write adapters where those are added later. This is an execution contract, not a Python sandbox; a malicious or noncompliant server handler can bypass it. No filesystem, Session, provider client, secret or callable is serialized. Pure uncommitted calculations can repeat after a crash; committed stage results are reused. Changing implementation or schema versions requires a new run rather than silently interpreting old state.

`call_tool` supports read effects only. It reserves a tool-call slot and `cost_ceiling` atomically before calling, rejects calls beyond the run ceiling/count, and reuses the exact previous successful call by `(run, stage, idempotency_key)`. Currency is CNY and costs are integer minor units. `actual_cost` is optional and defaults conservatively to the ceiling; it must not exceed the reservation. Tokens are not independently metered in this slice. Provider adapters must use bounded timeouts and heartbeat during long work; there is no autonomous heartbeat thread or scheduler in this module.

## Failure and reconciliation semantics

- Worker/process death before a stage commit: after lease expiry another process starts the graph, reuses all committed stage results, and re-executes only uncommitted pure work. Tests actually terminate one child process with `os._exit` and start another process against the same temporary SQLite database.
- Death/exception after a tool reservation and before receipt: the reserved call becomes `unknown`, and normal recovery enters `reconcile_required`. There is no automatic repeat of a potentially billable call. An unknown HTTP outcome does not mean the provider did not execute.
- Owner reconciliation requires `tool_call_id`, `resolution` (`succeeded`/`failed`), `output_payload`, `actual_cost`, `evidence_ref` and `note`. Evidence and actor are retained. Resolving all calls successfully can requeue a reconciliation-blocked run, subject to renewed ACL, original deadline, and frozen contract checks. A failed result ends that run.
- Cancel/revocation: no new tool reservation or output publication is allowed after the fence/ACL check fails. Cancellation does not recall a read already sent to an external provider. In-flight reservations are retained as unknown. Owners may reconcile accounting on failed/cancelled runs, but those runs stay failed/cancelled and their envelope cannot be revived.
- Old fence: it cannot heartbeat, reserve a tool, append a graph checkpoint, or commit a stage/output after a new generation claims or cancellation changes the fence.
- Errors persisted in the ledger are bounded codes, not provider exception bodies. Uncertain costs remain reserved and visible. No automated external write, CRM update, message sending, submission or bid action is supported.

## Validation and remaining boundary

Run the synthetic suite without a real database or model:

```sh
cd backend
DATABASE_URL=sqlite:///:memory: LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false \
  .venv311/bin/python -m pytest tests/test_commercial_runtime.py -q
```

The suite exercises actual LangGraph persistence, process death/restart, concurrent create/claim, fencing, live ACL removal, cancel during execution, cancelled-call reconciliation, budget reservation and replay, unknown outcomes, frozen-contract/schema checks, result integrity, API scope and actor spoof rejection. It uses the installed LangGraph 1.2.5 and temporary SQLite files with foreign keys and WAL enabled. No real model/provider, PostgreSQL deployment, production migration, throughput, customer acceptance or background scheduler has been validated by this suite. Source ingestion and assessment must separately integrate and test their handlers before their workflow is described as durable.
