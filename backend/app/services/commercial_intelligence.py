"""Deterministic, scoped intelligence ingestion. No model calls or external writes."""
from __future__ import annotations
import argparse
from datetime import UTC, datetime, timedelta
import hashlib
import ipaddress
import json
import re
from urllib import parse, request, error
from uuid import UUID, uuid4
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from fastapi import HTTPException
from sqlalchemy import select, update, and_, or_, tuple_
from app.models.commercial_intelligence import (SourceRegistration, SourceConfigRevision, CommercialEvidenceScope, IntelligenceEntity, IntelligenceSignal, IntelligenceSignalRevision, IntelligenceWatchlist, SourceFetchAttempt)
from app.models.collector_evidence_entities import CollectorSourceItem, CollectorRawAsset, CollectorDocumentRevision, CollectorSourceSpan
from app.models.commercial_identity import CommercialCredential
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.schemas.commercial_intelligence import SourceConfig, SourceCreate, SourceUpdate, FetchRequest, ManualImport, WatchlistCreate, WatchlistUpdate
from app.schemas.commercial_runtime import CommercialRunCreate
from app.services.commercial_identity import Principal, require_role
from app.services import commercial_runtime as runtime
from app.services.public_url_guard import validate_public_http_url, PublicOnlyHTTPHandler, PublicOnlyHTTPSHandler, UnsafePublicUrlError

PARSER_VERSION = 'commercial-labelled-evidence-v1'
FIELDS = {'agency': ['采购代理机构','采购代理机构名称','招标代理机构'], 'buyer': ['采购人','采购单位','招标人','主体名称'], 'buyer_identifier':['统一社会信用代码'], 'project_number':['项目编号','采购编号','原公告的采购项目编号'], 'package_number':['包号','标段编号'], 'notice_number':['公告编号','文号'], 'budget':['预算金额','采购预算'], 'ceiling':['最高限价','最高限价（如有）'], 'award_amount':['中标金额','成交金额'], 'contract_amount':['合同金额'], 'deadline':['投标截止时间','响应截止时间'], 'registration_deadline':['报名截止时间'], 'clarification_deadline':['答疑截止时间'], 'opening_time':['开标时间'], 'issued_date':['成文日期'],'first_notice_date':['首次公告日期'],'correction_date':['更正日期'],'deposit_deadline':['保证金缴纳截止时间'],'published_date':['发布日期','发布时间'], 'effective_date':['施行日期','生效日期'], 'eligibility':['资格要求','申请条件']}

def now(): return datetime.now(UTC)
def sha(text): return hashlib.sha256(text.encode('utf-8')).hexdigest()
def fail(code, status=409): raise HTTPException(status, detail={'code':code})
def _utc(value): return value.replace(tzinfo=UTC) if value.tzinfo is None else value

def checked_url(url, domains, *, dns=False):
    try:
        p = parse.urlsplit(url)
        host = (p.hostname or '').rstrip('.').encode('idna').decode('ascii').lower()
        port = p.port
    except (ValueError, UnicodeError): fail('unsafe_source_url',422)
    try:
        address=ipaddress.ip_address(host)
    except ValueError: address=None
    if address is not None or host=='localhost' or host.endswith(('.local','.internal','.localhost')): fail('non_public_source_host',422)
    if p.scheme not in {'http','https'} or not host or p.username or p.password or port not in {None,80,443} or host not in domains:
        fail('source_domain_not_approved',422)
    if any(re.search(r'(token|secret|password|api.?key|signature|credential)', key, re.I) for key,_ in parse.parse_qsl(p.query)):
        fail('credential_bearing_url_forbidden',422)
    if dns: validate_public_http_url(url)
    return parse.urlunsplit((p.scheme,p.netloc,p.path or '/',p.query,''))

def column_url(url, config, *, dns=False):
    result = checked_url(url, config["approved_domains"], dns=dns)
    prefixes = config.get("path_prefixes") or []
    if prefixes:
        path = parse.unquote(parse.urlsplit(result).path)
        if ("%" in path or "\\" in path or "//" in path or any(part in (".", "..") for part in path.split("/"))
            or not any(prefix == "/" or path == prefix or path.startswith(prefix + "/") for prefix in prefixes)):
            fail("source_column_outside_grant", 422)
    return result


def validate_operator(db, principal, space_id, config, source_owner):
    if not config.get("operator_id"):
        return
    from app.services.commercial_business import _owner
    operator = UUID(config["operator_id"])
    _owner(db, principal, space_id, operator)
    if config["audience"] == "owner" and operator != source_owner:
        fail("source_operator_cannot_read_private_column", 422)
    if operator != db.get(KnowledgeSpace, space_id).owner_user_id:
        role = db.scalar(select(KnowledgeSpaceMembership.role).where(KnowledgeSpaceMembership.space_id == space_id,
                         KnowledgeSpaceMembership.member_id == str(operator)))
        if role not in {"owner", "editor"}:
            fail("source_operator_needs_editor_role", 422)


def source_for(db, principal, source_id, role='viewer'):
    row=db.get(SourceRegistration, source_id, populate_existing=True)
    if row is None: fail('source_not_found',404)
    require_role(db,row.space_id,principal,minimum_role=role)
    if row.access_revoked or (row.config['audience']=='owner' and row.owner_id!=principal.user_id): fail('source_access_denied',403)
    return row

def source_out(row):
    return {'id':str(row.id),'space_id':str(row.space_id),'owner_id':str(row.owner_id),'name':row.name,'revision':row.revision,'config':row.config,'status':row.status,'access_revoked':row.access_revoked,'health':{'last_status':row.last_status,'error_code':row.error_code,'last_success_at':row.last_success_at,'next_due_at':row.next_due_at}}

def _validate_site_profile(config):
    from app.services.commercial_source_parsers import SITE_PROFILES
    if config.get("origin_mode", "registered_column") != "registered_column" and config["collection_method"] != "authorized_import":
        fail("submitted_channel_requires_import", 422)
    profile = SITE_PROFILES.get(config['parser_key'])
    if profile and (parse.urlsplit(config['entry_url']).hostname not in profile['hosts'] or config['kind'] != profile['kind']):
        fail('site_profile_scope_mismatch', 422)

def create_source(db, principal, payload:SourceCreate):
    require_role(db,payload.space_id,principal,'owner')
    config=SourceConfig.model_validate(payload.model_dump(exclude={'space_id','idempotency_key'})).model_dump(mode='json')
    column_url(config['entry_url'], config)
    validate_operator(db, principal, payload.space_id, config, principal.user_id)
    _validate_site_profile(config)
    request_hash=runtime.digest(config)
    # Lock shared space to serialize concurrent same-key creation on SQLite/PG.
    db.execute(update(KnowledgeSpace).where(KnowledgeSpace.id==payload.space_id).values(status=KnowledgeSpace.status))
    old=db.scalar(select(SourceRegistration).where(SourceRegistration.space_id==payload.space_id,SourceRegistration.idempotency_key==payload.idempotency_key))
    if old:
        if old.request_digest != request_hash:
            original = db.scalar(select(SourceConfigRevision.config).where(SourceConfigRevision.source_id == old.id,
                                                                           SourceConfigRevision.revision == 1))
            if not original or runtime.digest(SourceConfig.model_validate(original).model_dump(mode="json")) != request_hash:
                fail("idempotency_conflict")
        return source_out(old)
    row=SourceRegistration(id=uuid4(),space_id=payload.space_id,owner_id=principal.user_id,idempotency_key=payload.idempotency_key,request_digest=request_hash,name=config['name'],config=config,status=config['status'],revision=1,next_due_at=now())
    db.add(row); db.flush()
    db.add(SourceConfigRevision(source_id=row.id,revision=1,actor_id=principal.user_id,config=config))
    db.commit(); return source_out(row)

