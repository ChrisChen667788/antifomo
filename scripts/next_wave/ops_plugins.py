"""Compare a legacy plugin inventory against the guarded manifest, without importing plugin code."""

from typing import Literal

from forecast_io import ensure
from guarded import Manifest, Names, Plugin, Record, digest
from pydantic import Field


class Observed(Record):
    required: Names
    optional: Names
    effects: list[
        Literal[
            "evidence.read",
            "draft.create",
            "network.request",
            "contract.write",
            "issue.send",
            "customer.send",
            "other",
        ]
    ] = Field(max_length=10)
    dependencies: Names
    human_confirmation: bool


class Entry(Record):
    plugin: Plugin
    observed: Observed | None
    manifest: dict | None


class Inventory(Record):
    plugins: list[Entry] = Field(min_length=1, max_length=500)


def check(row):
    out = {
        "plugin": row.plugin.model_dump(),
        "status": "block",
        "access_granted": False,
    }
    legacy = row.observed
    if legacy is None:
        return {**out, "issues": ["missing_inventory"]}
    for group in (
        legacy.required + legacy.optional,
        legacy.effects,
        legacy.dependencies,
    ):
        ensure(len(set(group)) == len(group))
    out["observed"] = legacy.model_dump()
    if row.manifest is None:
        return {**out, "issues": ["missing_declaration"]}
    try:
        manifest = Manifest.model_validate(row.manifest)
    except ValueError:
        return {**out, "issues": ["invalid_declaration"]}
    issues = []
    if manifest.model_dump(include=set(Plugin.model_fields)) != row.plugin.model_dump():
        issues.append("identity_changed")
    if set(legacy.required) != set(manifest.required) or set(legacy.optional) != set(
        manifest.optional
    ):
        issues.append("arguments_changed")
    if set(legacy.effects) - set(manifest.permissions):
        issues.append("unsupported_old_effect")
    if set(manifest.permissions) - set(legacy.effects):
        issues.append("rights_added")
    if set(legacy.dependencies) != set(manifest.dependencies):
        issues.append("dependency_changed")
    if not legacy.human_confirmation:
        issues.append("manual_step_required")
    return {
        **out,
        "status": "block" if issues else "manual_review",
        "manifest_fingerprint": digest(manifest.model_dump()),
        "issues": issues,
    }


def report(raw):
    inventory = Inventory.model_validate(raw)
    ensure(
        len({(r.plugin.name.casefold(), r.plugin.version) for r in inventory.plugins})
        == len(inventory.plugins)
    )
    rows = [check(entry) for entry in inventory.plugins]
    return {
        "rows": rows,
        "blocked": sum(r["status"] == "block" for r in rows),
        "executed": False,
    }


def example():
    plugin = {
        "name": "bid-review",
        "version": "1.0.0",
        "runner": "langgraph",
        "task": "qualification",
    }
    common = {
        "required": ["budget"],
        "optional": ["owner"],
        "dependencies": [],
        "human_confirmation": True,
    }
    rights = ["evidence.read", "draft.create"]
    return {
        "plugins": [
            {
                "plugin": plugin,
                "observed": {**common, "effects": [*rights, "issue.send"]},
                "manifest": {
                    **plugin,
                    **common,
                    "permissions": rights,
                    "protocol": "af.tool.2",
                },
            }
        ]
    }
