"""Project-bound presentation studio. Files and working copies are request-local."""

import base64
import binascii
import re
import threading
from contextlib import contextmanager
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_business as business
from app.services import commercial_local_inference as inference
from app.services import commercial_slides_brand as branding
from app.services import commercial_slides_icons as icons
from app.services import commercial_slides_provider as provider
from app.services.commercial_identity import Principal, current_principal

# Includes the base64 envelope for an input up to 10 MiB. The stream bound
# applies to chunked uploads too. Never echo a submitted slide on a 422.
MAX_REQUEST = 14_100_000
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
_slots = threading.BoundedSemaphore(2)


class SlidesRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request: Request):
            size = 0

            async def receive():
                nonlocal size
                event = await request.receive()
                size += len(event.get("body", b""))
                if size > MAX_REQUEST:
                    raise HTTPException(413, {"code": "slides_too_large"})
                return event

            try:
                res = await handler(Request(request.scope, receive))
            except (
                RequestValidationError,
                ValidationError,
                RecursionError,
                UnicodeError,
            ):
                raise HTTPException(422, {"code": "slides_invalid"}) from None
            res.headers["Cache-Control"] = "private, no-store"
            res.headers["X-Content-Type-Options"] = "nosniff"
            return res

        return guarded


router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab/slides",
    tags=["commercial-slides"],
    route_class=SlidesRoute,
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Theme = Literal["azure", "jade", "midnight"]
Lang = Literal["zh", "en"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def printable(value: str):
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
        raise ValueError("invalid_text")
    return value


class ChartPoint(Strict):
    label: str = Field(min_length=1, max_length=12)
    value: int | float = Field(ge=-1_000_000_000, le=1_000_000_000)


class Chart(Strict):
    kind: Literal["column", "line"]
    series: str = Field(min_length=1, max_length=28)
    unit: str = Field(max_length=8)
    points: list[ChartPoint] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def validate_values(self) -> Self:
        from app.services.commercial_slides_chart import validate_chart

        validate_chart(self.model_dump())
        return self


class Slide(Strict):
    treatment: Literal["focus", "columns", "sectionLight", "sectionDark"] | None = (
        Field(default=None, exclude_if=lambda v: v is None)
    )
    chart: Chart | None = Field(default=None, exclude_if=lambda v: v is None)
    transition: Literal["fade", "wipe", "push"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    title: str = Field(min_length=1, max_length=96)
    layout: Literal[
        "cover", "brief", "flow", "compare", "action", "evidence", "journey", "layers"
    ]
    body: list[Annotated[str, Field(max_length=140)]] = Field(max_length=6)
    notes: str = Field(max_length=1800)
    source: str = Field(max_length=280)
    locked: bool
    image: str = Field(max_length=2_000_032)


class Deck(Strict):
    brand: branding.Brand | None = Field(default=None, exclude_if=lambda v: v is None)
    title: str = Field(min_length=1, max_length=120)
    theme: Theme
    slides: list[Slide] = Field(min_length=1, max_length=32)
    warnings: list[Annotated[str, Field(max_length=300)]] = Field(max_length=64)

    @model_validator(mode="after")
    def check_content(self) -> Self:
        from app.services.commercial_slides_pptx import TOTAL_IMAGES, validate_image

        if not printable(self.title).strip():
            raise ValueError("empty_title")
        for warning in self.warnings:
            printable(warning)
        total = 0
        for page in self.slides:
            if not printable(page.title).strip():
                raise ValueError("empty_slide")
            for value in (*page.body, page.source, page.notes):
                printable(value)
            if page.image and page.chart:
                raise ValueError("one_main_visual")
            if page.image:
                total += len(validate_image(page.image))
                if total > TOTAL_IMAGES:
                    raise ValueError("too_many_images")
        return self


class Project(Strict):
    revision: int = Field(ge=0)


ProviderId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class Probe(Project):
    provider_id: ProviderId


class Plan(Project):
    composition: Literal["auto", "evidence", "journey", "layers"] | None = None
    provider_id: ProviderId | None = None
    external_consent: bool = False
    mode: Literal["create", "rewrite", "beautify", "revise"]
    lang: Lang
    theme: Theme
    count: int = Field(ge=0, le=16)
    use_ai: bool
    material: str = Field(max_length=12000)
    prompt: str = Field(min_length=1, max_length=1600)
    deck: Deck | None = None
    index: int | None = Field(default=None, ge=0, lt=32)

    @model_validator(mode="after")
    def check_selection(self) -> Self:
        if self.composition and (self.mode != "create" or self.count != 1):
            raise ValueError("single_slide_only")
        if (self.provider_id is not None) != self.external_consent or (
            self.provider_id and (not self.use_ai or self.mode == "beautify")
        ):
            raise ValueError("external_consent")
        printable(self.material)
        if not printable(self.prompt).strip():
            raise ValueError("empty_prompt")
        if (self.mode == "create") != (self.deck is None):
            raise ValueError("invalid_operation")
        if (self.mode == "revise") != (self.index is not None):
            raise ValueError("invalid_selection")
        if self.deck is not None:
            pages = self.deck.slides
            if self.index is not None:
                if self.index >= len(pages) or pages[self.index].locked:
                    raise ValueError("locked_or_missing")
            elif all(s.locked for s in pages):
                raise ValueError("all_locked")
        return self


class BlockCitation(Strict):
    label: str
    lines: list[int]


class Craft(Strict):
    citations: list[BlockCitation] | None = None
    layout: Literal["evidence", "journey", "layers"]
    covered: list[int]
    missing: list[int]
    flags: list[str]


class Planned(Strict):
    craft: Craft | None = None
    deck: Deck
    engine: Literal["local", "ollama", "fallback", "api"]
    model_pages: list[int] = Field(default_factory=list)
    route: str
    message: str


class IconReview(Project):
    image: str = Field(min_length=1, max_length=2_000_032)
    title: str = Field(max_length=96)


class File(Project):
    lang: Lang
    content: str = Field(min_length=4, max_length=13_981_016)


class Copy(Project):
    deck: Deck


class Proof(Copy):
    lang: Lang = "zh"


class Export(Copy):
    include_notes: bool = False


def authorize(db, actor, oid, revision=None):
    project = business._opportunity(db, actor, oid, "reviewer")
    if revision is not None and project.revision != revision:
        raise HTTPException(409, {"code": "slides_project_changed"})
    return project.revision


@contextmanager
def operation(db, actor, oid, revision):
    authorize(db, actor, oid, revision)
    # Release the read transaction during inference. Recheck access and the
    # project revision on a fresh snapshot before returning any material.
    db.rollback()
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, {"code": "slides_busy"})
    try:
        yield
    finally:
        _slots.release()
    authorize(db, actor, oid, revision)


@router.get("")
def capabilities(oid: UUID, db: DB, actor: Actor):
    revision = authorize(db, actor, oid)
    model = inference.configured()
    try:
        active = provider.providers()
    except provider.ProviderError:
        active = []
    return {
        "revision": revision,
        "model": model[0] if model else None,
        "providers": active,
        **({"icon_review": True} if icons.configuration() else {}),
    }


def _error(exc):
    kind = str(exc)
    if kind in {"auth", "key", "provider", "config"}:
        return HTTPException(422, {"code": "slides_provider_config"})
    if kind in {"sensitive", "budget"}:
        return HTTPException(422, {"code": "slides_provider_input"})
    if kind == "busy":
        return HTTPException(429, {"code": "slides_provider_busy"})
    return HTTPException(502, {"code": "slides_provider_failed"})


def _credential(request):
    keys = request.headers.getlist("X-Slides-Api-Key")
    if not keys:
        return None
    if (
        len(keys) != 1
        or not keys[0]
        or (
            request.url.scheme != "https"
            and request.url.hostname not in ("localhost", "127.0.0.1", "::1")
        )
    ):
        raise HTTPException(400, {"code": "slides_insecure_endpoint"})
    return keys[0]


@router.post("/probe")
def probe(oid: UUID, cmd: Probe, request: Request, db: DB, actor: Actor):
    with operation(db, actor, oid, cmd.revision):
        try:
            target = provider.resolve(cmd.provider_id, _credential(request))
            provider.probe(target)
        except provider.ProviderError as exc:
            raise _error(exc) from None
    return {"ready": True, "model": target.model}


@router.post("/plan", response_model_exclude_none=True)
def plan(oid: UUID, cmd: Plan, request: Request, db: DB, actor: Actor):
    from app.services import commercial_slides_planner as planner

    with operation(db, actor, oid, cmd.revision):
        try:
            data = cmd.model_dump(
                exclude={"revision", "provider_id", "external_consent"}
            )
            key = _credential(request)
            if cmd.provider_id:
                from app.services import commercial_slides_remote as remote

                profile = provider.resolve(cmd.provider_id, key)
                try:
                    draft = remote.plan(data, profile)
                except provider.ProviderError as invalid:
                    if not cmd.composition or str(invalid) not in {
                        "invalid",
                        "incomplete",
                    }:
                        raise
                    # A rejected single-page reply must never enter the draft.
                    # Work exclusively from the original brief, without a second call.
                    draft = planner.plan({**data, "use_ai": False})
                    if not draft["craft"]["covered"]:
                        raise
                    notice = (
                        "The model draft failed validation. Only the original input was used."
                        if cmd.lang == "en"
                        else "模型稿未通过校验，已按原文排版，未采用模型文案。"
                    )
                    draft.update(engine="fallback", model_pages=[], message=notice)
                    draft["craft"]["flags"].insert(0, notice)
                    draft["deck"]["warnings"] = list(draft["craft"]["flags"])
                result = Planned.model_validate(draft)
            elif key is not None:
                raise HTTPException(422, {"code": "slides_provider_config"})
            else:
                result = Planned.model_validate(planner.plan(data))
        except provider.ProviderError as exc:
            raise _error(exc) from None
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, {"code": "slides_plan_invalid"}) from None
        if cmd.deck:
            before, after = cmd.deck.slides, result.deck.slides
            if cmd.deck.brand != result.deck.brand or len(before) != len(after):
                raise HTTPException(422, {"code": "slides_scope"})
            for i, (old, new) in enumerate(zip(before, after)):
                protected = old.locked or (cmd.index is not None and i != cmd.index)
                if (
                    (protected and (old != new or cmd.deck.theme != result.deck.theme))
                    or old.chart != new.chart
                    or old.transition != new.transition
                    or old.image != new.image
                    or old.locked != new.locked
                    or (
                        cmd.mode == "beautify"
                        and old.model_copy(update={"layout": new.layout}) != new
                    )
                ):
                    raise HTTPException(422, {"code": "slides_scope"})
    return result