def update_source(db,principal,source_id,payload:SourceUpdate):
    row=source_for(db,principal,source_id,'owner')
    config=SourceConfig.model_validate(payload.model_dump(exclude={'expected_revision','access_revoked'})).model_dump(mode='json')
    for field in ("column_name", "path_prefixes", "operator_id", "origin_mode"):
        if field not in payload.model_fields_set and field in row.config:
            config[field] = row.config[field]
    column_url(config["entry_url"], config)
    if not ((payload.access_revoked or config["status"] == "paused") and config.get("operator_id") == row.config.get("operator_id")):
        validate_operator(db, principal, row.space_id, config, row.owner_id)
    _validate_site_profile(config)
    if config['kind']!=row.config['kind'] and db.scalar(select(IntelligenceSignal.id).where(IntelligenceSignal.source_id==source_id).limit(1)):
        fail('source_kind_change_requires_new_registration')
    changed=db.execute(update(SourceRegistration).where(SourceRegistration.id==source_id,SourceRegistration.revision==payload.expected_revision).values(config=config,name=config['name'],status=config['status'],access_revoked=payload.access_revoked,revision=SourceRegistration.revision+1).execution_options(synchronize_session=False))
    if changed.rowcount!=1: fail('source_revision_conflict')
    db.refresh(row)
    if access_blocked(row) and row.status == "active":
        # An explicit, versioned owner reauthorization is required to unfreeze.
        row.error_code = None
        row.last_status = "pending"
    db.add(SourceConfigRevision(source_id=row.id,revision=row.revision,actor_id=principal.user_id,config={**config,'access_revoked':payload.access_revoked}))
    db.commit(); return source_out(row)

def list_sources(db, principal, space_id, *, limit=100, after=None):
    require_role(db, space_id, principal)
    source = SourceRegistration
    visible = (
        source.space_id == space_id,
        source.access_revoked.is_(False),
        or_(source.config['audience'].as_string() == 'space', source.owner_id == principal.user_id),
    )
    query = select(source).where(*visible)
    if after:
        cursor = (*visible, source.id == after)
        if db.scalar(select(source.id).where(*cursor)) is None:
            fail('source_page_cursor_unavailable', 404)
        boundary = select(source.created_at, source.id).where(*cursor).correlate(None)
        query = query.where(tuple_(source.created_at, source.id) < boundary.scalar_subquery())
    rows = db.scalars(query.order_by(source.created_at.desc(), source.id.desc()).limit(limit))
    return [source_out(row) for row in rows]


def source_health(db,principal,source_id):
    row=source_for(db,principal,source_id)
    attempts=db.scalars(select(SourceFetchAttempt).where(SourceFetchAttempt.source_id==row.id).order_by(SourceFetchAttempt.created_at.desc()).limit(50)).all()
    return {'source_id':str(row.id),'permission_scope':row.config.get('readable_scope','body_only'),'collection_method':row.config.get('collection_method','both'),'authorization_ref':row.config.get('authorization_ref'),'owner_id':str(row.owner_id),**source_out(row)['health'],'attempts':[{'run_id':str(a.run_id),'status':a.status,'error_code':a.error_code,'captured':a.captured,'created_at':a.created_at} for a in attempts]}

def watch_out(row): return {'id':str(row.id),'space_id':str(row.space_id),'name':row.name,'source_ids':row.source_ids,'keywords':row.keywords,'enabled':row.enabled,'revision':row.revision}
def _check_sources(db,principal,space_id,ids):
    for source_id in ids:
        if source_for(db,principal,source_id).space_id!=space_id: fail('cross_space_source',403)

def create_watchlist(db,principal,payload:WatchlistCreate):
    require_role(db,payload.space_id,principal,'editor'); _check_sources(db,principal,payload.space_id,payload.source_ids)
    digest=runtime.digest(payload.model_dump(mode='json'))
    db.execute(update(KnowledgeSpace).where(KnowledgeSpace.id==payload.space_id).values(status=KnowledgeSpace.status))
    row=db.scalar(select(IntelligenceWatchlist).where(IntelligenceWatchlist.space_id==payload.space_id,IntelligenceWatchlist.idempotency_key==payload.idempotency_key))
    if row:
        if row.request_digest!=digest: fail('idempotency_conflict')
    else:
        row=IntelligenceWatchlist(space_id=payload.space_id,owner_id=principal.user_id,idempotency_key=payload.idempotency_key,request_digest=digest,name=payload.name,source_ids=[str(i) for i in payload.source_ids],keywords=payload.keywords,enabled=payload.enabled,revision=1); db.add(row)
    db.commit(); return watch_out(row)

