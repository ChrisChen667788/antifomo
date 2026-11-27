# R3 2.12 trusted identity and shared space ACL

Implemented contract (local code and isolated tests; no production migration or deployment performed).

## Identity and authorization

- `app.services.commercial_identity.Principal(user_id, session_id=None, persona='sales')` is the internal principal. HTTP callers obtain it exclusively from `current_principal(request, db=Depends(get_db))`; the dependency always authenticates, even in legacy mode. Do not construct it from request payloads, actor headers or frontend state.
- Bearer tokens contain 256 random bits. Only SHA-256 digests are stored in `commercial_sessions`, with absolute expiry and revocation time. `/api/me`, ACL and session checks query server state; tokens contain no cached roles. Logout and password rotation revoke existing access. Bearer tokens remain reusable during their valid session; they are not claimed to be single-use tokens. Replay after expiry/revocation is rejected.
- Credentials use PBKDF2-HMAC-SHA256 with 600,000 iterations and random 128-bit salts; no plaintext passwords or raw tokens are persisted. Passwords are 12–1024 characters; five failed attempts lock the account for five minutes. Deploy behind TLS and an ingress login-rate limit; this implementation is not SSO/MFA.
- `require_role(db, space_id, principal, minimum_role='viewer') -> KnowledgeSpace` queries the existing `KnowledgeSpace` and `KnowledgeSpaceMembership`. Role order is viewer < reviewer < editor < owner; unknown roles fail closed. No second ACL table is introduced. Inactive spaces/users are denied; cross-space and absent-space requests return the same 403. Owner transfer is not supported by membership CRUD.
- `persona` is a separate UI/business role: sales / sa / product. Offline bootstrap defaults existing-space grants to reviewer / editor / editor respectively, and permits an explicit viewer/reviewer/editor override. A newly created space always belongs to its creating owner. Persona never acts as an authorization bypass or changes membership on login.

## HTTP contracts

| Method and path | Contract |
|---|---|
| POST `/api/commercial/auth/login` | JSON `{username,password}`; returns `{access_token,token_type:'bearer',expires_at}`. No signup/demo fallback. Login response is no-store. |
| GET `/api/me` | Authorization: Bearer; `{user_id,persona,spaces:[{space_id,name,role}]}`. No password or token hash. |
| POST `/api/commercial/auth/logout` | Revokes the current session; 204. Reusing it returns 401. |
| GET `/api/commercial/spaces` | `{spaces:[{space_id,name,role}]}` for the authenticated account. |
| GET `/api/commercial/spaces/{space_id}/members` | Space owner only; `{space_id,members:[{user_id,role}]}`. |
| PUT `/api/commercial/spaces/{space_id}/members/{user_id}` | Owner only; JSON `{role:'viewer'|'reviewer'|'editor'}`. Target must be an active provisioned account. Does not create users, change persona or replace the owner. |
| DELETE `/api/commercial/spaces/{space_id}/members/{user_id}` | Owner only; idempotent 204; deleting owner is 409. Existing bearer loses space access on the next request. |

## Team-mode boundary

`COMMERCIAL_TEAM_MODE=false` defaults to compatibility mode. Set true for the governed team app. Integrate `CommercialTeamModeMiddleware` in main, and pass `allowed_routes=((METHOD, FULLMATCH_REGEX), ...)` for each reviewed migrated API. Defaults only cover the above identity/member routes and governed TaskEnvelope proposals. There is no blanket `/api/commercial/*` allow. All other `/api*`, docs/schema and websocket surfaces fail closed, including old Focus/task/export/webhook endpoints. OPTIONS is admitted only when its requested method/path is allowed; the inner CORS middleware must validate origin/headers. An allowed path is not authentication: its handler must still use `current_principal` and live scope checks. Protect all commercial responses with no-store at integration.

Old Decision Studio and WorkBuddy routers additionally reject team mode through a router dependency. Legacy Decision Studio no longer accepts `X-Anti-Fomo-Actor-Id` as authentication; a bearer selects its persisted user, otherwise only the existing demo behavior is retained in non-team mode. Legacy no-secret WorkBuddy signature behavior is preserved only in compatibility mode; in team mode the entire unmigrated webhook is rejected before parsing/execution, including otherwise valid, unsigned, stale and repeated requests. This is a disabled integration, not a newly secured/replay-safe live webhook protocol.

TaskEnvelope trusted proposals require `request_payload.space_id`; ACL is checked on creation and each read/approval/cancel/reconcile. User and receipt actor come from the session; payload actor/approver strings cannot select an identity. Idempotency keys are namespaced by user+space. Existing envelopes remain user-owned (members cannot approve another user's legacy envelope; cross-user review is the separate new review API). Allowed scopes are task:read, artifact:read/write, research:read and knowledge:read, for ask/plan only. Internal draft writing requires editor; approval/cancel/reconcile require reviewer and ownership. Agent mode, arbitrary/external scopes and manual success reconciliation are denied. Existing execution remains unavailable; approval never runs a legacy task or callback.

## Offline bootstrap

Root integration owns migration imports and application registration. First migrate an explicitly chosen database, then run from `backend/`:

```bash
DATABASE_URL='sqlite:////absolute/path/to/team.db' .venv311/bin/python -m app.services.commercial_identity --username owner --name 'Team Owner' --persona product --space-name 'Commercial Team'
```

Password is requested twice with terminal echo disabled; it is not accepted as a command-line option or printed. The command prints only user/space IDs. For another account in an existing space, use `--space-id UUID --persona sales` with optional `--role viewer|reviewer|editor`. Updating an existing credential requires explicit `--reset-password` and revokes all its sessions. Keep operating-system access to this offline command/database restricted to administrators. The CLI does not create schema, provision public registration or read/write any unrelated database.

## Verification and limits

Isolated SQLite tests cover salted hashes, forged actor headers, two-space isolation, live role downgrades/removal, expired/revoked/password-rotated sessions, no demo fallback on new APIs, member self-elevation/owner protection, server-owned envelope actor/idempotency, rejected external scopes, legacy route denial and CORS preflight. Existing task-envelope tests are included for compatibility. No production credentials, real database, paid model calls, outbound callbacks or customer records are used. Deployment still requires migration, explicit middleware allowlist integration, TLS and real operational review.

## Commercial workspace client

`/commercial` uses a dedicated typed API client. Its origin is the deployment's `NEXT_PUBLIC_API_BASE_URL` (default localhost:8000), never the legacy localStorage override; bearer tokens remain only in the mounted React page state. Fetch uses no-store, credentials omit and redirect error. A 401 clears the session and current workspace; a 403 hides cached workspace content until permission refresh. Space changes unmount prior forms. Draft revision conflicts preserve local input until explicit reload, and reviews carry the exact revision/digest/purpose with stale/effective indicators. Owner-only member controls call the same live ACL API. Optional memory provider switches are persisted as configuration only; they do not establish a provider connection or external disclosure authorization.

Component/API tests exercise authentication expiry, revoked access, version conflict, draft creation and review, stale reviews, space switching, profile persistence including memory policy, member removal and cancellation. These are isolated mocked HTTP/component checks, not a claim of browser-to-production acceptance.
