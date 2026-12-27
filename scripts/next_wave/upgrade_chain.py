"""Rehearse the three protocol transitions on one isolated, consistent work package."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import guarded
import ops_plugins
import partner
import partner_example
import ref_store
import references
from forecast_io import Parser, ensure, load, run


def demo():
    case = partner_example.example()
    entries = case["current_sources"][0]["ledger"]["entries"]
    for item in case["inventory"][1:]:
        entries.append(
            {
                **entries[0],
                "lot": item["lot"],
                "document": item["document"],
                "ref": item["ref"],
            }
        )
    refs = {
        "projects": case["current_sources"],
        "legacy": [
            {k: row[k] for k in ("space_id", "project_id", "lot", "document")}
            for row in case["inventory"]
        ],
    }
    plugins = ops_plugins.example()
    item = plugins["plugins"][0]
    # The demo declares a read-and-draft plugin with no external side effects.
    item["observed"]["effects"] = list(item["manifest"]["permissions"])
    return refs, case, plugins


def require_denial(action):
    try:
        action()
    except ValueError:
        return
    raise ValueError("old_client_not_rejected")


def plugin_roundtrip(plugins):
    checks = ops_plugins.report(plugins)
    ensure(not checks["executed"] and not checks["blocked"])
    receipts = []
    for row, comparison in zip(plugins["plugins"], checks["rows"], strict=True):
        declaration = {k: row["manifest"][k] for k in guarded.Declaration.model_fields}
        converted = guarded.convert(
            {"plugin": row["plugin"], "declaration": declaration}
        )
        ensure(
            converted["manifest"] == row["manifest"]
            and converted["fingerprint"] == comparison["manifest_fingerprint"]
        )
        require_denial(
            lambda plugin=row["plugin"]: guarded.Manifest.model_validate(plugin)
        )
        receipts.append((converted, row["plugin"]))
    for version, old in reversed(receipts):
        restored = guarded.rollback(version)
        ensure(restored["plugin"] == old and not restored["legacy_callable"])
    return len(receipts)


def exercise(raw, case, plugins):
    fingerprints = [ref_store.seal(x) for x in (raw, case, plugins)]
    phase = "3.40.0"
    completed = []
    details = {}
    blocked = None
    with TemporaryDirectory(prefix="af-protocol-") as folder:
        index = Path(folder) / "index.sqlite"
        data = Path(folder) / "refs.json"
        data.write_text(ref_store.encode(raw))
        active = False
        try:
            proposal = references.plan(raw)
            ensure(not proposal["blocked"])
            details["legacy_rows"] = len(proposal["rows"])
            completed.append(phase)
            phase = "4.0.0"
            pos = ref_store.create(index, data)
            while pos["cursor"] < pos["total"]:
                pos = ref_store.transaction(index, data, "step", size=500)
            ensure(pos["dual_read_match"] and not pos["blocked"])
            active = ref_store.transaction(index, data, "switch")["phase"] == "active"
            ensure(active)

            def read(address):
                return ref_store.transaction(
                    index,
                    data,
                    "read",
                    request={"address": address, "start": 0, "end": 1},
                )

            require_denial(lambda: read(raw["legacy"][0]))
            addresses = {ref_store.encode(row["address"]) for row in proposal["rows"]}
            ensure(len(addresses) == len(proposal["rows"]))
            completed.append(phase)
            phase = "4.49.0"
            exposure = partner.exposure(case)
            ensure(
                exposure["decision"] == "ready" and not exposure["space_inheritance"]
            )
            inventory = {ref_store.encode(row) for row in case["inventory"]}
            ensure(inventory == addresses)
            details["excluded_from_partner"] = len(exposure["exposed"])
            completed.append(phase)
            phase = "5.0.0"
            allowed = case["allowed"]
            ensure(0 < len(allowed) == exposure["explicit_candidates"])
            ensure(partner.audit(case, "partner")["decision"] == "recheck_native")
            # Check every explicit address against the very same active reference index.
            # Use the transaction read on the boundaries and the typed resolver for the rest.
            allowed_keys = {ref_store.encode(x) for x in allowed}
            ensure(len(allowed_keys) == len(allowed) and allowed_keys <= inventory)
            typed = references.catalogue(references.Batch.model_validate(raw).projects)
            for item in allowed:
                address = references.Address.model_validate(item)
                state, actual = references.propose(typed, address)
                ensure(state == "candidate" and actual == address)
            for item in allowed[:1] + allowed[1:][-1:]:
                ensure(not read(item)["access_granted"])
            details["explicit_addresses"] = len(allowed)
            completed.append(phase)
            phase = "5.49.0"
            ensure(not ops_plugins.report(plugins)["blocked"])
            completed.append(phase)
            phase = "6.0.0"
            details["plugins_roundtripped"] = plugin_roundtrip(plugins)
            completed.append(phase)
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
            AttributeError,
            ref_store.Changed,
        ):
            blocked = phase
        finally:
            if active:
                ensure(
                    ref_store.transaction(index, data, "rollback")["phase"]
                    == "rolled_back"
                )
                with closing(
                    sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
                ) as conn:
                    ensure(
                        conn.execute("SELECT phase FROM checkpoint").fetchall()
                        == [("rolled_back",)]
                    )
                    ensure(conn.execute("PRAGMA integrity_check").fetchone() == ("ok",))
                require_denial(
                    lambda: ref_store.transaction(
                        index,
                        data,
                        "read",
                        request={
                            "address": proposal["rows"][0]["address"],
                            "start": 0,
                            "end": 1,
                        },
                    )
                )
        ensure(fingerprints == [ref_store.seal(x) for x in (raw, case, plugins)])
        return {
            "completed": completed,
            "blocked_at": blocked,
            "counts": details,
            "index_rolled_back": active,
            "input_unchanged": True,
            "plugin_executed": False,
            "access_granted": False,
            "native_database_upgraded": False,
            "production_approved": False,
        }


def cli():
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("demo")
    command = commands.add_parser("check")
    for key in ("references", "partner", "plugins"):
        command.add_argument(key)
    args = parser.parse_args()
    try:
        inputs = (
            demo()
            if args.action == "demo"
            else tuple(load(x) for x in (args.references, args.partner, args.plugins))
        )
        result = exercise(*inputs)
    except sqlite3.Error:
        raise ValueError("index_failed") from None
    result["synthetic_example"] = args.action == "demo"
    if result["blocked_at"]:
        print(json.dumps(result, indent=2))
        sys.exit(1)
    return result


if __name__ == "__main__":
    run(cli)
