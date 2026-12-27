"""Local permission-aware evidence drafts. Never loads a plugin or executes a side effect."""

import json
import sys
from hashlib import sha256
from time import monotonic_ns
from typing import Annotated, Literal

from forecast_io import Parser, ensure, instant, load, run
from pydantic import Field, model_validator
from references import (
    Address,
    Hex,
    Record,
    Scope,
    catalogue,
    propose,
)
from references import (
    Legacy as Citation,
)

Name = Annotated[str, Field(pattern=r"^[A-Za-z][0-9A-Za-z_-]{0,63}$")]
Version = Annotated[str, Field(pattern=r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")]
Right = Literal["evidence.read", "draft.create", "network.request"]
Value = Annotated[str, Field(min_length=1, max_length=1200)]
Names = Annotated[list[Name], Field(max_length=64)]


def digest(value):
    return sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def memory_bytes():
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


class Plugin(Record):
    name: Name
    version: Version
    runner: Literal["template", "langgraph", "pydantic_ai"]
    task: Literal["qualification", "visit_preparation", "contract", "issue", "customer"]


class Declaration(Record):
    permissions: list[Right] = Field(min_length=2, max_length=3)
    required: Names
    optional: Names
    dependencies: Names
    human_confirmation: bool

    @model_validator(mode="after")
    def complete(self):
        rights = set(self.permissions)
        ensure(self.human_confirmation and self.required)
        ensure("evidence.read" in rights and "draft.create" in rights)
        ensure(("network.request" in rights) == bool(self.dependencies))
        for fields in (
            self.required + self.optional,
            self.dependencies,
            self.permissions,
        ):
            ensure(len(fields) == len(set(fields)))
        return self


class Manifest(Plugin, Declaration):
    protocol: Literal["af.tool.2"]


def convert(payload):
    ensure(set(payload) == {"plugin", "declaration"})
    plugin = Plugin.model_validate(payload["plugin"])
    declaration = Declaration.model_validate(payload["declaration"])
    manifest = Manifest(
        **plugin.model_dump(), **declaration.model_dump(), protocol="af.tool.2"
    ).model_dump()
    return {"manifest": manifest, "fingerprint": digest(manifest)}


def rollback(payload):
    ensure(set(payload) == {"manifest", "fingerprint"})
    current = Manifest.model_validate(payload["manifest"])
    ensure(digest(current.model_dump()) == payload["fingerprint"])
    return {
        "plugin": current.model_dump(include=set(Plugin.model_fields)),
        "legacy_callable": False,
    }


class Limit(Record):
    calls: int = Field(ge=1, le=128)
    milliseconds: int = Field(ge=1, le=60000)
    memory_mb: int = Field(ge=1, le=32768)


class Grant(Scope):
    subject: Name
    actor: Literal["model", "human"]
    project_revision: Hex
    tool: Hex
    observed_at: str
    expires_at: str
    fields: Names
    permissions: list[Right]
    dependencies: Names = Field(default_factory=list)
    offline: bool = True
    retired: bool = False
    revoked: bool = False
    review_subject: Name | None = None
    limit: Limit


class Envelope(Record):
    manifest: Manifest
    grant: Grant
    at: str


class Selection(Record):
    field: Name
    address: Address
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class Trial(Envelope):
    context: dict[Name, Value] = Field(max_length=128)
    remove: Names = Field(default_factory=list)
    projects: list[dict] = Field(default_factory=list, max_length=100)
    evidence: list[Selection] = Field(default_factory=list, max_length=128)
    stop_after: int | None = Field(default=None, ge=1, le=128)


def scope_of(obj):
    return obj.model_dump(include=set(Scope.model_fields))


def allowed(item):
    g = item.grant
    at, observed = instant(item.at), instant(g.observed_at)
    ensure(
        observed <= at < instant(g.expires_at)
        and (at - observed).total_seconds() <= 300
    )
    ensure(not g.revoked and digest(item.manifest.model_dump()) == g.tool)
    ensure("evidence.read" in g.permissions)


def inputs(trial):
    m, g = trial.manifest, trial.grant
    ensure(set(m.permissions) <= set(g.permissions))
    ensure(set(trial.remove) <= set(m.optional))
    selected = (set(m.required + m.optional) & set(g.fields)) - set(trial.remove)
    ensure(set(m.required) <= selected and set(m.required) <= trial.context.keys())
    values = {
        key: trial.context[key]
        for key in m.required + m.optional
        if key in selected and key in trial.context
    }
    ensure(all(value.strip() for value in values.values()))
    return values


class Step(Selection):
    previous: Hex
    result: Hex
    link: Hex


class Checkpoint(Record):
    scope: Scope
    subject: Name
    actor: Literal["model", "human"]
    tool: Hex
    version: Version
    project_revision: Hex
    observed_at: str
    started_at: str
    input_digest: Hex
    planned: int = Field(ge=0, le=128)
    elapsed_ms: int = Field(ge=0)
    steps: list[Step] = Field(max_length=128)
    checksum: Hex


def seal(state):
    state["checksum"] = digest(state)
    return state


def verified(envelope, raw, *, archive=False):
    checkpoint = Checkpoint.model_validate(raw)
    g = envelope.grant
    ensure(digest(checkpoint.model_dump(exclude={"checksum"})) == checkpoint.checksum)
    ensure(
        checkpoint.scope.model_dump() == scope_of(g)
        and checkpoint.tool == g.tool
        and (
            (checkpoint.subject == g.subject and checkpoint.actor == g.actor)
            or (
                archive
                and g.actor == "human"
                and g.review_subject == checkpoint.subject
            )
        )
        and checkpoint.version == envelope.manifest.version
    )
    ensure(instant(checkpoint.observed_at) <= instant(g.observed_at))
    prior = checkpoint.input_digest
    for step in checkpoint.steps:
        ensure(step.field in g.fields and scope_of(step.address) == scope_of(g))
        ensure(
            prior == step.previous
            and digest(step.model_dump(exclude={"link"})) == step.link
        )
        prior = step.link
    return checkpoint


def trace(trial, old=None):
    start = monotonic_ns()
    g, m = trial.grant, trial.manifest
    values = inputs(trial)
    planned = {s.field: s for s in trial.evidence}
    ensure(len(planned) == len(trial.evidence) and planned.keys() <= values.keys())
    fingerprint = digest(
        [
            g.tool,
            scope_of(g),
            g.project_revision,
            values,
            [s.model_dump() for s in trial.evidence],
        ]
    )
    previous_steps = []
    elapsed = 0
    if old is not None:
        ensure(
            old.project_revision == g.project_revision
            and old.input_digest == fingerprint
        )
        ensure(len(old.steps) < old.planned == len(trial.evidence))
        ensure(
            instant(g.observed_at) > instant(old.observed_at)
            and instant(g.observed_at) >= instant(old.started_at)
        )
        previous_steps = old.steps
        elapsed = old.elapsed_ms
    state = {
        "scope": scope_of(g),
        "subject": g.subject,
        "actor": g.actor,
        "tool": g.tool,
        "version": m.version,
        "project_revision": g.project_revision,
        "observed_at": g.observed_at,
        "started_at": old.started_at if old else trial.at,
        "input_digest": fingerprint,
        "planned": len(trial.evidence),
    }
    links = []

    def used():
        return elapsed + (monotonic_ns() - start + 999999) // 1000000

    def denied(calls):
        if calls > g.limit.calls:
            return "calls"
        if used() > g.limit.milliseconds:
            return "timeout"
        if memory_bytes() > g.limit.memory_mb * 1024 * 1024:
            return "memory"
        return None

    def stop(reason):
        return {"status": "limited", "reason": reason}

    if reason := denied(len(previous_steps)):
        return stop(reason)
    index = catalogue(trial.projects)
    prior = fingerprint
    for selection in trial.evidence:
        if reason := denied(len(links) + 1):
            return stop(reason)
        a = selection.address
        ensure(scope_of(a) == scope_of(g))
        lookup = Citation(
            **scope_of(g), document=a.document, ref=a.ref, expected_text=a.expected_text
        )
        status, current = propose(index, lookup)
        ensure(status == "candidate" and a == current)
        rows = index[a.space_id, a.project_id][1][a.lot, a.document]
        matches = [r for r in rows if r["ref"] == a.ref]
        ensure(len(matches) == 1)
        text = matches[0]["text"]
        ensure(0 <= selection.start < selection.end <= len(text))
        ensure(text[selection.start : selection.end] == values[selection.field])
        step = {
            **selection.model_dump(),
            "previous": prior,
            "result": digest(values[selection.field]),
        }
        step["link"] = prior = digest(step)
        if len(links) < len(previous_steps):
            ensure(previous_steps[len(links)].model_dump() == step)
        links.append(step)
        if (
            trial.stop_after
            and len(links) - len(previous_steps) >= trial.stop_after
            and len(links) < len(trial.evidence)
        ):
            break
    ensure(len(links) >= len(previous_steps))
    if reason := denied(len(links)):
        return stop(reason)
    saved = seal({**state, "steps": links, "elapsed_ms": used()})
    if reason := denied(len(links)):
        return stop(reason)
    if len(links) < len(trial.evidence):
        return {"status": "paused", "checkpoint": saved}
    return {
        "status": "draft_only",
        "checkpoint": saved,
        "task": m.task,
        "verified_fields": {s["field"]: values[s["field"]] for s in links},
        "follow_up": [name for name in values if name not in planned],
        "needs_human_review": True,
    }


class Correction(Record):
    link: Hex
    kind: Literal["misquote", "calculation", "authority", "stale"]
    reviewer: Name
    note: Value


REMEDIES = {
    "misquote": "reselect_source",
    "calculation": "recompute_from_inputs",
    "authority": "return_to_owner",
    "stale": "refresh_snapshot",
}


def operate(mode, payload):
    data = dict(payload)
    archive = mode in ("history", "review")
    previous = (
        data.pop("checkpoint") if mode in ("history", "review", "resume") else None
    )
    correction = data.pop("correction") if mode == "review" else None
    item = (Envelope if archive else Trial).model_validate(data)
    allowed(item)
    g, m = item.grant, item.manifest
    if archive:
        saved = verified(item, previous, archive=True)
        if mode == "history":
            return {
                "status": "historical",
                "tool": m.name,
                "version": saved.version,
                "retired": g.retired,
                "stale": saved.project_revision != g.project_revision,
                "steps": [s.model_dump() for s in saved.steps],
            }
        change = Correction.model_validate(correction)
        ensure(
            g.actor == "human" and g.subject == change.reviewer and change.note.strip()
        )
        ensure(change.link in {s.link for s in saved.steps})
        return {
            "status": "review_required",
            "issue": change.model_dump(),
            "next": REMEDIES[change.kind],
            "original": saved.checksum,
        }
    if g.retired:
        return {"status": "native_fallback", "task": m.task}
    if m.dependencies and (g.offline or not set(m.dependencies) <= set(g.dependencies)):
        return {"status": "external_blocked", "dependencies": m.dependencies}
    if mode == "preview":
        return {
            "status": "preview",
            "fields": inputs(item),
            "dependencies": m.dependencies,
        }
    ensure(mode in ("draft", "resume"))
    return trace(item, verified(item, previous) if mode == "resume" else None)


def execute(mode, data):
    if mode == "convert":
        result = convert(data)
    elif mode == "rollback":
        result = rollback(data)
    else:
        result = operate(mode, data)
    return {"executed": False, "approved": False, "issued": False, **result}


def main():
    parser = Parser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=[
            "convert",
            "rollback",
            "preview",
            "draft",
            "resume",
            "review",
            "history",
        ],
    )
    parser.add_argument("input")
    args = parser.parse_args()
    return execute(args.mode, load(args.input))


if __name__ == "__main__":
    run(main)