def update_watchlist(db,principal,watch_id,payload:WatchlistUpdate):
    row=db.get(IntelligenceWatchlist,watch_id)
    if not row: fail('watchlist_not_found',404)
    require_role(db,row.space_id,principal,'editor'); _check_sources(db,principal,row.space_id,payload.source_ids)
    result=db.execute(update(IntelligenceWatchlist).where(IntelligenceWatchlist.id==watch_id,IntelligenceWatchlist.revision==payload.expected_revision).values(name=payload.name,source_ids=[str(i) for i in payload.source_ids],keywords=payload.keywords,enabled=payload.enabled,revision=IntelligenceWatchlist.revision+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: fail('watchlist_revision_conflict')
    db.commit(); db.refresh(row); return watch_out(row)

def _live_watch(db,watch_id,source,revision=None):
    row=db.get(IntelligenceWatchlist,UUID(str(watch_id)),populate_existing=True) if watch_id else None
    if watch_id and (not row or not row.enabled or row.space_id!=source.space_id or str(source.id) not in row.source_ids or (revision is not None and row.revision!=revision)):
        fail('watchlist_disabled_or_changed')
    return row

def queue_fetch(db,principal,source_id,payload:FetchRequest,*,track_id=None,expected_cursor=None):
    source=source_for(db,principal,source_id,'editor')
    if source.config.get('collection_method')=='authorized_import': fail('source_http_not_authorized',403)
    if source.status!='active': fail('source_not_active')
    if access_blocked(source): fail('source_access_blocked')
    watch=_live_watch(db,payload.watchlist_id,source)
    req=CommercialRunCreate(space_id=source.space_id,workflow_key='intelligence.source',stages=[{'key':'intelligence_fetch','version':'1'},{'key':'intelligence_record','version':'1'}],input_payload={'source_id':str(source.id),'source_revision':source.revision,'config':source.config,'watchlist_id':str(watch.id) if watch else None,'watchlist_revision':watch.revision if watch else None},idempotency_key='intel:'+sha(str(source.id)+':'+payload.idempotency_key),max_tool_calls=source.config['max_pages']+source.config['max_items'],max_runtime_seconds=600)
    if track_id is not None:
        from app.services.commercial_track_scan import previous_cursor
        previous = db.scalar(select(runtime.CommercialRun).where(runtime.CommercialRun.space_id == source.space_id,
                             runtime.CommercialRun.idempotency_key == req.idempotency_key))
        cursor = (previous.input_payload.get('track_cursor') if previous else previous_cursor(db, source, track_id))
        if expected_cursor and (not cursor or runtime.digest(cursor) != expected_cursor):
            fail("source_cursor_changed")
        req.input_payload.update(track_id=track_id, track_cursor=cursor)
    run=runtime.create_run(db,principal=principal,request=req)
    # Creation commits its own envelope; acquire source lock afterwards. Only a
    # queue reservation can authorize network work, so losing creators cannot fetch.
    db.execute(update(SourceRegistration).where(SourceRegistration.id==source.id).values(last_status=SourceRegistration.last_status))
    source=source_for(db,principal,source_id,'editor')
    attempt=db.scalar(select(SourceFetchAttempt).where(SourceFetchAttempt.run_id==run.id))
    if attempt is not None:
        db.commit(); return runtime.serialize_run(db,run)
    busy=db.scalar(select(SourceFetchAttempt.id).join(runtime.CommercialRun,runtime.CommercialRun.id==SourceFetchAttempt.run_id).where(SourceFetchAttempt.source_id==source.id,runtime.CommercialRun.status.in_(['queued','running','reconcile_required'])))
    blocked='source_busy' if busy else 'source_rate_limited' if source.next_due_at and _utc(source.next_due_at)>now() else None
    if access_blocked(source): blocked='source_access_blocked'
    elif source.status!='active' or source.revision!=req.input_payload['source_revision']: blocked='source_paused_or_changed'
    if blocked:
        db.rollback()
        runtime.cancel_run(db,principal=principal,run_id=run.id,reason=blocked)
        fail(blocked,429 if blocked=='source_rate_limited' else 409)
    db.add(SourceFetchAttempt(source_id=source.id,run_id=run.id,status='queued',captured=0))
    source.last_status='queued';source.next_due_at=now()+timedelta(minutes=source.config['interval_minutes'])
    db.commit();return runtime.serialize_run(db,run)

class _AllowedRedirect(request.HTTPRedirectHandler):
    def __init__(self,domains, config=None): self.config=config or {"approved_domains": domains}
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        column_url(newurl, self.config, dns=True)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class _NoPortalRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _portal_robots(opener, url, config, cache):
    from app.services.commercial_source_parsers import (
        PORTAL_USER_AGENT,
        ROBOTS_MAX_BYTES,
        portal_robots_policy,
    )

    parsed = parse.urlsplit(url)
    origin = parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    if origin not in cache:
        robots_url = origin + "/robots.txt"
        checked_url(robots_url, config["approved_domains"], dns=True)
        req = request.Request(
            robots_url,
            headers={"User-Agent": PORTAL_USER_AGENT, "Accept-Encoding": "identity"},
        )
        try:
            with opener.open(req, timeout=12) as response:
                if response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError("robots_unavailable")
                cache[origin] = portal_robots_policy(
                    response.status, response.read(ROBOTS_MAX_BYTES + 1)
                )
        except error.HTTPError as exc:
            cache[origin] = portal_robots_policy(exc.code, b"")
    policy = cache[origin]
    if policy is not None and not policy.can_fetch(PORTAL_USER_AGENT, url):
        raise ValueError("robots_disallow")


class _TrackRedirect(_AllowedRedirect):
    """A validated redirect does not require downloading the discarded response body."""

    def http_error_302(self, req, fp, code, msg, headers):
        from io import BytesIO

        fp.close()
        return super().http_error_302(req, BytesIO(), code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def http_read(url, config, remaining, *, robots_cache=None):
    if not config.get("_track_body_budget"):
        return _http_read(url, config, remaining, robots_cache=robots_cache)
    from app.services.commercial_track_attachment_io import MeteredOpener, ReadLimit

    meter = None

    def wrap(opener):
        nonlocal meter
        meter = MeteredOpener(opener, remaining)
        return meter

    try:
        result = _http_read(url, config, remaining, robots_cache=robots_cache, wrap_opener=wrap)
    except ReadLimit:
        result = {"error": "source_byte_budget_exceeded", "status": None}
    # A socket can be interrupted before read() hands its partial buffer to the caller.
    result["bytes"] = (remaining if result.get("error") == "source_transport_unavailable"
                       else remaining - meter.remaining if meter else 0)
    return result


def _http_read(url, config, remaining, *, robots_cache=None, wrap_opener=None):
    """Real bounded HTTP transport, proxy-free and connected-peer validated."""
    from app.services.commercial_source_parsers import (
        PORTAL_USER_AGENT,
        SITE_PROFILES,
        decode_portal_html,
        portal_tls_context,
    )

    official = config.get("parser_key") in SITE_PROFILES
    redirects = (
        _NoPortalRedirect()
        if official
        else (_TrackRedirect if wrap_opener else _AllowedRedirect)(config["approved_domains"], config)
    )
    opener = request.build_opener(
        request.ProxyHandler({}),
        redirects,
        PublicOnlyHTTPHandler(),
        PublicOnlyHTTPSHandler(context=portal_tls_context()) if official else PublicOnlyHTTPSHandler(),
    )
    if wrap_opener:
        opener = wrap_opener(opener)
    try:
        column_url(url, config, dns=True)
        if official:
            _portal_robots(
                opener, url, config, robots_cache if robots_cache is not None else {}
            )
        with opener.open(
            request.Request(
                url,
                headers={
                    "User-Agent": PORTAL_USER_AGENT,
                    "Accept-Encoding": "identity",
                },
            ),
            timeout=12,
        ) as response:
            column_url(response.geturl(), config, dns=True)
            raw = response.read(remaining + 1)
            if len(raw) > remaining:
                return {
                    "error": "source_byte_budget_exceeded",
                    "status": response.status,
                }
            if response.headers.get("Content-Encoding", "identity") != "identity":
                return {
                    "error": "unsupported_content_encoding",
                    "status": response.status,
                }
            mime = response.headers.get_content_type()
            if official:
                body = decode_portal_html(
                    raw, mime, response.headers.get_content_charset()
                )
                return {
                    "url": response.geturl(),
                    "status": response.status,
                    "body": body,
                    "bytes": len(raw),
                    "mime": mime,
                }
            if mime not in {
                "text/html",
                "text/plain",
                "application/rss+xml",
                "application/atom+xml",
                "application/xml",
                "text/xml",
            }:
                return {"error": "unsupported_content_type", "status": response.status}
            return {
                "url": response.geturl(),
                "status": response.status,
                "body": raw.decode(
                    response.headers.get_content_charset() or "utf-8", errors="replace"
                ),
                "bytes": len(raw),
                "mime": mime,
            }
    except error.HTTPError as exc:
        return {"error": f"http_{exc.code}", "status": exc.code}
    except ValueError as exc:
        if str(exc) in {
            "robots_unavailable",
            "robots_disallow",
            "not_html",
            "unsupported_charset",
        }:
            return {"error": str(exc), "status": None}
        return {"error": "source_transport_unavailable", "status": None}
    except (error.URLError, TimeoutError, OSError, UnsafePublicUrlError, HTTPException):
        return {"error": "source_transport_unavailable", "status": None}


class _BodyParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.text=[];self.substantive=[];self.title=[];self.next=None;self.attachments=[];self.has_body=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='a' and 'next' in attrs.get('rel','').split(): self.next=attrs.get('href')
        if tag in {'article','main'}: self.has_body=True
        active=any(t in {'article','main'} for t in self.stack) or tag in {'article','main'}
        if active and tag in {'p','div','li','br','h1','h2','h3','tr'}: self.text.append('\n')
        if active and tag=='a' and re.search(r'\.(pdf|docx?|xlsx?|csv|txt|zip)(?:\?|$)',attrs.get('href',''),re.I): self.attachments.append(attrs['href'])
        if tag not in {'br','hr','img','meta','link','input','source','wbr','area','base','embed','param','track','col'}: self.stack.append(tag)
    def handle_endtag(self,tag):
        if tag in self.stack:
            idx=len(self.stack)-1-self.stack[::-1].index(tag)
            self.stack=self.stack[:idx]
        if tag in {'p','div','li','h1','h2','h3','tr'}: self.text.append('\n')
    def handle_data(self,data):
        if 'title' in self.stack: self.title.append(data)
        if any(t in {'article','main'} for t in self.stack) and not any(t in {'script','style','nav','header','footer'} for t in self.stack):
            self.text.append(data)
            if 'a' not in self.stack: self.substantive.append(data)

def _html(body,url):
    parser=_BodyParser();parser.feed(body)
    if not parser.has_body: raise ValueError('body_selector_missing')
    text='\n'.join(line.strip() for line in ''.join(parser.text).splitlines() if line.strip())
    if len(re.sub(r'\s','',''.join(parser.substantive)))<20: raise ValueError('body_missing_or_navigation')
    attachments=[{'url':parse.urljoin(url,a),'state':'not_fetched','sha256':None,'revision_id':None} for a in parser.attachments]
    return {'title':''.join(parser.title).strip() or text[:80],'body':text,'url':url,'raw':body,'attachments':attachments},parse.urljoin(url,parser.next) if parser.next else None

def _rss(body,url):
    if '<!DOCTYPE' in body.upper() or '<!ENTITY' in body.upper(): raise ValueError('unsafe_xml')
    root=ET.fromstring(body)
    if root.tag not in {'rss','{http://www.w3.org/2005/Atom}feed'}: raise ValueError('feed_format_changed')
    if root.tag=='rss' and root.find('channel') is None: raise ValueError('feed_format_changed')
    entries=root.findall('./channel/item') if root.tag=='rss' else root.findall('{http://www.w3.org/2005/Atom}entry')
    urls=[]
    for entry in entries:
        link=entry.findtext('link') if root.tag=='rss' else next((n.get('href') for n in entry.findall('{http://www.w3.org/2005/Atom}link') if n.get('rel','alternate')=='alternate'),None)
        if not link: raise ValueError('feed_entry_link_missing')
        urls.append(parse.urljoin(url,link))
    return list(dict.fromkeys(urls))

def _source_from_ctx(ctx,data):
    with ctx.factory() as db:
        run=runtime._lock_lease(db,ctx.lease)
        source=source_for(db,Principal(run.actor_id),UUID(data['source_id']),'editor')
        if source.status!='active' or source.revision!=data['source_revision']: fail('source_paused_or_changed')
        watch=_live_watch(db,data.get('watchlist_id'),source,data.get('watchlist_revision'))
        attempt=db.scalar(select(SourceFetchAttempt).where(SourceFetchAttempt.run_id==run.id,SourceFetchAttempt.source_id==source.id))
        if attempt is None: fail('source_queue_reservation_missing')
        if attempt.status=='queued': attempt.status='running'
        config=dict(source.config); keywords=list(watch.keywords) if watch else []
        db.commit(); return config,keywords

def fetch_stage(ctx,stage_input,transport=http_read):
    if 'track_cursor' in stage_input['request']:
        from app.services.commercial_track_scan import scan
        return scan(ctx, stage_input, transport)
    data=stage_input['request']; config,keywords=_source_from_ctx(ctx,data)
    pending=[config['entry_url']]; seen=set(); docs=[]; total=0; pages=0
    from app.services.commercial_source_parsers import SITE_PROFILES, parse_site_page
    site_profile = config['parser_key'] in SITE_PROFILES
    if site_profile and transport is http_read:
        from functools import partial
        transport = partial(http_read, robots_cache={})
    listing_pages = 0
    expected_kinds = {config['entry_url']: 'entry'}
    try:
        while pending:
            if total>=config['max_bytes']: raise ValueError('source_byte_budget_exceeded')
            url=pending.pop(0)
            if url in seen: continue
            if pages>=config['max_pages']+config['max_items']: raise ValueError('source_request_budget_exceeded')
            _source_from_ctx(ctx,data); column_url(url,config)
            res=ctx.call_tool('intelligence.http.read',idempotency_key=sha(url),input_payload={'url':url,'remaining':config['max_bytes']-total},call=lambda:transport(url,config,config['max_bytes']-total))
            seen.add(url); pages+=1
            if res.get('error'): raise ValueError(res['error'])
            column_url(res['url'], config)
            total+=res['bytes']
            if total>config['max_bytes']: raise ValueError('source_byte_budget_exceeded')
            if site_profile:
                parsed = parse_site_page(res['body'], res['url'], config['parser_key'], expected=expected_kinds.get(url, 'detail'))
                if parsed['document'] is not None:
                    docs.append(parsed['document'])
                    if len(docs)>config['max_items']: raise ValueError('source_item_budget_exceeded')
                elif parsed.get('detail_target'):
                    listing_pages += 1
                    if listing_pages > config['max_pages']:
                        raise ValueError('source_page_budget_exceeded')
                    target = checked_url(parsed['detail_target'], config['approved_domains'])
                    if target not in seen and target not in pending:
                        pending.insert(0, target)
                        expected_kinds[target] = 'detail'
                else:
                    listing_pages += 1
                    for target in parsed['links']:
                        checked_url(target, config['approved_domains'])
                        if target not in seen and target not in pending:
                            pending.append(target); expected_kinds[target] = 'detail'
                    details_pending = sum(expected_kinds.get(target) == 'detail' for target in pending)
                    if len(docs) + details_pending > config['max_items']: raise ValueError('source_item_budget_exceeded')
                    if parsed['next']:
                        if listing_pages >= config['max_pages']: raise ValueError('source_page_budget_exceeded')
                        checked_url(parsed['next'], config['approved_domains'])
                        if parsed['next'] not in seen:
                            pending.append(parsed['next']); expected_kinds[parsed['next']] = 'listing'
                continue
            if pages==1 and config['parser_key']=='rss':
                urls=_rss(res['body'],res['url'])
                if len(urls)>config['max_items']: raise ValueError('source_item_budget_exceeded')
                pending.extend(urls); continue
            doc,nxt=_html(res['body'],res['url']); docs.append(doc)
            if len(docs)>config['max_items']: raise ValueError('source_item_budget_exceeded')
            if nxt:
                if config['parser_key']=='html' and len(docs)<config['max_pages']: pending.append(nxt)
                else: raise ValueError('source_page_budget_exceeded')
        return {'documents':docs,'status':'success' if docs else 'empty','bytes':total,'keywords':keywords}
    except (ValueError,HTTPException,UnsafePublicUrlError,ET.ParseError) as exc:
        code=exc.detail.get('code') if isinstance(exc,HTTPException) and isinstance(exc.detail,dict) else str(exc)
        allowed=re.fullmatch(r'[a-z][a-z0-9_]{1,99}',code or '')
        return {'documents':[],'status':'failed','error_code':code if allowed else 'source_parse_or_guard_failed','bytes':total}


def valid_uscc(value):
    chars='0123456789ABCDEFGHJKLMNPQRTUWXY'; weights=[1,3,9,27,19,26,16,17,20,29,25,13,8,24,10,30,28]
    return len(value)==18 and all(c in chars for c in value) and chars[(31-sum(chars.index(c)*w for c,w in zip(value[:17],weights))%31)%31]==value[-1]

def _extract(body, *, title=""):
    from app.services.commercial_notice_fields import contextual_matches, qualification_clause, quotation_clocks, notice_instant
    lines=body.splitlines()
    context=contextual_matches(lines)
    result={}
    for field,labels in FIELDS.items():
        matches=list(context.get(field, []))
        for line in lines:
            match=re.match(r'^\s*(?:'+ '|'.join(map(re.escape,labels))+r')\s*[:：]\s*(.+?)\s*$',line)
            if match and not any(raw==line.strip() for _,raw in matches):
                matches.append((match.group(1),line.strip()))
        values=list(dict.fromkeys(v for v,_ in matches))
        result[field]={'value':values[0] if len(values)==1 else None,'status':'supported' if len(values)==1 else 'conflict' if values else 'unknown','raw_text':matches[0][1] if len(values)==1 else None,'span_ids':[]}
    quote_matches, unresolved = quotation_clocks(lines, title)
    if quote_matches or unresolved:
        prior = result["deadline"]
        values = {notice_instant(stamp) for stamp, _, _ in quote_matches}
        if prior["status"] == "supported":
            values.add(notice_instant(prior["value"]))
        if unresolved or prior["status"] == "conflict" or len(values) != 1:
            result["deadline"] = {"value":None, "status":"conflict" if values or prior["status"]=="conflict" else "unknown",
                                  "raw_text":None, "span_ids":[]}
        elif quote_matches:
            stamp, clause, line = quote_matches[0]
            result["deadline"] = {"value":stamp, "status":"supported", "raw_text":clause, "raw_lines":[line], "span_ids":[]}
    clauses=qualification_clause(lines)
    if clauses and result["eligibility"]["status"]=="unknown":
        result["eligibility"]={"value":"\n".join(clauses),"status":"supported","raw_text":"\n".join(clauses),
                               "raw_lines":clauses,"span_ids":[]}
    return result

def access_blocked(source):
    return source.error_code in {
        "robots_disallow", "http_401", "http_403", "source_http_401", "source_http_403",
    }


def event_label(payload):
    if payload.get("notice_kind") == "correction" and any(
        word in payload.get("title", "") for word in ("延期", "推迟开标")
    ):
        return "extension"
    return payload.get("notice_kind", "unknown")


def notice_kind(text):
    for label,words in [('termination',['终止公告','废标公告','撤销公告','撤稿公告','撤回公告']),('correction',['更正公告','变更公告','延期公告','延期开标','推迟开标']),('result',['中标公告','成交公告','结果公告']),('intention',['采购意向']),('invitation',['招标公告','采购公告','竞争性磋商公告','询价公告'])]:
        if any(word in text for word in words): return label
    return 'unknown'

def _record(db,source,doc,authorization_ref,manual=False,*,pin_provenance=False,track=False):
    url=column_url(doc['url'],source.config); body=doc['body']; raw=doc.get('raw',body)
    if len(raw.encode())>source.config['max_bytes']: fail('source_byte_budget_exceeded',422)
    native=doc.get('native_id') or 'url:'+sha(url); canonical='source:'+str(source.id)+':'+sha(native)
    scope=f'space:{source.space_id}:source:{source.id}'
    item=db.scalar(select(CollectorSourceItem).where(CollectorSourceItem.user_id==source.owner_id,CollectorSourceItem.connector=='commercial_intelligence',CollectorSourceItem.account_scope==scope,CollectorSourceItem.native_item_id==native))
    if item is None:
        item=CollectorSourceItem(id=uuid4(),user_id=source.owner_id,connector='commercial_intelligence',account_scope=scope,native_item_id=native,canonical_url=url,state='active',metadata_payload={}); db.add(item); db.flush()
        db.add(CommercialEvidenceScope(space_id=source.space_id,source_id=source.id,source_item_id=item.id))
    asset=db.scalar(select(CollectorRawAsset).where(CollectorRawAsset.user_id==source.owner_id,CollectorRawAsset.sha256==sha(raw)))
    if asset is None:
        asset=CollectorRawAsset(id=uuid4(),user_id=source.owner_id,sha256=sha(raw),mime_type='text/plain' if manual else 'text/html',byte_size=len(raw.encode()),raw_text=raw,metadata_payload={});db.add(asset);db.flush()
    parser_version = (doc['parser_version'] + '+' + PARSER_VERSION) if doc.get('parser_version') else PARSER_VERSION
    from app.services.commercial_notice_fields import QUOTATION_LABEL
    if QUOTATION_LABEL.search(body) or "询价公告" in doc["title"] or "询价公告" in body:
        parser_version += "+quotation-clock-v1"
    identity = {'raw':sha(raw),'normalized':sha(body),'parser':parser_version,'title':doc['title'],'published_at':doc.get('published_at'),'manual':manual}
    if pin_provenance:
        identity.update(url=url, authorization_ref=authorization_ref)
    key = runtime.digest(identity)
    revision=db.scalar(select(CollectorDocumentRevision).where(CollectorDocumentRevision.source_item_id==item.id,CollectorDocumentRevision.revision_key==key))
    signal=db.scalar(select(IntelligenceSignal).where(IntelligenceSignal.source_item_id==item.id))
    if track and signal is not None:
        # A -> B -> A is a change back to A, whereas an adjacent replay is not.
        # Ignore incidental HTML changes when the extracted notice is unchanged.
        current = db.get(CollectorDocumentRevision, signal.current_revision_id)
        prior = db.scalar(select(IntelligenceSignalRevision.payload).where(
            IntelligenceSignalRevision.signal_id == signal.id,
            IntelligenceSignalRevision.revision_id == signal.current_revision_id,
        ))
        if (current and prior and current.normalized_sha256 == sha(body)
            and current.parser_fingerprint == sha(parser_version)
            and (current.diagnostics_payload or {}).get("capture_method") == "http"
            and prior.get("title") == doc["title"] and prior.get("url") == url
            and prior.get("published_at") == doc.get("published_at")
            and prior.get("attachments", []) == doc.get("attachments", [])):
            return signal, current, False
        if revision is not None:
            key = runtime.digest([key, str(signal.current_revision_id)])
            revision = None
    if revision is not None and signal is not None: return signal,revision,False
    revision=CollectorDocumentRevision(id=uuid4(),source_item_id=item.id,raw_asset_id=asset.id,revision_key=key,normalized_sha256=sha(body),parser_fingerprint=sha(parser_version),parse_status='captured',diagnostics_payload={'source_config_revision':source.revision,'authorization_ref':authorization_ref,'capture_method':'authorized_manual' if manual else 'http'});db.add(revision);db.flush()
    spans={}; offset=0
    for line in body.splitlines(keepends=True):
        text=line.strip()
        if text:
            start=offset+len(line)-len(line.lstrip()); span=CollectorSourceSpan(id=uuid4(),revision_id=revision.id,span_key=f'line:{offset}',kind='text',text=text,text_sha256=sha(text),char_start=start,char_end=start+len(text),metadata_payload={});db.add(span);spans.setdefault(text,[]).append(str(span.id))
        offset+=len(line)
    facts=_extract(body, title=doc["title"])
    for fact in facts.values():
        fact['span_ids']=[sid for line in fact.get('raw_lines',[fact['raw_text']]) for sid in spans.get(line,[])]
    buyer=facts['buyer']['value']; code=facts['buyer_identifier']['value']; entity=None
    if buyer:
        strong=code is not None and valid_uscc(code)
        identity='uscc:'+code if strong else 'candidate:'+str(item.id)
        entity=db.scalar(select(IntelligenceEntity).where(IntelligenceEntity.space_id==source.space_id,IntelligenceEntity.identity_key==identity))
        if entity is None:
            # Space lock is already held by record caller to serialize strong identity creation.
            entity=IntelligenceEntity(id=uuid4(),space_id=source.space_id,identity_key=identity,name=buyer,identifier_scheme='cn_uscc' if strong else None,identifier_value=code if strong else None,resolution='strong' if strong else 'candidate');db.add(entity);db.flush()
    project_key=sha(entity.identity_key+':'+facts['project_number']['value']) if entity and entity.resolution=='strong' and facts['project_number']['value'] else None
    if signal is None:
        signal=IntelligenceSignal(id=uuid4(),space_id=source.space_id,source_id=source.id,source_item_id=item.id,canonical_key=canonical,kind=source.config['kind'],version=0,state='needs_verification');db.add(signal);db.flush()
    previous=db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.signal_id==signal.id,IntelligenceSignalRevision.version==signal.version))
    changes=[field for field in FIELDS if not previous or previous.payload['facts'].get(field, {}).get('value')!=facts[field]['value'] or previous.payload['facts'].get(field, {}).get('status', 'unknown')!=facts[field]['status']]
    signal.version+=1;signal.current_revision_id=revision.id;signal.entity_id=entity.id if entity else None;signal.project_key=project_key;item.current_revision_key=key
    payload={'title':doc['title'],'url':url,'publisher':parse.urlsplit(url).hostname,'published_at':doc.get('published_at'),'fetched_at':now().isoformat(),'notice_kind':(notice_kind(doc['title']) if notice_kind(doc['title']) != 'unknown' else notice_kind(body)),'facts':facts,'changed_fields':changes,'unknowns':[f for f,v in facts.items() if v['status']!='supported'],'verification_status':'authorized_manual_source_unverified' if manual else 'captured_source_statement','parser_version':parser_version,'attachments':doc.get('attachments',[]),'entity_snapshot':_entity_out(entity),'project_snapshot':{'number':facts['project_number']['value'],'package_number':facts['package_number']['value'],'project_key':project_key,'package_key':sha(project_key+':'+facts['package_number']['value']) if project_key and facts['package_number']['value'] else None}}
    payload["origin_mode"] = source.config.get("origin_mode", "registered_column")
    if previous:
        for field in ['title','published_at','notice_kind','attachments']:
            if previous.payload.get(field)!=payload.get(field): changes.append(field)
        prior_doc=db.get(CollectorDocumentRevision,previous.revision_id)
        if prior_doc.normalized_sha256!=revision.normalized_sha256: changes.append('content')
        if prior_doc.raw_asset_id!=revision.raw_asset_id: changes.append('raw_content')
    row=IntelligenceSignalRevision(signal_id=signal.id,revision_id=revision.id,version=signal.version,payload=payload);db.add(row);db.flush()
    return signal,revision,True

from app.models.commercial_intelligence import SourceImportReceipt, IntelligenceFeedback

def _entity_out(entity):
    return {'id':str(entity.id),'name':entity.name,'identifier_scheme':entity.identifier_scheme,'identifier_value':entity.identifier_value,'resolution':entity.resolution} if entity else None

def require_revision_url(source, url):
    if not url:
        fail("evidence_not_found", 404)
    try:
        column_url(url, source.config)
    except HTTPException as exc:
        if exc.status_code != 422:
            raise
        fail("source_access_denied", 403)


def _signal_out(db,signal,revision=None):
    row=revision or db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.signal_id==signal.id,IntelligenceSignalRevision.revision_id==signal.current_revision_id))
    doc=db.get(CollectorDocumentRevision,row.revision_id)
    source=db.get(SourceRegistration,signal.source_id,populate_existing=True)
    require_revision_url(source, row.payload["url"])
    spans=db.scalars(select(CollectorSourceSpan).where(CollectorSourceSpan.revision_id==doc.id).order_by(CollectorSourceSpan.char_start)).all()
    return present_signal(signal, row, doc, source, spans)


