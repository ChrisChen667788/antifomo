"""Project-bound CRM review. The only external reader opens a sealed, read-only mirror."""

import json
import os
import sqlite3
from contextlib import closing
from copy import deepcopy
from itertools import combinations
from pathlib import Path

import crm
from forecast_io import ensure, fields, invalid

MIRROR = "AF_ENTERPRISE_CRM_MIRROR"
MIRROR_REGION = "AF_ENTERPRISE_CRM_MIRROR_REGION"
# These rows are supplied by the operator. The app never creates or repairs the mirror.
DDL = """CREATE TABLE crm_exports (
    space TEXT, project TEXT, system TEXT, kind TEXT, ref TEXT, payload TEXT NOT NULL,
    PRIMARY KEY(space, project, system, kind, ref)
)"""


def _mirror_row(db, ctx, system, kind, ref):
    rows = db.execute(
        """SELECT payload FROM crm_exports WHERE space=? AND project=?
           AND system=? AND kind=? AND ref=? LIMIT 2""",
        (ctx["space"], ctx["project"], system, kind, ref),
    ).fetchall()
    if not rows and kind == "receipt":
        return {}
    ensure(len(rows) == 1 and isinstance(rows[0][0], str))
    result = json.loads(rows[0][0], object_pairs_hook=fields, parse_constant=invalid)
    ensure(type(result) is dict)
    return result


def _mirror_region(ctx):
    return os.getenv(MIRROR_REGION, "LOCAL") == ctx.get("region", "LOCAL")


def _read(ctx, scope, kind, ref):
    ensure(_mirror_region(ctx))
    path = Path(os.getenv(MIRROR, ""))
    ensure(path.is_absolute() and not path.is_symlink() and path.is_file())
    # Only publish closed/checkpointed snapshots, never a live ledger.
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 512 * 1024)
        system = scope["system"]
        if kind != "profile":
            # A newer mirror can remove its prior grant. Recheck the same snapshot.
            value = _mirror_row(db, ctx, system, "profile", "current")
            profile = crm.Profile(scope=scope, **value)
            ensure("opportunity_lookup" in profile.permissions)
            crm.inspect(profile)
        return _mirror_row(db, ctx, system, kind, ref)


def _keys(cmd, required, optional=()):
    ensure(set(required) <= set(cmd) <= set(required) | set(optional))


def _source(ctx, scope, args, kind, ref):
    if scope["environment"] == "loopback":
        ensure(not args)
        args = _read(ctx, scope, kind, ref)
    ensure(type(args) is dict and "scope" not in args)
    return args


def _inspect(ctx, state, cmd):
    _keys(cmd, ("system", "environment"), ("profile",))
    scope = crm.Scope(
        system=cmd["system"], environment=cmd["environment"], space_id=ctx["space"]
    ).model_dump()
    ensure(scope == state.get("scope", scope))
    args = cmd.get("profile", {})
    ensure(type(args) is dict)
    args = _source(ctx, scope, args, "profile", "current")
    profile = crm.Profile(scope=scope, **args)
    ensure(len(set(profile.permissions)) == len(profile.permissions))
    result = crm.inspect(profile)
    # Keep the schema report, never the source rows (including contact fields).
    state["project"] = ctx["project"]
    state["region"] = ctx.get("region", "LOCAL")
    state["scope"] = scope
    state["profile"] = result
    return result


