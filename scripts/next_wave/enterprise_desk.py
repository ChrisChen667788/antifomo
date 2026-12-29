"""Project review desk. Source projections and comments convey no signing authority."""

from guarded import digest

FIELDS = {"review", "next"}
DEFAULT = {"review": "", "next": ""}


def require(condition):
    if not condition:
        raise ValueError("review_invalid")


def _project(ctx):
    """Never pass entire neighbouring work records, attachments or access stamps."""
    related = ctx["_related"]
    crm = related.get("crm", {})
    commerce = related.get("commerce", {})
    directory = crm.get("directory", {})
    source = ctx["_source"]
    rows, accounts, prices, events = [], [], [], []
    scope = [ctx["region"], ctx["space"], ctx["project"]]

    def add(kind, label, title, owner, risk, text, version):
        key = digest([*scope, kind, label])
        row = {
            "id": key,
            "basis": digest([key, version]),
            "kind": kind,
            "title": title,
            "owner": owner if owner in ctx["editors"] else None,
            "risk": risk,
            "text": text,
        }
        rows.append(row)
        return key

    add(
        "project",
        "",
        source["title"],
        None,
        "missing_action" if not source["next_action"].strip() else "",
        source["next_action"],
        source,
    )
    for label, doc in sorted(related.get("ops", {}).get("documents", {}).items()):
        add(
            "source",
            label,
            label,
            None,
            "review",
            doc["source"],
            [doc["source_hash"], doc["attachment_hash"]],
        )

    duplicate = {x for group in directory.get("possible_duplicates", []) for x in group}
    for master, links in sorted(directory.get("masters", {}).items()):
        owner = crm.get("owners", {}).get(master, {}).get("local")
        for link in links:
            code = link["external_id"]
            risk = (
                "duplicate"
                if master in duplicate
                else ("" if owner in ctx["editors"] else "unassigned")
            )
            key = add(
                "customer",
                code,
                link["aliases"][0],
                owner,
                risk,
                " · ".join(link["aliases"]),
                [master, link, owner, risk],
            )
            accounts.append(
                {
                    "id": key,
                    "code": code,
                    "parent": link["parent"],
                    "master": master,
                    "contracts": link["contracts"],
                }
            )

    # Keep completed reviews with their actual quote revision. Never infer approval
    # by counting comments or by copying the latest commercial status to old rows.
    current = {
        q["draft"]["contract"]: q["quote_id"] for q in commerce.get("quotes", [])
    }
    for quote in commerce.get("quotes", []):
        draft = quote["draft"]
        contract, number = draft["contract"], quote["quote_id"]
        for check in quote["checks"]:
            if check.get("decision"):
                events.append(
                    {
                        "clause": f"{contract} / {number} / {check['item'] or '*'}",
                        "origin": "commerce",
                        "message": check["reason"],
                        "decision": check["decision"],
                        "actor": check["actor"],
                        "at": check["at"],
                    }
                )
        if current[contract] != number:
            continue
        pending = [c for c in quote["checks"] if not c.get("decision")]
        risk = (
            "returned"
            if any(c.get("decision") == "return" for c in quote["checks"])
            else "policy"
            if quote["policy"] != len(commerce.get("policies", []))
            else "pending"
            if pending
            else ""
        )
        key = add(
            "quote",
            contract,
            f"{contract} / {number}",
            pending[0]["owner"] if pending else quote["finance"],
            risk,
            " · ".join(draft["promises"]),
            [quote, risk],
        )
        prices.append(
            {
                "id": key,
                "contract": contract,
                "version": number,
                "currency": draft["currency"],
                "terms": draft["terms_days"],
                "amount": sum(x["quantity"] * x["unit_minor"] for x in draft["lines"]),
                "pending": len(pending),
            }
        )
    return rows, accounts, prices, events