def present_signal(signal, row, doc, source, spans):
    return {
        "id": str(signal.id),
        "space_id": str(signal.space_id),
        "source_id": str(signal.source_id),
        "canonical_key": signal.canonical_key,
        "kind": signal.kind,
        "state": signal.state,
        "revision_id": str(doc.id),
        "signal_revision_id": str(row.id),
        "version": row.version,
        **row.payload,
        "content_sha256": doc.normalized_sha256,
        "cluster_key": runtime.digest(
            {"content": doc.normalized_sha256, "notice_kind": row.payload["notice_kind"]}
        ),
        "entity": row.payload.get("entity_snapshot"),
        "buyer": row.payload.get("entity_snapshot"),
        "project": row.payload.get("project_snapshot"),
        "source_health": source.last_status,
        "spans": [
            {
                "id": str(s.id),
                "revision_id": str(s.revision_id),
                "text": s.text,
                "char_start": s.char_start,
                "char_end": s.char_end,
                "page_no": s.page_no,
            }
            for s in spans
        ],
    }


def signal_for(db, principal, signal_id, *, check_current_url=True):
    """Project links require the current URL; exact-revision readers check their pinned URL."""
    if check_current_url:
        revision = IntelligenceSignalRevision
        query = select(IntelligenceSignal, revision.payload["url"].as_string()).outerjoin(
            revision, and_(
                revision.signal_id == IntelligenceSignal.id,
                revision.revision_id == IntelligenceSignal.current_revision_id,
            ),
        ).where(IntelligenceSignal.id == signal_id).execution_options(populate_existing=True)
        result = db.execute(query).one_or_none()
        signal, url = result if result else (None, None)
    else:
        signal = db.get(IntelligenceSignal, signal_id, populate_existing=True)
    if not signal:
        fail("signal_not_found", 404)
    source = source_for(db, principal, signal.source_id)
    if source.space_id != signal.space_id:
        fail("signal_scope_mismatch", 403)
    if check_current_url:
        require_revision_url(source, url)
    return signal