@router.post("/import")
def load(oid: UUID, cmd: File, db: DB, actor: Actor):
    from app.services.commercial_slides_pptx import MAX_BYTES, import_pptx

    with operation(db, actor, oid, cmd.revision):
        try:
            data = base64.b64decode(cmd.content, validate=True)
            if len(data) > MAX_BYTES:
                raise HTTPException(413, {"code": "slides_too_large"})
            result = Deck.model_validate(import_pptx(data, cmd.lang))
        except (ValueError, TypeError, binascii.Error):
            raise HTTPException(422, {"code": "slides_file_invalid"}) from None
    return result


@router.post("/icon-review")
def icon_review(oid: UUID, cmd: IconReview, db: DB, actor: Actor):
    with operation(db, actor, oid, cmd.revision):
        try:
            return icons.review(printable(cmd.title), cmd.image)
        except icons.Unavailable:
            raise HTTPException(503, {"code": "slides_icon_unavailable"}) from None
        except icons.Busy:
            raise HTTPException(429, {"code": "slides_busy"}) from None
        except ValueError:
            raise HTTPException(422, {"code": "slides_invalid"}) from None


@router.post("/brand")
def template(oid: UUID, cmd: File, db: DB, actor: Actor):
    from app.services.commercial_slides_pptx import MAX_BYTES

    with operation(db, actor, oid, cmd.revision):
        try:
            raw = base64.b64decode(cmd.content, validate=True)
            if len(raw) > MAX_BYTES:
                raise HTTPException(413, {"code": "slides_too_large"})
            result = branding.extract_brand(raw, cmd.lang)
        except (ValueError, TypeError, binascii.Error):
            raise HTTPException(422, {"code": "slides_brand_invalid"}) from None
    return result


