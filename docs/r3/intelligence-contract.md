# R3 2.13 intelligence contract

2026-10-30. Implementation in progress; no real-site availability or production acceptance claim.

All API requests authenticate a real Principal. Owner creates/updates sources, editor queues a fetch/import or changes watchlists, viewer reads. `audience=owner` sources also restrict all reads and operations to their owner. `access_revoked` blocks all historical evidence access; pausing collection preserves historical read access. Source update changes the full configuration with `expected_revision`; queued runs freeze configuration revision and fail closed if it changes. Disabling/changing a watchlist invalidates its queued runs at stage and commit boundaries. Explicit source fetches without a watchlist are independent of watchlist enablement.

## Sources

- `GET /api/intelligence/sources?space_id=UUID` → SourceOut array, scoped.
- `POST /api/intelligence/sources` → SourceOut. Body: `space_id,idempotency_key,name,entry_url,kind,parser_key,approved_domains,authorization_ref,audience,status,max_pages,max_items,max_bytes,interval_minutes`.
- `PATCH /api/intelligence/sources/{id}` → SourceOut. Body: full SourceConfig plus `expected_revision,access_revoked=false`; optimistic conflict 409.
- `GET /api/intelligence/sources/{id}/health` → `{source_id,last_status,error_code,last_success_at,next_due_at,attempts:[{run_id,status,error_code,captured,created_at}]}`.
- `POST /api/intelligence/sources/{id}/fetch` → CommercialRun detail. Body `{idempotency_key,watchlist_id?:UUID}`. Queue only; worker does actual fetching.
- `POST /api/intelligence/sources/{id}/imports` → `{signals:[SignalOut],captured:int}`. Body `{idempotency_key,url,title,body,native_id?:str,published_at?:ISO8601-with-timezone,authorization_ref}`. Authorized supplied text fallback, no model extraction and no implicit website validation.

SourceConfig schema: kind `industry|company|policy|procurement`; parser `html|rss|ccgp|ggzy|gov_policy` (default html); audience `space|owner` (default space); status `draft|active|paused` (default draft); exact DNS `approved_domains` (no wildcard or substring allow); max_pages 1–5 (default 1), max_items 1–30 (default 10), max_bytes 1024–262144 (default 131072, total decoded response bytes per source run), interval_minutes 5–10080 (default 60). SourceOut is `{id,space_id,owner_id,name,revision,config,status,access_revoked,health:{last_status,error_code,last_success_at,next_due_at}}`. Source authorization is a recorded operator assertion, not a guarantee of website terms or robot permission.

## Signals, evidence, policy and procurement views

`GET /api/intelligence/signals?space_id=UUID&kind?&source_id?` returns SignalOut array; `GET /api/intelligence/signals/{id}` returns one; `GET /api/intelligence/signals/{id}/revisions` returns historical revision payloads; `GET /api/intelligence/evidence/{revision_id}` returns scoped raw/revision/spans. `GET /api/policies?space_id=UUID` and `GET /api/procurement/cases?space_id=UUID` are scoped policy/procurement signal views, not automatic eligibility or bid approval.

Stable service: `get_signal(db, principal, signal_id) -> dict`. It checks live source ACL before returning current evidence. Stable SignalOut:

```text
id, space_id, source_id, canonical_key, kind, state,
revision_id (CollectorDocumentRevision UUID), signal_revision_id, version,
title, url, publisher, published_at, fetched_at, notice_kind,
entity {id,name,identifier_scheme,identifier_value,resolution} | null,
buyer (same entity shape), project {number,package_number,project_key},
facts {field:{value,status,span_ids,raw_text}}, changed_fields, unknowns,
source_health, verification_status, content_sha256, parser_version,
spans [{id,revision_id,text,char_start,char_end,page_no}], attachments
```

`notice_kind`: intention/invitation/correction/result/termination/unknown. Facts keys: `buyer,buyer_identifier,project_number,package_number,notice_number,budget,deadline,published_date,effective_date,eligibility`. Values retain exact quoted text and supporting span IDs; absent values are null/unknown. No inferred date, money amount, eligibility or entity identity is promoted to a confirmed fact. Raw document evidence says what the document states; it does not verify that the company can deliver or qualifies. Strong Chinese entity identity requires a valid unified social credit code including checksum; same name alone yields a candidate local to the source item. Project key exists only with a strong buyer identifier plus project number.