def get_signal(db, principal, signal_id):
    from app.services.commercial_list_scope import current
    from copy import deepcopy

    window = current(db, principal)
    if window is not None:
        window.preload([signal_id])
        if signal_id in window.loaded:
            return deepcopy(window.signal(signal_id))
    return _signal_out(db, signal_for(db, principal, signal_id, check_current_url=False))


def list_signals(db,principal,space_id,kind=None,source_id=None,*,limit=100,matching_ids=None,group_duplicates=True):
    require_role(db,space_id,principal)
    query=select(IntelligenceSignal).where(IntelligenceSignal.space_id==space_id)
    if matching_ids is not None: query=query.where(IntelligenceSignal.id.in_(matching_ids))
    if kind: query=query.where(IntelligenceSignal.kind==kind)
    if source_id: query=query.where(IntelligenceSignal.source_id==source_id)
    result=[]
    readable_sources={}
    for row in db.scalars(query.order_by(IntelligenceSignal.created_at.desc(), IntelligenceSignal.id)):
        if row.source_id not in readable_sources:
            try:
                source_for(db,principal,row.source_id)
                readable_sources[row.source_id]=True
            except HTTPException as exc:
                if exc.status_code not in (403,404):
                    raise
                readable_sources[row.source_id]=False
        if readable_sources[row.source_id]:
            try:
                result.append(_signal_out(db, row))
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
                continue
            if limit is not None and len(result) >= limit:
                break
    if not group_duplicates:
        return result
    from app.services.commercial_signal_evidence import group_signals
    return group_signals(db,space_id,result)