def _directory(state, cmd):
    _keys(cmd, ("accounts",))
    rows = state.setdefault("accounts", {})
    batch = crm.Directory(scope=state["scope"], **cmd)
    crm.unique(batch.accounts)
    for item in batch.accounts:
        current = item.model_dump()
        key = item.external_id
        old = rows.get(key)
        if old and old != current:
            # A company's identity and payments cannot silently move on a new export.
            for field in ("identifier_scheme", "identifier_value", "branch", "parent"):
                ensure(current[field] == old[field])
            ensure(all(x in current["contracts"] for x in old["contracts"]))
            current["aliases"] = list(
                dict.fromkeys([*old["aliases"], old["name"], *item.aliases])
            )
            current["aliases"] = [a for a in current["aliases"] if a != current["name"]]
            ensure(current == old or item.external_revision > old["external_revision"])
        rows[key] = current
    ensure(len(rows) <= 500)
    mapped = crm.mapping(
        crm.Directory(scope=state["scope"], accounts=[rows[k] for k in sorted(rows)])
    )
    state["directory"] = mapped
    # A changed company identity or changed canonical owner invalidates any old review.
    state["owners"] = {
        k: v for k, v in state.get("owners", {}).items() if k in mapped["masters"]
    }
    state["bindings"] = {
        k: v for k, v in state.get("bindings", {}).items() if k in state["owners"]
    }
    for proposal in state.get("proposals", {}).values():
        key = _account(state, proposal["input"]["baseline"]["account_ref"])
        if proposal["state"] != "quarantined" and proposal[
            "directory_id"
        ] != crm.digest(mapped["masters"][key]):
            proposal["state"] = "stale"
            proposal["confirmation"] = None
    return mapped


def _account(state, ref):
    for key, links in state["directory"]["masters"].items():
        if any(link["external_id"] == ref for link in links):
            return key
    raise ValueError("unknown_account")


def _pending(state):
    done = {
        (d["accounts"][0], d["accounts"][1], *d["revisions"])
        for d in state.get("decisions", [])
    }
    for group in state.get("directory", {}).get("possible_duplicates", []):
        for a, b in combinations(group, 2):
            if (
                a,
                b,
                state["accounts"][a]["external_revision"],
                state["accounts"][b]["external_revision"],
            ) not in done:
                return a, b
    return None


def _dedupe(ctx, state, cmd):
    _keys(cmd, ("a", "b", "decision"))
    a, b = sorted((cmd["a"], cmd["b"]))
    ensure(a != b and cmd["decision"] in ("independent", "request_merge"))
    mapping = state["directory"]
    ensure(all(k in mapping["masters"] for k in (a, b)))
    if cmd["decision"] == "request_merge":
        ensure(
            any(a in group and b in group for group in mapping["possible_duplicates"])
        )
    # No consolidation until the next upstream map explicitly records the merge.
    item = {
        "accounts": [a, b],
        "decision": cmd["decision"],
        "revisions": [state["accounts"][k]["external_revision"] for k in (a, b)],
        "actor": ctx["actor"],
        "at": ctx["now"],
    }
    state.setdefault("decisions", []).append(item)
    return item


def _pull(ctx, state, cmd):
    scope = state["scope"]
    sync = state.get("sync", {})
    _keys(cmd, ("cursor",), ("after", "changes", "issued"))
    cursor = cmd["cursor"]
    ensure(isinstance(cursor, str) and 0 < len(cursor) <= 120)
    args = _source(
        ctx,
        scope,
        cmd
        if scope["environment"] == "sandbox"
        else {k: v for k, v in cmd.items() if k != "cursor"},
        "page",
        cursor,
    )
    _keys(args, ("cursor", "after", "changes"), ("issued",))
    ensure(args["cursor"] == cursor)
    page = crm.Page(scope=scope, **{k: args[k] for k in ("cursor", "after", "changes")})
    issued = args.get("issued", {})
    fingerprint = crm.digest([page.model_dump(), issued])
    seen = state.setdefault("pages", {})
    ensure(cursor not in seen or seen[cursor] == fingerprint)
    for row in page.changes:
        ensure(row.account_ref in state["accounts"])
    refs = {row.external_id for row in page.changes}
    refs.update(x["external_id"] for x in sync.get("latest", []))
    ensure(type(issued) is dict and set(issued) <= refs)
    result = crm.pull(
        crm.Pull(scope=scope, page=page, state=sync or None, issued=issued)
    )
    seen[cursor] = fingerprint
    state["sync"] = result.pop("state")
    for row in page.changes:
        if result["status"] != "replay":
            proposal = state.get("proposals", {}).get(row.external_id)
            if proposal and proposal["external_revision"] != row.external_revision:
                proposal["confirmation"] = None
                proposal["state"] = "quarantined" if row.action == "delete" else "stale"
    return {"cursor": state["sync"]["cursor"], **result}