All raw/revision/span IDs are reused from Collector tables, but `CommercialEvidenceScope` supplies the required source/space join. `item_id` is null, so no legacy user-wide Item projection is created. Idempotent versions are immutable; replay of an old revision never rolls the head backward. `changed_fields` compares exact extracted facts/metadata. Attachments are listed as `not_fetched`; arbitrary document/PDF/vision extraction is not implied. 2.14 consumes current `(signal_id,revision_id,span_id,exact_quote)` via `get_signal` only.

## Watchlists and worker

- `GET /api/intelligence/watchlists?space_id=UUID` → array.
- `POST /api/intelligence/watchlists` → `{id,space_id,name,source_ids,keywords,enabled,revision}`. Body `{space_id,name,source_ids:[UUID],keywords:[str],enabled:true,idempotency_key}`.
- `PATCH /api/intelligence/watchlists/{id}` → same. Body `{expected_revision,name,source_ids,keywords,enabled}`.

Keywords are deterministic watchlist filters, not model-ranked confidence. CLI/service schedules only due active sources linked to enabled watchlists, using deterministic due-slot idempotency. Workers run the fixed fetch/record LangGraph stages; HTTP calls use runtime reservations. Source row locks serialize imports/version advances. Failed DNS, forbidden destination, HTTP 403, non-body navigation, unsupported format, parser change and exhausted limits are visible failures, never successful “no new items”. A valid empty RSS/Atom feed can report `empty`. Per-source errors do not disable other sources.

## Memory lineage guard

`source_guard(db,principal,scope,refs)->bool` checks the authenticated actor and delegates evidence refs to `source_subject_allowed(db,space_id,project_id,subject_user_id,refs)->bool`. The latter checks a trusted reviewer UUID directly against active account/space membership and private source ownership; it never fabricates a Principal. Evidence ref uses resource_type=evidence, resource_id=CollectorDocumentRevision UUID, revision=SignalRevision.version, content_digest=CollectorDocumentRevision.normalized_sha256. Every pinned revision must still be the current signal revision and source access must remain live. Unknown resource types and non-null project scope fail closed until an explicit project binding is implemented. Old documents remain historically readable while derived memory from obsolete evidence becomes ineligible.

## Additional feedback and exact-content clustering

`POST /api/intelligence/signals/{id}/feedback` requires reviewer and `{revision_id,outcome,reason,target_user_id?}`. Outcomes: `useful`, `duplicate`, `not_relevant`, `expired`, `research_only`, `handoff`, `needs_evidence`. Handoff requires an active space member who can read the source; other outcomes reject a target. Response retains actor and target and states `message_sent=false`. No Slack/email/CRM message is sent.

The signal list groups identical `(kind, normalized body SHA256)` into one visible cluster, returning `cluster_key` and `duplicate_signal_ids`; source-specific signals and revisions remain independently readable. This is deterministic exact-content deduplication, not fuzzy entity merging or semantic clustering. There is no push delivery service in this slice. Budget facts additionally distinguish `ceiling`, `award_amount`, `contract_amount`; temporal facts distinguish `registration_deadline`, `clarification_deadline`, `opening_time` from `deadline` (bid/response cutoff). No date interpretation occurs here.

## Server setup and worker lifecycle

1. Use the existing backend Python 3.11 environment and an operator-selected database. Apply the integrated migrations through 0045 using the deployment's normal backup/migration procedure. This implementation does not create accounts, migrate, or install packages automatically.
2. Bootstrap a real active account/KnowledgeSpace using `app.services.commercial_identity`'s offline operator CLI. Enable team mode and use the existing login session. Create a source with explicit approved DNS hosts, authorization reference, parser and small budgets; activate it only after the operator has reviewed permission and the source's actual structure. There are no default preapproved government sources.
3. Add an enabled watchlist and source IDs. The fetch API returns a queued run; it does not launch an invisible in-process background thread. A trusted operator/runner executes the CLI below from `backend`, with `DATABASE_URL` already selected securely in its environment. Account and space UUIDs are identifiers, not credentials. The service checks live account/space/source ACL on execution.

```sh
# Queue due watchlist sources only; prints queued UUIDs and skipped-source statuses.
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID

# Queue due sources and process this account's pending or lease-expired source runs.
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID --execute

# Restart/recovery: do not enqueue new work; drain existing queued/expired runs.
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID --drain
```