def _timeline(events, editors):
    clauses = {}
    for event in sorted(events, key=lambda x: x["at"], reverse=True):
        bucket = clauses.setdefault(event["clause"], {})
        signature = (event["origin"], event["decision"], event["message"])
        group = bucket.setdefault(
            signature,
            {
                "origin": event["origin"],
                "decision": event["decision"],
                "message": event["message"],
                "entries": [],
            },
        )
        group["entries"].append(
            {
                "actor": event["actor"] if event["actor"] in editors else None,
                "at": event["at"],
            }
        )
    return [
        {
            "clause": key,
            "groups": list(bucket.values()),
            "split": len({g["decision"] for g in bucket.values()}) > 1,
        }
        for key, bucket in clauses.items()
    ]


def visible(ctx, state):
    rows, accounts, prices, events = _project(ctx)
    stamp = digest(
        [
            ctx["region"],
            ctx["space"],
            ctx["project"],
            ctx["actor"],
            ctx["_tickets"][ctx["actor"]],
        ]
    )
    for row in rows:
        saved = state.get("reviews", {}).get(row["id"])
        current = saved if saved and saved["basis"] == row["basis"] else None
        row["stale"] = bool(saved and not current)
        row["fields"] = current["values"].copy() if current else DEFAULT.copy()
        row["changed"] = current["at"] if current else None
        row["pending"] = not all(v.strip() for v in row["fields"].values())
        if current and current["actor"] in ctx["editors"]:
            row["editor"] = current["actor"]
    return {
        "scope": stamp,
        "rows": rows,
        "accounts": accounts,
        "prices": prices,
        "timeline": _timeline(events + state.get("opinions", []), ctx["editors"]),
    }


def examples(ctx, state):
    # Review fields are edited directly. Do not seed fake records on live projects.
    return []


def _text(value, limit, required=False):
    require(
        isinstance(value, str)
        and len(value) <= limit
        and (not required or value.strip())
        and all(c.isprintable() or c in "\n\t" for c in value)
    )
    return value


def run(ctx, state, cmd):
    require(ctx["actor"] in ctx["editors"] and not ctx.get("readonly"))
    if cmd.get("action") == "add_opinion":
        require(set(cmd) == {"action", "clause", "message", "decision"})
        clause = _text(cmd["clause"], 120, True).strip()
        require(clause.isprintable() and len(state.get("opinions", [])) < 500)
        require(cmd["decision"] in ("clarify", "retain", "return"))
        entry = {
            "clause": clause,
            "decision": cmd["decision"],
            "message": _text(cmd["message"], 600, True).strip(),
            "origin": "desk",
            "actor": ctx["actor"],
            "at": ctx["now"],
        }
        state.setdefault("opinions", []).append(entry)
        return {"kind": "opinion", "review_only": True}
    require(
        set(cmd) == {"action", "id", "basis", "before", "changes"}
        and cmd["action"] == "save_review"
    )
    rows = _project(ctx)[0]
    row = next((r for r in rows if r["id"] == cmd["id"]), None)
    require(row and row["basis"] == cmd["basis"])
    updates, before = cmd["changes"], cmd["before"]
    require(
        isinstance(updates, dict)
        and isinstance(before, dict)
        and set(before) == set(updates)
        and set(updates)
        and set(updates) <= FIELDS
    )
    saved = state.get("reviews", {}).get(row["id"])
    values = (
        saved["values"] if saved and saved["basis"] == row["basis"] else DEFAULT
    ).copy()
    for k, v in updates.items():
        # Comparing every touched field prevents blind overwrite even after a reload.
        require(before[k] == values[k])
        values[k] = _text(v, 1200)
    require(any(values[k] != before[k] for k in updates))
    state.setdefault("reviews", {})[row["id"]] = {
        "basis": row["basis"],
        "values": values,
        "actor": ctx["actor"],
        "at": ctx["now"],
    }
    return {"kind": "review", "id": row["id"], "review_only": True}