def signal_revisions(db,principal,signal_id):
    signal = signal_for(db, principal, signal_id, check_current_url=False)
    result = []
    rows = db.scalars(select(IntelligenceSignalRevision).where(
        IntelligenceSignalRevision.signal_id == signal_id
    ).order_by(IntelligenceSignalRevision.version.desc()))
    for revision in rows:
        try:
            result.append(_signal_out(db, signal, revision))
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
    return result

def get_evidence(db,principal,revision_id):
    revision=db.get(CollectorDocumentRevision,revision_id)
    scope=db.scalar(select(CommercialEvidenceScope).where(CommercialEvidenceScope.source_item_id==revision.source_item_id)) if revision else None
    if scope is None: fail('evidence_not_found',404)
    source = source_for(db, principal, scope.source_id)
    signal_revision = db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.revision_id == revision.id))
    if signal_revision is None:
        fail("evidence_not_found", 404)
    try:
        column_url(signal_revision.payload["url"], source.config)
    except HTTPException as exc:
        if exc.status_code != 422:
            raise
        fail("source_access_denied", 403)
    asset=db.get(CollectorRawAsset,revision.raw_asset_id)
    spans=db.scalars(select(CollectorSourceSpan).where(CollectorSourceSpan.revision_id==revision_id).order_by(CollectorSourceSpan.char_start)).all()
    return {'revision_id':str(revision.id),'source_id':str(scope.source_id),'space_id':str(scope.space_id),'raw_text':asset.raw_text,'raw_sha256':asset.sha256,'content_digest':revision.normalized_sha256,'parser_fingerprint':revision.parser_fingerprint,'spans':[{'id':str(s.id),'revision_id':str(s.revision_id),'text':s.text,'char_start':s.char_start,'char_end':s.char_end,'page_no':s.page_no} for s in spans]}