def _binding(ctx, key, pair):
    """Bind both assignments to current membership grants without exporting tickets."""
    if not pair or not set(pair.values()) <= set(ctx["editors"]):
        return None
    if "_tickets" in ctx:
        tickets = ctx["_tickets"]
        if not isinstance(tickets, dict) or any(
            not isinstance(tickets.get(uid), str) or not tickets[uid]
            for uid in pair.values()
        ):
            return None
        stamps = {role: tickets[uid] for role, uid in pair.items()}
    else:
        # Pure offline fixtures have no identity provider. Never accept partial grants.
        stamps = None
    return crm.digest(
        [
            "crm.assignment.1",
            ctx.get("region", "LOCAL"),
            ctx["space"],
            ctx["project"],
            key,
            pair,
            stamps,
        ]
    )


def _owners(ctx, state, cmd):
    _keys(cmd, ("account_ref", "local", "remote"))
    key = _account(state, cmd["account_ref"])
    pair = crm.Pair(local=cmd["local"], remote=cmd["remote"]).model_dump()
    ensure(
        ctx["actor"] in ctx["admins"]
        and len(set(pair.values())) == 2
        and set(pair.values()) <= set(ctx["editors"])
    )
    binding = _binding(ctx, key, pair)
    ensure(binding)
    if state.get("bindings", {}).get(key) != binding:
        for row in state.get("proposals", {}).values():
            if (
                row["state"] != "quarantined"
                and _account(state, row["input"]["baseline"]["account_ref"]) == key
            ):
                row.update(state="stale", confirmation=None)
    state.setdefault("owners", {})[key] = pair
    state.setdefault("bindings", {})[key] = binding
    return {"account_ref": key, **pair}


def _proposal(ctx, state, cmd, confirm=False):
    if confirm:
        _keys(cmd, ("external_id", "confirmation"))
        row = state["proposals"][cmd["external_id"]]
        ensure(
            row["state"] == "preview"
            and row["confirmation"] == cmd["confirmation"]
            and row["author"] != ctx["actor"]
        )
        raw = row["input"]
    else:
        _keys(
            cmd, ("baseline", "local", "remote", "local_revision", "external_revision")
        )
        raw = cmd
    ref = raw["baseline"]["account_ref"]
    key = _account(state, ref)
    owners = state["owners"][key]
    binding = _binding(ctx, key, owners)
    ensure(
        ctx["actor"] in owners.values()
        and binding
        and binding == state.get("bindings", {}).get(key)
    )
    if confirm:
        ensure(row.get("binding") == binding)
    proposal = crm.Proposal(scope=state["scope"], owners={ref: owners}, **raw)
    ident = proposal.baseline.external_id
    live = next((x for x in state["sync"]["latest"] if x["external_id"] == ident), None)
    ensure(
        live
        and live["action"] == "upsert"
        and live["account_ref"] == ref
        and live["lot_id"] == proposal.baseline.lot_id
        and live["external_revision"] == proposal.external_revision
    )
    result = crm.propose(proposal)
    directory_id = crm.digest(state["directory"]["masters"][key])
    submitted_rev = row["submitted_rev"] if confirm else ctx["rev"]
    stamp = crm.digest(
        [
            ctx["project"],
            key,
            binding,
            directory_id,
            submitted_rev,
            proposal.model_dump(),
        ]
    )
    records = state.setdefault("proposals", {})
    if confirm:
        ensure(result["state"] == "preview" and stamp == cmd["confirmation"])
        row.update(state="reviewed", reviewer=ctx["actor"], reviewed_at=ctx["now"])
    else:
        previous = records.get(ident)
        if previous:
            ensure(previous["input"]["local_revision"] <= proposal.local_revision)
            if previous["input"]["local_revision"] == proposal.local_revision:
                ensure(previous["input"]["local"] == raw["local"])
            if previous["external_revision"] == proposal.external_revision:
                ensure(previous["input"]["remote"] == raw["remote"])
                if previous["state"] != "stale":
                    ensure(
                        previous["input"]["local_revision"] < proposal.local_revision
                    )
            state.setdefault("review_history", []).append(
                {
                    k: v
                    for k, v in previous.items()
                    if k not in ("input", "diffs", "confirmation")
                }
                | {"external_id": ident, "digest": crm.digest(previous["input"])}
            )
        records[ident] = {
            "binding": binding,
            "directory_id": directory_id,
            "submitted_rev": submitted_rev,
            **result,
            "input": raw,
            "external_revision": proposal.external_revision,
            "confirmation": stamp if result["confirmation"] else None,
            "author": ctx["actor"],
            "at": ctx["now"],
        }
    return {"external_id": ident, **records[ident]}


