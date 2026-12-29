from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.collector_external_ingest import router as collector_external_ingest_router
from app.api.collector_ingest import router as collector_ingest_router
from app.api.collector_ocr_routes import router as collector_ocr_router
from app.api.collector_operations import router as collector_operations_router
from app.api.collector_sources import router as collector_sources_router
from app.api.collector_url_resolve import router as collector_url_resolve_router
from app.api.collector_wechat_agent import router as collector_wechat_agent_router
from app.api.collector_wechat_favorites import router as collector_wechat_favorites_router
from app.api.decision_studio import router as decision_studio_router
from app.api.decision_program import router as decision_program_router
from app.api.feedback import router as feedback_router
from app.api.focus_assistant import router as focus_assistant_router
from app.api.items import router as items_router
from app.api.knowledge import router as knowledge_router
from app.api.mobile import router as mobile_router
from app.api.preferences import router as preferences_router
from app.api.product_strategy import router as product_strategy_router
from app.api.product_strategy_operations import router as product_strategy_operations_router
from app.api.product_strategy_human_acceptance import router as product_strategy_human_acceptance_router
from app.api.sessions import router as sessions_router
from app.api.research import router as research_router
from app.api.system import router as system_router
from app.api.task_envelopes import router as task_envelopes_router
from app.api.tasks import router as tasks_router
from app.api.workbuddy import router as workbuddy_router
from app.api.commercial_service_pack import router as commercial_service_pack_router
from app.api.commercial_service_cases import router as commercial_service_cases_router
from app.api.commercial_quality import router as commercial_quality_router
from app.api.commercial_r8_revenue import router as commercial_r8_revenue_router
from app.api.commercial_r8_materials import router as commercial_r8_materials_router
from app.api.commercial_r8_radar import router as commercial_r8_radar_router
from app.api.commercial_track_subscriptions import router as track_subscriptions_router
from app.api.commercial_r9_intake import router as commercial_r9_intake_router
from app.api.commercial_r9_deal import router as commercial_r9_deal_router
from app.api.commercial_r9_delivery import router as commercial_r9_delivery_router
from app.api.commercial_r9_weekly import router as commercial_r9_weekly_router
from app.api.commercial_source_catalog import router as commercial_source_catalog_router
from app.api.commercial_r11_coverage import router as commercial_r11_coverage_router
from app.api.commercial_r11_pursuit import router as commercial_r11_pursuit_router
from app.api.commercial_r12_radar import router as commercial_r12_radar_router
from app.api.commercial_r12_bid import router as commercial_r12_bid_router
from app.api.commercial_r12_success import router as commercial_r12_success_router
from app.api.commercial_r11_delivery import router as commercial_r11_delivery_router
from app.api.commercial_r10_work import router as commercial_r10_work_router
from app.api.commercial_r8_portfolio import router as commercial_r8_portfolio_router
from app.api.commercial_r7_outcomes import router as commercial_outcomes_router
from app.api.commercial_r7_radar import router as commercial_r7_radar_router
from app.api.commercial_practice import router as commercial_practice_router
from app.api.commercial_bidroom import router as commercial_bidroom_router
from app.api.commercial_v5_org import router as commercial_org_router
from app.api.commercial_reference_preview import router as commercial_reference_router, history_router
from app.api.commercial_dealroom import router as commercial_dealroom_router
from app.api.commercial_fulfilment import router as commercial_fulfilment_router
from app.api.commercial_lessons import router as commercial_lessons_router
from app.api.commercial_people import router as commercial_people_router
from app.api.commercial_promises import router as commercial_promises_router
from app.api.commercial_channels import router as commercial_channels_router
from app.api.commercial_r7_sales import router as commercial_r7_sales_router, duty_router as commercial_duty_router
from app.api.commercial_r7_service import router as commercial_r7_service_router
from app.api.commercial_pilot import router as commercial_pilot_router
from app.api.commercial_poc import router as commercial_poc_router
from app.api.commercial_policy import router as commercial_policy_router
from app.api.commercial_citations import router as commercial_citations_router
from app.api.commercial_radar_operations import router as commercial_radar_operations_router
from app.api.commercial_field_checks import router as commercial_field_checks_router
from app.api.commercial_meetings import router as commercial_meetings_router
from app.api.commercial_triage import router as commercial_triage_router
from app.api.commercial_auth import router as commercial_auth_router
from app.api.commercial_workspace import router as commercial_workspace_router
from app.api.commercial_migration import router as commercial_migration_router
from app.api.commercial_playbook import router as commercial_playbook_router
from app.api.commercial_knowledge import router as commercial_knowledge_router
from app.api.commercial_advisory import router as commercial_advisory_router
from app.api.commercial_bid import router as commercial_bid_router
from app.api.commercial_delivery import router as commercial_delivery_router
from app.api.commercial_runs import router as commercial_runs_router
from app.api.commercial_intelligence import router as commercial_intelligence_router
from app.api.commercial_business import router as commercial_business_router
from app.api.commercial_memory import router as commercial_memory_router
from app.api.commercial_connectors import router as commercial_connector_router
from app.api.commercial_slides import router as commercial_slides_router
from app.api.commercial_wave import router as commercial_wave_router
from app.api.commercial_wave_bid import router as commercial_wave_bid_router
from app.api.commercial_wave_coach import router as commercial_wave_coach_router
from app.api.commercial_wave_delivery import router as commercial_wave_delivery_router
from app.api.commercial_wave_partner import router as commercial_wave_partner_router
from app.api.commercial_wave_radar import router as commercial_wave_radar_router
from app.api.commercial_wave_runtime import router as commercial_wave_runtime_router
from app.api.commercial_wave_scan import router as commercial_wave_scan_router
from app.services.commercial_identity import CommercialTeamModeMiddleware
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import engine
from app.db.sqlite_compat import ensure_sqlite_compat_columns
from app.services.item_processing_runtime import start_item_recovery_worker, stop_item_recovery_worker
from app.services.research_job_store import start_research_job_worker, stop_research_job_worker
from app.services.wechat_pc_agent_daemon import read_wechat_agent_status, start_wechat_agent
from app import models  # noqa: F401


settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    startup_init_db()
    try:
        yield
    finally:
        shutdown_background_workers()


app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
from app.services.commercial_memory_config import load_memory_runtime
from app.services.commercial_intelligence import source_guard, source_subject_allowed
app.state.commercial_memory_runtime = load_memory_runtime(
    settings.commercial_memory_config_path,
    source_guard=source_guard,
    source_subject_allowed=source_subject_allowed,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[value.strip() for value in settings.commercial_cors_origins.split(",") if value.strip()] if settings.commercial_team_mode else ["*"],
    expose_headers=["X-Content-Digest", "X-Snapshot-Digest", "Content-Disposition"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Team deployments expose only migrated, identity-bound contracts. Legacy
# single-user handlers are deliberately not made multi-tenant by adding a token.
app.add_middleware(CommercialTeamModeMiddleware, allowed_routes=[
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/review-lab/slides"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/review-lab/slides/(?:probe|plan|import|resume|export|brand|proof|icon-review)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/review-lab/(?:followup|evidence|coach|partner)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/review-lab/(?:bid|delivery|followup|scan|runtime|evidence|coach|partner)"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/review-lab/radar"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/reference-history"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/reference-history"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/priorities"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-cycles(?:/[0-9a-fA-F-]{36})?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-cycles(?:/[0-9a-fA-F-]{36}/(?:actions|advance))?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/response-book/[0-9a-fA-F-]{36}(?:/collaboration|/download|/verify/[0-9a-fA-F-]{36}|/clarifications(?:/[0-9a-fA-F-]{36})?)?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/response-book/[0-9a-fA-F-]{36}(?:/collaboration(?:/(?:package|sheet))?|/reference-options|/bound-review)?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/response-book/[0-9a-fA-F-]{36}/formats/jobs/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/response-book/[0-9a-fA-F-]{36}/formats(?:/inspect|/jobs(?:/[0-9a-fA-F-]{36}/cancel)?|/(?:proof|issued)/(?:docx|pdf)|/issued/zip)?"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/organizations"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/organizations"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/promises/local-runner"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/promises/local-runner"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks/followup(?:/processes)?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks/followup/processes"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks/followup/decision"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/success-plans(?:/[0-9a-fA-F-]{36}/(?:periods|impact))?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/success-plans(?:/[0-9a-fA-F-]{36}(?:/(?:periods|impact))?)?"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/coverage/tracks(?:/[0-9a-fA-F-]{36}/report)?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/coverage/tracks/[0-9a-fA-F-]{36}/(?:preview|adopt|trials)"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/coverage/tracks/[0-9a-fA-F-]{36}/trials"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:pursuit|acceptance-ledger(?:/[0-9a-fA-F-]{36})?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:pursuit|acceptance-ledger(?:/[0-9a-fA-F-]{36})?)"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks(?:/[0-9a-fA-F-]{36}/(?:runs|health))?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks(?:/[0-9a-fA-F-]{36}/runs)?"),
    ("PUT", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/tracks/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/source-catalog"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/source-catalog/[a-z-]+/register"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-work/(?:board|signals/[0-9a-fA-F-]{36}|opportunities/[0-9a-fA-F-]{36}/sources)"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-work/(?:views|signals/[0-9a-fA-F-]{36}/(?:actions|match|assignments))"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/portfolio/weekly"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/portfolio/weekly/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/signal-search-views/[0-9a-fA-F-]{36}/changes"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/signal-search-views/[0-9a-fA-F-]{36}/changes"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:change-impacts/packages|research-brief/compare)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:change-impacts/assign|research-brief/supplement)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/deal-review/(?:stakeholders|scoring|readiness)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/deal-review/(?:stakeholders|scoring|readiness)(?:/[0-9a-fA-F-]{36})?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-control/(?:scope-change|risk|recurrence)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-control/(?:scope-change|risk|recurrence)(?:/[0-9a-fA-F-]{36})?"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/(?:signal-search|signal-search-views)"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/signal-search-views"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:change-impacts|research-brief(?:/export)?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:change-impacts|research-brief(?:/review)?)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/team-work/(?:agenda|handoff|renewal)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/team-work/(?:agenda|handoff|renewal)(?:/[0-9a-fA-F-]{36})?"),
    ("POST", r"/api/intelligence/sources/[0-9a-fA-F-]{36}/material-(?:preview|import)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/advice-runs"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/advice-runs(?:/[0-9a-fA-F-]{36}/decision)?"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/portfolio/(?:demands|pipeline|checkpoints/[0-9a-fA-F-]{36})"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/portfolio/(?:demands/[0-9a-f]{64}(?:/draft)?|checkpoints)"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/outcomes(?:/export)?"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/pursuit-requests"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/people"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/people"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:staffing|staffing/matches|promises|channels|practice|bidroom(?:/volumes|/inspection)?|reference-lot|reference-ledger|reference-control|reference-preview|reference-inventory|dealroom|fulfilment(?:/portfolio)?|lessons(?:/methods)?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:staffing|promises|promises/clause-check|channels|practice|bidroom(?:/volumes|/inspection)?|reference-lot|reference-ledger|reference-control|reference-preview|reference-inventory|reference-verify|reference-read|dealroom|fulfilment(?:/portfolio)?|lessons(?:/methods)?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/bidroom/documents/preview"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/channels/uk/ocds-[a-z0-9]{6}-[a-zA-Z0-9-]{1,65}"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/coverage-periods"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/coverage-periods"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:policy-opportunity-actions|bid-qualification-decisions)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:policy-opportunity-actions|bid-qualification-decisions)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/sales-development/(?:pursuit|objections|verifications)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/sales-development/(?:pursuit|verifications|objections(?:/[0-9a-fA-F-]{36})?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/sales-development/coaching/[0-9a-fA-F-]{36}/debrief"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/sales-development/reviews/[0-9a-fA-F-]{36}/acknowledge"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/fulfillment(?:/metrics/[0-9a-fA-F-]{36}/history|/renewals)?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/fulfillment/renewals/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/fulfillment/metrics(?:/[0-9a-fA-F-]{36}/(?:measurements|verification))?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/fulfillment/cases/[0-9a-fA-F-]{36}/(?:followups|replies|outcomes|expansions)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/coaching/first-visits"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/coaching/first-visits"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/quality"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/quality/(?:policy|samples(?:/[0-9a-fA-F-]{36}/(?:observations|reviews|replay))?)"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/pilot(?:/archive|/[0-9a-fA-F-]{36}/(?:costs|paired-tasks|paired-costs|release-review))?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/pilot(?:/(?:exit|erasure-review|[0-9a-fA-F-]{36}/(?:confirm|observation|worklogs|paired-tasks|release-review|decision|option-comparisons|option-votes|option-decisions)))?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/field-checks/(?:summary|policy-source/[0-9a-fA-F-]{36}|(?:bid|policy)/[0-9a-fA-F-]{36}/[^/]+(?:/segments)?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/field-checks/policy-source/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/field-checks/(?:bid|policy)/[0-9a-fA-F-]{36}/[^/]+/(?:subject|action|time|amount|unit)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-contracts"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-contracts"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-operations"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-operations/intent-links"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-operations/intent-links"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-operations/subscriptions(?:/[0-9a-fA-F-]{36}/refresh)?"),
    ("PATCH", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/radar-operations/subscriptions/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/service-cases"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-cases(?:/[0-9a-fA-F-]{36})?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-cases/[0-9a-fA-F-]{36}/event-result/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-cases(?:/[0-9a-fA-F-]{36}/(?:events|reviews|expansions|crm|coordination))?"),
    ("GET", r"/api/organization/profile(?:/revisions)?"),
    ("PUT", r"/api/organization/profile"),
    ("GET", r"/api/commercial/drafts(?:/[0-9a-fA-F-]{36})?"),
    ("POST", r"/api/commercial/drafts"),
    ("PUT", r"/api/commercial/drafts/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/reviews(?:/[0-9a-fA-F-]{36}/experience)?"),
    ("POST", r"/api/reviews(?:/[0-9a-fA-F-]{36}/decision)?"),
    ("GET", r"/api/commercial/runs(?:/[0-9a-fA-F-]{36})?"),
    ("POST", r"/api/commercial/runs(?:/[0-9a-fA-F-]{36}/(?:cancel|reconcile))?"),
    ("GET", r"/api/intelligence/(?:sources|signals|watchlists)"),
    ("POST", r"/api/intelligence/(?:sources|watchlists)"),
    ("PATCH", r"/api/intelligence/(?:sources|watchlists)/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/intelligence/sources/[0-9a-fA-F-]{36}/health"),
    ("POST", r"/api/intelligence/sources/[0-9a-fA-F-]{36}/(?:fetch|imports)"),
    ("GET", r"/api/intelligence/signals/[0-9a-fA-F-]{36}(?:/revisions)?"),
    ("POST", r"/api/intelligence/signals/[0-9a-fA-F-]{36}/feedback"),
    ("GET", r"/api/intelligence/evidence/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/(?:policies|procurement/cases)"),
    ("GET", r"/api/commercial/(?:accounts|opportunities)(?:/[0-9a-fA-F-]{36})?"),
    ("POST", r"/api/commercial/(?:accounts|opportunities)"),
    ("POST", r"/api/commercial/accounts/[0-9a-fA-F-]{36}/merge"),
    ("POST", r"/api/commercial/account-merges/[0-9a-fA-F-]{36}/undo"),
    ("PATCH", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:stage|assessments|procurement/deadlines)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/assessments/[0-9a-fA-F-]{36}/replay"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:assessments|procurement)"),
    ("GET", r"/api/commercial/migrations/(?:candidates|batches(?:/[0-9a-fA-F-]{36})?|items/[0-9a-fA-F-]{36}|originals/(?:report|action_card|focus_reference)/[0-9a-fA-F-]{36})"),
    ("POST", r"/api/commercial/migrations/(?:grants|preview|apply|batches/[0-9a-fA-F-]{36}/withdraw)"),
    ("DELETE", r"/api/commercial/migrations/grants/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/intelligence/(?:signals/[0-9a-fA-F-]{36}/(?:duplicates|attachments)|attachments/[0-9a-fA-F-]{36})"),
    ("POST", r"/api/intelligence/signals/[0-9a-fA-F-]{36}/(?:duplicates|attachments(?:/capture)?)"),
    ("GET", r"/api/commercial/(?:focus|opportunities/[0-9a-fA-F-]{36}/(?:assignments|playbooks(?:/[1-9][0-9]*/compare)?))"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:assignments|playbooks(?:/preview)?)"),
    ("PATCH", r"/api/commercial/assignments/[0-9a-fA-F-]{36}"),
    ("GET", r"/api/commercial/(?:capability-claims|knowledge-review-queue|knowledge-entries(?:/[0-9a-fA-F-]{36}/revisions(?:/[1-9][0-9]*)?)?)"),
    ("POST", r"/api/commercial/(?:capability-claims|knowledge-entries(?:/[0-9a-fA-F-]{36}/(?:revisions|review))?)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:decision-reviews|decision-drafts|coaching(?:/sessions)?)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:decision-reviews(?:/[0-9a-fA-F-]{36}/(?:opinions|decision))?|coaching(?:/[0-9a-fA-F-]{36}/comments)?)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/bids(?:/calendar|/[0-9a-fA-F-]{36}/(?:export|revisions|requirements))?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/bids(?:/[0-9a-fA-F-]{36}/(?:decision|corrections|requirements(?:/[0-9a-fA-F-]{36})?))?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-projects/[0-9a-fA-F-]{36}/signed-commitments"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-projects/[0-9a-fA-F-]{36}/signed-commitments(?:/[0-9a-fA-F-]{36}/exclude)?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-projects(?:/[0-9a-fA-F-]{36}/(?:review-delta|revisions|signers|snapshots/[1-9][0-9]*|acceptance/[0-9a-fA-F-]{36}/challenge))?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/delivery-projects(?:/[0-9a-fA-F-]{36}/(?:freeze|changes(?:/[0-9a-fA-F-]{36}/(?:review|confirm))?|handoffs(?:/[0-9a-fA-F-]{36}/(?:resubmit|review))?|acceptance/[0-9a-fA-F-]{36}/(?:tests|measurements|confirm|receipts(?:/[0-9a-fA-F-]{36}/review)?)))?"),
    ("GET", r"/api/commercial/today"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/crm-match/(?:query|decision)"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:skill-uses|meeting-guide|meetings|bid-decision)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/(?:skill-uses|meetings|bid-decision|followup-priority|meetings/[0-9a-fA-F-]{36}/comments)"),
    ("GET", r"/api/commercial/(?:product-gaps|opportunities/[0-9a-fA-F-]{36}/citations)"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/citations(?:/[0-9a-fA-F-]{36}/(?:review|revisions|verification))?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/policy-checks"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/policy-checks"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/pocs(?:/[0-9a-fA-F-]{36}/start)?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/pocs(?:/[0-9a-fA-F-]{36}/(?:review|measurements|start))?"),
    ("GET", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-packs(?:/[0-9a-fA-F-]{36}/(?:export|pdf-jobs/[0-9a-fA-F-]{36}(?:/file)?))?"),
    ("POST", r"/api/commercial/opportunities/[0-9a-fA-F-]{36}/service-packs(?:/[0-9a-fA-F-]{36}/(?:claim|pdf-jobs(?:/[0-9a-fA-F-]{36}/cancel)?))?"),
    ("GET", r"/api/commercial/signal-inbox"),
    ("POST", r"/api/commercial/signal-inbox/[0-9a-fA-F-]{36}/triage"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/assignees"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/connectors(?:/diagnostics|/[0-9a-fA-F-]{36}/revisions/[1-9][0-9]*)?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/connectors/(?:memmy|memos)/project-control"),
    ("PUT", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/connectors/(?:memmy|memos)"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/memories(?:/methods|/configuration|/revoked-projections|/[0-9a-fA-F-]{36}(?:/receipt)?)?"),
    ("POST", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/memories/(?:methods(?:/use|/[0-9a-fA-F-]{36}/audit)?|candidates|recall|[0-9a-fA-F-]{36}/(?:review|approve|publish|revoke|feedback|delete-projection|reconcile))"),
])


@app.middleware("http")
async def private_workspace_cache_policy(request, call_next):
    response = await call_next(request)
    if (settings.commercial_team_mode and request.url.path.startswith("/api/")) or request.url.path.startswith(("/api/commercial", "/api/organization", "/api/reviews", "/api/intelligence", "/api/policies", "/api/procurement")) or request.url.path == "/api/me":
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response


@app.get("/healthz", tags=["system"])
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def startup_init_db() -> None:
    # Zero-dependency local demo mode: auto create schema on SQLite.
    if settings.database_url.startswith("sqlite") and not settings.commercial_team_mode:
        Base.metadata.create_all(bind=engine)
        ensure_sqlite_compat_columns(engine)

    if settings.wechat_agent_auto_start and not settings.commercial_team_mode:
        status = read_wechat_agent_status()
        if not status.running:
            try:
                start_wechat_agent()
            except Exception:
                # Best-effort startup; keep API available even if desktop automation fails.
                pass

    if not settings.commercial_team_mode:
        start_item_recovery_worker()
        start_research_job_worker()


def shutdown_background_workers() -> None:
    if not settings.commercial_team_mode:
        stop_item_recovery_worker()
        stop_research_job_worker()


app.include_router(items_router)
app.include_router(knowledge_router)
app.include_router(preferences_router)
app.include_router(research_router)
app.include_router(collector_ingest_router)
app.include_router(collector_ocr_router)
app.include_router(collector_operations_router)
app.include_router(collector_wechat_agent_router)
app.include_router(collector_wechat_favorites_router)
app.include_router(collector_url_resolve_router)
app.include_router(collector_external_ingest_router)
app.include_router(collector_sources_router)
app.include_router(feedback_router)
app.include_router(sessions_router)
app.include_router(focus_assistant_router)
app.include_router(tasks_router)
app.include_router(task_envelopes_router)
app.include_router(workbuddy_router)
app.include_router(mobile_router)
app.include_router(system_router)
app.include_router(decision_studio_router)
app.include_router(decision_program_router)
app.include_router(product_strategy_router)
app.include_router(product_strategy_operations_router)
app.include_router(product_strategy_human_acceptance_router)
app.include_router(commercial_auth_router)
app.include_router(commercial_workspace_router)
app.include_router(commercial_migration_router)
app.include_router(commercial_playbook_router)
app.include_router(commercial_knowledge_router)
app.include_router(commercial_advisory_router)
app.include_router(commercial_bid_router)
app.include_router(commercial_delivery_router)
app.include_router(commercial_runs_router)
app.include_router(commercial_intelligence_router)
app.include_router(commercial_business_router)
app.include_router(commercial_memory_router)
app.include_router(commercial_connector_router)

app.include_router(commercial_triage_router)

app.include_router(commercial_radar_operations_router)
app.include_router(commercial_field_checks_router)
app.include_router(commercial_meetings_router)

app.include_router(commercial_citations_router)

app.include_router(commercial_policy_router)

app.include_router(commercial_poc_router)

app.include_router(commercial_service_pack_router)
app.include_router(commercial_service_cases_router)
app.include_router(commercial_quality_router)

app.include_router(commercial_pilot_router)
app.include_router(commercial_r7_radar_router)
app.include_router(commercial_r7_sales_router)
app.include_router(commercial_duty_router)
app.include_router(commercial_people_router)
app.include_router(commercial_practice_router)
app.include_router(commercial_bidroom_router)
app.include_router(commercial_org_router)
app.include_router(commercial_reference_router)
app.include_router(history_router)
app.include_router(commercial_dealroom_router)
app.include_router(commercial_fulfilment_router)
app.include_router(commercial_lessons_router)
app.include_router(commercial_promises_router)
app.include_router(commercial_channels_router)
app.include_router(commercial_r7_service_router)
app.include_router(commercial_r8_revenue_router)
app.include_router(commercial_r8_materials_router)
app.include_router(commercial_r8_radar_router)
app.include_router(commercial_r8_portfolio_router)
app.include_router(track_subscriptions_router)
app.include_router(commercial_r9_intake_router)
app.include_router(commercial_r9_deal_router)
app.include_router(commercial_r9_delivery_router)
app.include_router(commercial_r9_weekly_router)
app.include_router(commercial_r11_coverage_router)
app.include_router(commercial_r11_pursuit_router)
app.include_router(commercial_r11_delivery_router)
app.include_router(commercial_r12_success_router)
app.include_router(commercial_r12_bid_router)
app.include_router(commercial_r12_radar_router)
app.include_router(commercial_r10_work_router)
app.include_router(commercial_source_catalog_router)
app.include_router(commercial_outcomes_router)
app.include_router(commercial_slides_router)
app.include_router(commercial_wave_router)
app.include_router(commercial_wave_bid_router)
app.include_router(commercial_wave_delivery_router)
app.include_router(commercial_wave_coach_router)
app.include_router(commercial_wave_partner_router)
app.include_router(commercial_wave_scan_router)
app.include_router(commercial_wave_runtime_router)
app.include_router(commercial_wave_radar_router)