def manual_import(db,principal,source_id,payload:ManualImport,*,expected_source_revision=None,pin_provenance=False):
    source=source_for(db,principal,source_id,'editor')
    if source.config.get('collection_method')=='registered_http': fail('manual_import_not_authorized',403)
    if source.status=='draft': fail('source_not_active')
    db.execute(update(KnowledgeSpace).where(KnowledgeSpace.id==source.space_id).values(status=KnowledgeSpace.status))
    db.execute(update(SourceRegistration).where(SourceRegistration.id==source.id).values(last_status=SourceRegistration.last_status))
    source=source_for(db,principal,source_id,'editor')
    if source.status=='draft' or source.config.get('collection_method')=='registered_http': fail('manual_import_not_authorized',403)
    if expected_source_revision is not None and source.revision != expected_source_revision: fail('source_revision_conflict')
    doc=payload.model_dump(mode='json'); request_hash=runtime.digest({**doc,'actor_id':str(principal.user_id)})
    receipt=db.scalar(select(SourceImportReceipt).where(SourceImportReceipt.source_id==source_id,SourceImportReceipt.idempotency_key==payload.idempotency_key))
    approved_url = column_url(doc['url'], source.config)
    mode = source.config.get("origin_mode", "registered_column")
    if mode == "known_link" and approved_url != column_url(source.config["entry_url"], source.config):
        fail("source_known_link_mismatch", 422)
    if mode == "authorized_push" and str(principal.user_id) != str(source.config.get("operator_id") or source.owner_id):
        fail("source_push_principal_mismatch", 403)
    if receipt:
        if receipt.request_digest!=request_hash: fail('idempotency_conflict')
        signal=db.get(IntelligenceSignal,receipt.signal_id); revision=db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.signal_id==signal.id,IntelligenceSignalRevision.revision_id==receipt.revision_id))
        docrev = db.get(CollectorDocumentRevision, receipt.revision_id)
        if not pin_provenance or (revision.payload['url'] == approved_url and docrev.diagnostics_payload.get('authorization_ref') == payload.authorization_ref):
            column_url(revision.payload['url'], source.config)
            return {'signals':[_signal_out(db,signal,revision)],'captured':0}
        # An older importer deduplicated identical text from different approved origins.
        # Rebind this exact command's receipt to its own evidence without changing any other receipt.
    signal,docrev,created = _record(db,source,doc,payload.authorization_ref,manual=True,pin_provenance=pin_provenance)
    if receipt:
        receipt.revision_id = docrev.id
    else:
        db.add(SourceImportReceipt(source_id=source_id,actor_id=principal.user_id,idempotency_key=payload.idempotency_key,request_digest=request_hash,signal_id=signal.id,revision_id=docrev.id))
    if not access_blocked(source):
        source.last_status='manual_captured';source.error_code=None;source.last_success_at=now()
    db.commit(); revision=db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.signal_id==signal.id,IntelligenceSignalRevision.revision_id==docrev.id))
    return {'signals':[_signal_out(db,signal,revision)],'captured':int(created)}

def record_stage(ctx,stage_input):
    data=stage_input['request']; result=stage_input['outputs']['intelligence_fetch']
    _source_from_ctx(ctx,data)
    with ctx.factory() as db:
        run=runtime._lock_lease(db,ctx.lease)
        db.execute(update(KnowledgeSpace).where(KnowledgeSpace.id==run.space_id).values(status=KnowledgeSpace.status))
        source=db.get(SourceRegistration,UUID(data['source_id']))
        db.execute(update(SourceRegistration).where(SourceRegistration.id==source.id).values(last_status=SourceRegistration.last_status))
        source=source_for(db,Principal(run.actor_id),source.id,'editor')
        if source.status!='active' or source.revision!=data['source_revision']: fail('source_paused_or_changed')
        _live_watch(db,data.get('watchlist_id'),source,data.get('watchlist_revision'))
        attempt=db.scalar(select(SourceFetchAttempt).where(SourceFetchAttempt.run_id==run.id))
        if attempt is not None and attempt.status not in {'queued','running'}:
            if attempt.status=='failed': raise runtime.RuntimeFailure(attempt.error_code or 'source_failed')
            ids=[]
            for doc in result['documents']:
                canonical='source:'+str(source.id)+':'+sha(doc.get('native_id') or 'url:'+sha(checked_url(doc['url'],source.config['approved_domains'])))
                signal=db.scalar(select(IntelligenceSignal).where(IntelligenceSignal.space_id==source.space_id,IntelligenceSignal.canonical_key==canonical))
                if signal and (not result.get('keywords') or any(k.casefold() in (doc['title']+' '+doc['body']).casefold() for k in result['keywords'])): ids.append(str(signal.id))
            return {'document_count':len(result['documents']),'captured':attempt.captured,'signal_ids':ids,'matched_watchlist_only':bool(result.get('keywords'))}
        captured=0; signal_ids=[]
        if result['status']!='failed':
            for doc in result['documents']:
                signal,_,created=_record(db,source,doc,source.config['authorization_ref'],track='track_cursor' in data);captured+=int(created)
                if not result.get('keywords') or any(k.casefold() in (doc['title']+' '+doc['body']).casefold() for k in result['keywords']): signal_ids.append(str(signal.id))
        source.last_status=result['status'];source.error_code=result.get('error_code');source.next_due_at=now()+timedelta(minutes=source.config['interval_minutes'])
        if 'track_cursor' in data and result.get('error_code'):
            from app.services.commercial_track_scan import backoff_minutes
            source.next_due_at = now() + timedelta(minutes=backoff_minutes(db, source, run.id))
        if result['status'] not in {'failed', 'partial'}: source.last_success_at=now()
        attempt.status=result['status'];attempt.error_code=result.get('error_code');attempt.captured=captured;db.commit()
    if result['status']=='failed': raise runtime.RuntimeFailure(result.get('error_code','source_failed'))
    return {'document_count':len(result['documents']),'captured':captured,'signal_ids':signal_ids,'matched_watchlist_only':bool(result.get('keywords'))}