def _receipts(ctx, state, cmd, lookup):
    scope = state["scope"]
    receipts = state.setdefault("receipts", {})
    if not lookup:
        _keys(cmd, ("request",), ("receipt_id",))
        ticket = crm.Request.model_validate(cmd["request"])
        ensure(ticket.request_id not in receipts)
        if "receipt_id" in cmd:
            ensure(
                isinstance(cmd["receipt_id"], str)
                and 0 < len(cmd["receipt_id"].strip()) <= 1700
            )
        result = crm.retry(crm.Lookup(scope=scope, **cmd))
        receipts[ticket.request_id] = {
            **cmd,
            **result,
            "actor": ctx["actor"],
            "at": ctx["now"],
        }
        return result
    _keys(cmd, ("request_id",), ("receipt",))
    key = cmd["request_id"]
    previous = receipts[key]
    ensure(previous["action"] not in ("settled", "reapprove_new_revision"))
    record = _source(ctx, scope, cmd.get("receipt", {}), "receipt", key)
    result = crm.retry(
        crm.Lookup(
            scope=scope,
            request=previous["request"],
            receipt_id=previous.get("receipt_id"),
            lookup=record,
            lookup_scope=scope,
        )
    )
    if scope["environment"] == "sandbox" and result["action"] in (
        "settled",
        "reapprove_new_revision",
    ):
        result["action"] = "unverified_file"
    result["verified_at"] = ctx["now"]
    result["checked_by"] = ctx["actor"]
    if result["action"] in ("settled", "reapprove_new_revision"):
        result["receipt_id"] = record["receipt_id"]
    previous.update(result)
    return result


def _dispatch(ctx, state, cmd):
    ensure(type(cmd) is dict)
    action = cmd.pop("action")
    ensure(ctx["actor"] in ctx["editors"])
    if state:
        ensure(
            state["project"] == ctx["project"]
            and state["scope"]["space_id"] == ctx["space"]
            and state.get("region", "LOCAL") == ctx.get("region", "LOCAL")
        )
    if action == "inspect":
        return _inspect(ctx, state, cmd)
    required = (
        "account_lookup"
        if action in ("map", "owners", "dedupe")
        else "opportunity_lookup"
    )
    ensure(required in state["profile"]["permissions"])
    if action == "map":
        return _directory(state, cmd)
    if action == "dedupe":
        return _dedupe(ctx, state, cmd)
    if action == "pull":
        return _pull(ctx, state, cmd)
    if action == "owners":
        return _owners(ctx, state, cmd)
    if action in ("confirm", "propose"):
        return _proposal(ctx, state, cmd, action == "confirm")
    if action in ("lost", "lookup"):
        return _receipts(ctx, state, cmd, action == "lookup")
    if action == "balance":
        _keys(cmd, ("local", "remote"))
        result = crm.balance(crm.Pipeline(scope=state["scope"], **cmd))
        state["balance"] = {**result, "snapshot": crm.digest(cmd), "at": ctx["now"]}
        return state["balance"]
    raise ValueError("unsupported_action")