@router.post("/proof")
def inspect_render(oid: UUID, cmd: Proof, db: DB, actor: Actor):
    from app.services.commercial_slides_proof import proof

    with operation(db, actor, oid, cmd.revision):
        deck = cmd.deck.model_dump()
        for page in deck["slides"]:
            page["notes"] = ""
        try:
            result = proof(deck, cmd.lang)
        except ValueError:
            raise HTTPException(422, {"code": "slides_layout_invalid"}) from None
    return result


@router.post("/resume")
def resume(oid: UUID, cmd: Copy, db: DB, actor: Actor):
    authorize(db, actor, oid, cmd.revision)
    return cmd.deck


@router.post("/export")
def export(oid: UUID, cmd: Export, db: DB, actor: Actor):
    from app.services.commercial_slides_pptx import export_pptx

    with operation(db, actor, oid, cmd.revision):
        deck = cmd.deck.model_dump()
        if not cmd.include_notes:
            for slide in deck["slides"]:
                slide["notes"] = ""
        try:
            content = export_pptx(deck)
        except ValueError:
            raise HTTPException(422, {"code": "slides_layout_invalid"}) from None
    return Response(
        content,
        media_type=PPTX,
        headers={"Content-Disposition": 'attachment; filename="presentation.pptx"'},
    )