def execute_source_run(factory,*,run_id,worker_id,transport=http_read):
    with factory() as db:
        if not db.scalar(select(SourceFetchAttempt.id).where(SourceFetchAttempt.run_id==run_id)):
            raise runtime.RuntimeFailure('source_queue_reservation_missing')
    registry={'intelligence_fetch':runtime.StageDefinition('1',lambda ctx,data:fetch_stage(ctx,data,transport)), 'intelligence_record':runtime.StageDefinition('1',record_stage)}
    try:
        return runtime.execute_run(factory,run_id=run_id,worker_id=worker_id,registry=registry)
    except Exception:
        with factory() as db:
            run=db.get(runtime.CommercialRun,run_id)
            attempt=db.scalar(select(SourceFetchAttempt).where(SourceFetchAttempt.run_id==run_id))
            if attempt and attempt.status in {'queued','running'} and run.status in {'failed','cancelled','reconcile_required'}:
                db.execute(update(SourceRegistration).where(SourceRegistration.id==attempt.source_id).values(last_status=SourceRegistration.last_status))
                source=db.get(SourceRegistration,attempt.source_id,populate_existing=True)
                attempt.status='failed';attempt.error_code=run.error_code or run.status
                source.last_status='failed';source.error_code=attempt.error_code;db.commit()
        raise

def queue_due(db,principal,space_id):
    require_role(db,space_id,principal,'editor'); results=[]; skipped=[]
    watches=db.scalars(select(IntelligenceWatchlist).where(IntelligenceWatchlist.space_id==space_id,IntelligenceWatchlist.enabled.is_(True))).all()
    for watch in watches:
        for source_id in watch.source_ids:
            try:
                source=source_for(db,principal,UUID(source_id),'editor')
                if access_blocked(source) or source.status!='active' or (source.next_due_at and _utc(source.next_due_at)>now()): continue
                slot=int(now().timestamp()//(source.config['interval_minutes']*60))
                results.append(queue_fetch(db,principal,source.id,FetchRequest(idempotency_key=f'due:{watch.id}:{watch.revision}:{source.revision}:{slot}',watchlist_id=watch.id)))
            except HTTPException as exc:
                db.rollback();skipped.append({'source_id':source_id,'status':'not_queued','http_status':exc.status_code})
    return {'queued':results,'skipped':skipped}

def drain_source_queue(factory,*,principal,space_id,worker_id='intelligence-cli',transport=http_read):
    with factory() as db:
        require_role(db,space_id,principal,'editor')
        ids=db.scalars(select(runtime.CommercialRun.id).join(SourceFetchAttempt,SourceFetchAttempt.run_id==runtime.CommercialRun.id).where(runtime.CommercialRun.space_id==space_id,runtime.CommercialRun.actor_id==principal.user_id,runtime.CommercialRun.workflow_key=='intelligence.source',or_(runtime.CommercialRun.status=='queued',and_(runtime.CommercialRun.status=='running',runtime.CommercialRun.lease_expires_at<=now()))).order_by(runtime.CommercialRun.created_at).limit(100)).all()
    results=[]
    for run_id in ids:
        try:
            execute_source_run(factory,run_id=run_id,worker_id=worker_id,transport=transport)
            results.append({'run_id':str(run_id),'status':'succeeded'})
        except Exception:
            with factory() as db:
                run=db.get(runtime.CommercialRun,run_id)
                results.append({'run_id':str(run_id),'status':run.status,'error_code':run.error_code})
    return results

def source_subject_allowed(db, space_id, project_id, subject_user_id, refs):
    from app.services.commercial_memory_access import readable_evidence
    if not refs:
        return False
    visible = readable_evidence(db, space_id, project_id, Principal(subject_user_id), refs)
    return all(ref in visible for ref in refs)


def source_guard(db, principal, scope, refs):
    from app.services.commercial_memory_access import readable_evidence
    if scope.actor_id != principal.user_id or not refs:
        return False
    visible = readable_evidence(db, scope.space_id, scope.project_id, principal, refs)
    return all(ref in visible for ref in refs)


def feedback(db,principal,signal_id,payload):
    current=get_signal(db,principal,signal_id);require_role(db,UUID(current['space_id']),principal,'reviewer')
    if str(payload.revision_id)!=current['revision_id']: fail('signal_revision_conflict')
    if payload.outcome=='handoff':
        if payload.target_user_id is None: fail('handoff_target_required',422)
        active=db.scalar(select(CommercialCredential.is_active).where(CommercialCredential.user_id==payload.target_user_id))
        space=db.get(KnowledgeSpace,UUID(current['space_id']))
        member=db.scalar(select(KnowledgeSpaceMembership.role).where(KnowledgeSpaceMembership.space_id==space.id,KnowledgeSpaceMembership.member_id==str(payload.target_user_id)))
        source=db.get(SourceRegistration,UUID(current['source_id']))
        if not active or (space.owner_user_id!=payload.target_user_id and not member) or (source.config['audience']=='owner' and source.owner_id!=payload.target_user_id): fail('handoff_target_not_authorized',403)
    elif payload.target_user_id is not None: fail('unexpected_handoff_target',422)
    row=IntelligenceFeedback(signal_id=signal_id,revision_id=payload.revision_id,actor_id=principal.user_id,target_user_id=payload.target_user_id,outcome=payload.outcome,reason=payload.reason);db.add(row);db.commit()
    return {'id':str(row.id),'signal_id':str(signal_id),'revision_id':str(row.revision_id),'outcome':row.outcome,'reason':row.reason,'actor_id':str(row.actor_id),'target_user_id':str(row.target_user_id) if row.target_user_id else None,'message_sent':False}

def main():
    parser=argparse.ArgumentParser(description='Queue/execute due source reads using an existing active server-managed account; no schema changes.')
    parser.add_argument('--space-id',required=True,type=UUID);parser.add_argument('--actor-id',required=True,type=UUID)
    parser.add_argument('--execute',action='store_true',help='Queue due sources then drain this actor’s pending/reclaimable runs')
    parser.add_argument('--drain',action='store_true',help='Only resume existing pending/reclaimable runs; do not enqueue due sources')
    args=parser.parse_args()
    from app.db.session import SessionLocal
    principal=Principal(args.actor_id)
    if not args.drain:
        with SessionLocal() as db: result=queue_due(db,principal,args.space_id)
        print(json.dumps({'queued_run_ids':[r['id'] for r in result['queued']],'skipped':result['skipped']}))
    if args.execute or args.drain:
        print(json.dumps({'runs':drain_source_queue(SessionLocal,principal=principal,space_id=args.space_id)}))

if __name__=='__main__': main()