def run(ctx, state, cmd):
    working = deepcopy(state)
    try:
        data = _dispatch(ctx, working, deepcopy(cmd))
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        OSError,
        OverflowError,
        RecursionError,
        sqlite3.Error,
    ):
        # Never propagate sample values, local paths or provider messages.
        raise ValueError("crm_review_invalid") from None
    state.update(working)
    return {**deepcopy(data), "external_write": False}


def _directory_example():
    common = {
        "identifier_scheme": "demo",
        "identifier_value": "legal-A",
        "branch": False,
        "external_revision": 1,
    }
    return [
        {
            **common,
            "external_id": "org-A",
            "name": "演练 · 北港制造",
            "aliases": ["北港机械"],
            "contracts": [{"id": "C10", "paid": "4200", "currency": "CNY"}],
        },
        {
            **common,
            "external_id": "org-B",
            "name": "演练 · 北港制造旧档",
            "contracts": [{"id": "C20", "paid": "780", "currency": "CNY"}],
        },
        {
            **common,
            "external_id": "org-C",
            "identifier_value": "legal-C",
            "name": "演练 · 北港设备",
            "parent": "org-A",
            "contracts": [{"id": "C30", "paid": "320", "currency": "USD"}],
        },
    ]


def examples(ctx, state):
    """Return file shapes and actor-appropriate next steps. No network or mirror I/O."""
    items = []

    def add(label, action, **values):
        items.append({"label": label, "cmd": {"action": action, **values}})

    scope = state.get("scope")
    if not scope or scope["environment"] == "sandbox":
        add(
            "预检演练样本",
            "inspect",
            system=scope["system"] if scope else "fixture",
            environment="sandbox",
            profile={
                "permissions": ["account_lookup", "opportunity_lookup"],
                "object_type": "opportunity",
                "expected": {
                    "owner": "text",
                    "amount": "number",
                    "stage": "text",
                    "close_date": "text",
                },
                "samples": [
                    {
                        "external_id": "D1",
                        "external_revision": 1,
                        "object_type": "opportunity",
                        "updated_at": "2026-12-01T00:00:00Z",
                        "owner": ["示例甲", "示例乙"],
                        "stage": "需求",
                        "amount": "3500",
                    }
                ],
            },
        )
    if (
        _mirror_region(ctx)
        and os.getenv(MIRROR)
        and (not scope or scope["environment"] == "loopback")
    ):
        add(
            "核对只读镜像",
            "inspect",
            system=scope["system"] if scope else "fixture",
            environment="loopback",
        )
    if not scope:
        return items
    manual = scope["environment"] == "sandbox"
    accounts = state.get("accounts", {})
    if "account_lookup" in state["profile"]["permissions"]:
        add(
            "登记客户与合同",
            "map",
            accounts=_directory_example()
            if not accounts
            else [next(iter(accounts.values()))],
        )
    key = next(iter(state.get("directory", {}).get("masters", {})), "org-A")
    group = _pending(state)
    if group and "account_lookup" in state["profile"]["permissions"]:
        add(
            "核对疑似重复客户", "dedupe", a=group[0], b=group[1], decision="independent"
        )
    if (
        accounts
        and len(set(ctx["editors"])) > 1
        and ctx["actor"] in ctx["admins"]
        and "account_lookup" in state["profile"]["permissions"]
    ):
        pair = state.get("owners", {}).get(
            key,
            {
                "local": ctx["actor"],
                "remote": next(a for a in ctx["editors"] if a != ctx["actor"]),
            },
        )
        add("分配双边责任人", "owners", account_ref=key, **pair)
    if "opportunity_lookup" not in state["profile"]["permissions"]:
        return items
    sync = state.get("sync", {})
    cursor = sync.get("cursor", "start")
    latest = sync.get("latest", [])
    active = [item for item in latest if item["action"] == "upsert"]
    waiting = state.get("proposals", {})
    live = next(
        (
            item
            for item in active
            if waiting.get(item["external_id"], {}).get("state") == "preview"
            and ctx["actor"] != waiting[item["external_id"]]["author"]
            and ctx["actor"]
            in state.get("owners", {})
            .get(_account(state, item["account_ref"]), {})
            .values()
        ),
        active[0] if active else None,
    )
    if accounts:
        if manual:
            initial = {
                "action": "upsert",
                "external_id": "D1",
                "account_ref": key,
                "lot_id": "A",
                "external_revision": 1,
            }
            if live:
                change = {k: live[k] for k in initial}
                change["external_revision"] += 1
            else:
                change = {**initial, "external_id": "D" + str(len(latest) + 1)}
                while any(x["external_id"] == change["external_id"] for x in latest):
                    change["external_id"] += "X"
            after = "p" + str(len(sync.get("seen", {})) + 2)
            while after in sync.get("seen", {}) or after == cursor:
                after += "X"
            add(
                "导入下一页商机",
                "pull",
                cursor=cursor,
                after=after,
                changes=[change],
                issued={}
                if live
                else {change["external_id"]: ["proof-" + change["external_id"]]},
            )
            if live:
                add(
                    "隔离外部删除",
                    "pull",
                    cursor=cursor,
                    after=after,
                    changes=[{**change, "action": "delete"}],
                )
        else:
            add("读取下一页镜像", "pull", cursor=cursor)
    deal = {
        "external_id": "D1",
        "account_ref": key,
        "lot_id": "A",
        "stage": "评审",
        "currency": "CNY",
        "amount": "3500",
    }
    if live:
        deal.update({k: live[k] for k in ("external_id", "account_ref", "lot_id")})
        assigned = _account(state, live["account_ref"])
        owners = state.get("owners", {}).get(assigned, {})
        binding = _binding(ctx, assigned, owners)
        if (
            ctx["actor"] in owners.values()
            and binding
            and binding == state.get("bindings", {}).get(assigned)
        ):
            row = state.get("proposals", {}).get(live["external_id"])
            if (
                row
                and row["state"] == "preview"
                and ctx["actor"] != row["author"]
                and row.get("binding") == binding
            ):
                add(
                    "复核指定版本",
                    "confirm",
                    external_id=live["external_id"],
                    confirmation=row["confirmation"],
                )
            if not row:
                add(
                    "比较两端变更",
                    "propose",
                    baseline=deal,
                    local={**deal, "amount": "4200"},
                    remote={**deal, "stage": "报价"},
                    external_revision=live["external_revision"],
                    local_revision=1,
                )
            else:
                add(
                    "重新比较两端",
                    "propose",
                    **{
                        **row["input"],
                        "external_revision": live["external_revision"],
                        "local_revision": row["input"]["local_revision"] + 1,
                    },
                )
    add(
        "分阶段核对管道",
        "balance",
        local=[deal],
        remote=[
            {**deal, "amount": "3300"},
            {
                **deal,
                "external_id": "remote-only"
                if deal["external_id"] != "remote-only"
                else "extra",
            },
        ],
    )
    receipts = state.get("receipts", {})
    add(
        "登记丢失回执",
        "lost",
        request={
            "space_id": ctx["space"],
            "request_id": "trace-" + str(ctx["rev"] + 1),
            "external_id": "case-1",
            "field": "case_status",
            "expected_revision": "1",
            "value": "waiting",
        },
    )
    waiting = next(
        (
            k
            for k, row in receipts.items()
            if row["action"] not in ("settled", "reapprove_new_revision")
        ),
        None,
    )
    if waiting:
        add(
            "查询原回执",
            "lookup",
            request_id=waiting,
            **({"receipt": {}} if manual else {}),
        )
    return items