A system scheduler may invoke `--execute` at a chosen interval; no scheduler, daemon, credentials or production deployment is installed by this change. The drain query is bounded to 100 runs and the selected actor/space. Multiple workers use the runtime's atomic claim and fencing. An unexpired running lease is skipped; after worker loss, `--drain` reuses committed fetch/stage receipts. `reconcile_required` is never automatically retried: inspect the run and reconcile the unknown call using the owner API, then drain. A failed run requires a new idempotency key after correcting the source/configuration; replays never reset frozen budgets or deadlines.

Queue admission reserves the source before network work. One queued/running/reconcile-required source run blocks a second run, and the configured interval blocks new calls even after completion (`429 source_rate_limited`). A cancelled rate-limited proposal stays cancelled; retry with a new key when due. The same existing idempotency key returns the original run. Manual authorized import remains available while the source is paused; draft or access-revoked sources cannot import. Source pause/config changes and watchlist disable/revision changes invalidate queued work; they do not undo an already sent read. Errors on one source do not stop drain processing of other sources.

Real HTTP uses proxy-free urllib handlers with exact host checks at entry and redirects, DNS public-address validation, and validation of the actual connected peer before HTTP request bytes (before TLS on HTTPS). It reuses `public_url_guard`'s peer-validated connection classes; it is not a bare URL check followed by unchecked `urlopen`. Only bounded identity-encoded text/HTML/XML bodies are accepted. Generic HTML supports explicit `<main>`/`<article>` bodies and RSS/Atom feeds pointing to those pages. Three additional bounded static templates are described below; unsupported government-site markup, JavaScript rendering, attachment parsing, captcha and robots/terms permission require separate site validation. `HTTP 403` is a visible failure, not permission to bypass the site.

Validation uses `backend/tests/fixtures/commercial_intelligence/gold_cases.json`: exactly 15 entity, 8 procurement and 7 policy examples, all labeled synthetic. Run:

```sh
DATABASE_URL=sqlite:///:memory: LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false \
  .venv311/bin/python -m pytest tests/test_commercial_intelligence.py tests/test_public_url_guard.py -q
```

No real public site, model, paid provider, external write, customer data, production migration or deployed polling process was exercised by those fixtures. Passing the fixed synthetic cases does not imply 95% field coverage on real procurement sites.

Project identity clarification: `project.project_key` denotes the parent project from strong buyer ID + project number. `project.package_key` additionally requires an explicit package number and is null when that number is unknown. Deadline corrections must match a non-null package key as well as the parent project; two unknown packages are never treated as the same package. Exact-content clusters also include notice kind, so a correction/result is not hidden behind an invitation with identical body text. Historical revision payloads retain their own entity/project snapshots.

After evidence has been captured, changing a source's kind requires a new source registration; an edit cannot relabel existing procurement evidence as a policy. Changing other source configuration remains versioned and invalidates queued runs using the old revision.

## Static official-site templates (R2-213-02)

`ccgp` binds only `ccgp.gov.cn` / `www.ccgp.gov.cn` and procurement; `ggzy` binds only `ggzy.gov.cn` / `www.ggzy.gov.cn` and procurement; `gov_policy` binds only `gov.cn` / `www.gov.cn` and policy. Source registration rejects another host or kind. Exact operator-approved domains still apply to every URL and redirect. No source is preapproved or auto-enabled.

The pure parser recognizes named detail/list containers, constrains detail links to official path shapes, and reads explicit next-page links. `max_pages` bounds listing pages, `max_items` bounds details, and the existing runtime bounds total requests/bytes. Unknown layout, empty navigation, ambiguous/off-domain pagination, dynamic placeholders and HTTP failure remain visible failures. Detail-page pagination is not silently truncated; it is explicitly unsupported. Attachments remain metadata with `not_fetched`. Each source revision records the static-template version plus labelled-field parser version in its fingerprint.

`test_commercial_source_parsers.py` has 22 synthetic contract checks covering three templates, pagination, change/dynamic failures, host mismatch and HTTP 403 through the actual durable fetch/record pipeline with injected transport. These fixtures are hand-constructed DOM contracts, not captured official pages or evidence of real-site coverage. Read-only site probing encountered access-limited/dynamic responses; live site availability and permitted use remain pending. The UI exposes these adapters for supervised trials and keeps authorized manual import as a separate, labelled path.
