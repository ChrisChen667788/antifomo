"""Read one owner view from an explicitly selected local team API. Never writes."""

import getpass
import io
import json
import re
import sys
import warnings
import zipfile
import zlib
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from types import SimpleNamespace

from forecast_io import Parser, ensure, fields, identifier, instant, invalid, load, run
from forecast_review import checkpoint, report
from forecast_silence import silence
from handoff_audit import Contacts

LIMIT = 12 * 1024 * 1024
ZIP_LIMIT = 32 * 1024 * 1024
ROOT = "/api/commercial"
KIND = "portfolio_checkpoint"


def local_reader(port, token):
    ensure(
        type(port) is int
        and 1 <= port <= 65535
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
    )

    def get(path):
        ensure(re.fullmatch(r"/api/[a-zA-Z0-9/?=&_-]+", path))
        client = HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            client.request(
                "GET",
                path,
                headers={
                    "Authorization": "Bearer " + token,
                    "Cache-Control": "no-store",
                },
            )
            reply = client.getresponse()
            ensure(reply.status == 200)
            limit = ZIP_LIMIT if path.endswith("/pilot/archive") else LIMIT
            data = reply.read(limit + 1)
            ensure(len(data) <= limit)
            return SimpleNamespace(
                status_code=reply.status, headers=reply.headers, content=data
            )
        except HTTPException:
            raise ValueError("invalid_response") from None
        finally:
            client.close()

    return get


def decode(data):
    ensure(0 < len(data) <= LIMIT)
    return json.loads(
        data.decode("utf8"), object_pairs_hook=fields, parse_constant=invalid
    )


def read(get, path):
    response = get(path)
    ensure(response.status_code == 200)
    return decode(response.content)


def identity(get, actor, space):
    data = read(get, "/api/me")
    matches = [m["role"] for m in data["spaces"] if m["space_id"] == space]
    ensure(data["user_id"] == actor and matches == ["owner"])
    return actor, data["persona"]


def assignments(get, space, rows):
    by_id = {identifier(row["opportunity_id"]): row for row in rows}
    ensure(len(rows) == len(by_id) <= 10000)
    result = {}
    path = f"{ROOT}/opportunities?space_id={space}&limit=200"
    while True:
        page = read(get, path)
        ensure(isinstance(page, list) and len(page) <= 200)
        for item in page:
            key = identifier(item["id"])
            ensure(key in by_id and key not in result and item["space_id"] == space)
            row = by_id[key]
            ensure(
                type(item["revision"]) is int
                and item["revision"] > 0
                and row["revision"] == item["revision"]
                and row["stage"] == item["stage"]
            )
            result[key] = {
                "owner_id": identifier(item["owner_id"]),
                "account_id": identifier(item["account_id"]),
                "revision": item["revision"],
            }
        if len(page) < 200:
            break
        path = f"{ROOT}/opportunities?space_id={space}&limit=200&after={identifier(page[-1]['id'])}"
    ensure(result.keys() == by_id.keys())
    return result


def select_views(response, space, actor, wanted):
    ensure(response.status_code == 200 and len(response.content) <= ZIP_LIMIT)
    try:
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = archive.namelist()
            ensure(len(names) == len(set(names)) <= 20000)

            def take(name):
                info = archive.getinfo(name)
                ensure(
                    0 < info.file_size <= LIMIT
                    and not (info.flag_bits & 1)
                    and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                )
                with archive.open(info) as stream:
                    raw = stream.read(LIMIT + 1)
                ensure(len(raw) == info.file_size)
                return raw

            manifest = decode(take("manifest.json"))
            known = manifest.pop("digest")
            body = json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
            ensure(
                known
                == response.headers["X-Content-Digest"]
                == sha256(body).hexdigest()
            )
            ensure(
                manifest["format"] == "antifomo-workspace-archive-v1"
                and manifest["space_id"] == space
                and manifest["members"][actor]["role"] == "owner"
            )
            selected = {}
            for item in manifest["objects"]:
                if item["kind"] != KIND or item["id"] not in wanted:
                    continue
                key = item["id"]
                fingerprint = item["views"][actor]
                ensure(
                    key not in selected and re.fullmatch("[a-f0-9]{64}", fingerprint)
                )
                blob = take("blobs/" + fingerprint)
                ensure(
                    len(blob) == manifest["blobs"][fingerprint]
                    and sha256(blob).hexdigest() == fingerprint
                )
                entry = decode(blob)
                ensure(
                    entry["id"] == key
                    and entry["space_id"] == space
                    and entry["kind"] == KIND
                )
                selected[key] = entry
            ensure(selected.keys() == wanted)
            return selected
    except (zipfile.BadZipFile, NotImplementedError, zlib.error, EOFError):
        raise ValueError("archive_invalid") from None


def binding(actor, space, view):
    as_at, _ = checkpoint(view, space)
    ensure(as_at <= datetime.now(UTC))
    body = json.dumps(
        view, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    ).encode()
    return {
        "actor_id": actor,
        "space_id": space,
        "opening": view["id"],
        "cutoff": view["data"]["as_at"],
        "view_digest": sha256(body).hexdigest(),
    }


def inspect(
    get,
    *,
    space,
    actor,
    prepare=False,
    pin=None,
    baseline=None,
    ledger=None,
    opening=None,
    closing=None,
    cutoff=None,
    reasons=None,
    thresholds=None,
):
    identifier(space)
    identifier(actor)
    root = f"{ROOT}/spaces/{space}"
    pipeline_path = root + "/portfolio/pipeline"
    if baseline is not None:
        ensure(
            opening is None
            and cutoff is None
            and baseline["actor_id"] == actor
            and baseline["space_id"] == space
        )
        opening, cutoff = baseline["opening"], baseline["cutoff"]
    forecast = any(v is not None for v in (opening, closing, cutoff, reasons))
    if forecast:
        ensure(
            identifier(opening) != identifier(closing)
            and instant(cutoff) <= datetime.now(UTC)
        )
    ensure(not prepare or (not forecast and ledger is None and thresholds is None))
    if pin is not None:
        identifier(pin)
        ensure(not forecast and not prepare and ledger is None and thresholds is None)
    principal = identity(get, actor, space)
    captured = datetime.now(UTC)
    pipeline = read(get, pipeline_path)
    scope = assignments(get, space, pipeline["items"])
    bind = {"actor_id": actor, "space_id": space, "projects": scope}
    result = {"read_only": True, "captured_at": captured.isoformat()}
    if pin is not None:
        ensure(pin in {s["id"] for s in pipeline["checkpoints"]})

        def selected():
            return select_views(get(root + "/pilot/archive"), space, actor, {pin})[pin]

        view = selected()
        ensure(set(view["data"]["states"]) <= scope.keys())
        result = binding(actor, space, view)
        ensure(selected() == view)
    elif prepare:
        result.update(
            {
                "ledger": {**bind, "rows": [], "plans": []},
                "checkpoints": pipeline["checkpoints"],
            }
        )
    else:
        if ledger is None:
            ledger = {**bind, "rows": [], "plans": []}
        if set(ledger) == {"ledger", "checkpoints", "read_only", "captured_at"}:
            ledger = ledger["ledger"]
        ensure(
            set(ledger) == set(bind) | {"rows", "plans"}
            and all(
                type(project["revision"]) is int
                for project in ledger["projects"].values()
            )
            and all(ledger[k] == v for k, v in bind.items())
        )
        contacts = {k: ledger[k] for k in ("space_id", "rows", "plans")}
        book = Contacts.model_validate(contacts)
        for c in book.rows + book.plans:
            ensure(
                str(c.opportunity_id) in scope
                and str(c.customer_id) == scope[str(c.opportunity_id)]["account_id"]
            )
        if scope:
            result["silence"] = silence(
                pipeline,
                contacts,
                space=space,
                projects=list(scope),
                captured_at=captured.isoformat(),
                thresholds=thresholds,
            )
            for row in result["silence"]["items"]:
                row["opportunity_id"] = pipeline["items"][row["source_row"] - 1][
                    "opportunity_id"
                ]
        else:
            result["silence"] = {"items": [], "counts": {}, "ignored": {}}
        if forecast:
            wanted = {opening, closing}
            ensure(wanted <= {s["id"] for s in pipeline["checkpoints"]})

            def views():
                return select_views(get(root + "/pilot/archive"), space, actor, wanted)

            snapshots = views()
            if baseline is not None:
                ensure(baseline == binding(actor, space, snapshots[opening]))
            ensure(
                all(
                    set(v["data"]["states"]) <= scope.keys() for v in snapshots.values()
                )
            )
            ensure(instant(snapshots[closing]["data"]["as_at"]) <= captured)
            result["forecast"] = report(
                snapshots[opening],
                snapshots[closing],
                space=space,
                baseline=opening,
                cutoff=cutoff,
                reasons=reasons,
            )
            ensure(views() == snapshots)
    # Recheck assignment and scope after analysis; never emit a partial result.
    ensure(assignments(get, space, pipeline["items"]) == scope)
    ensure(read(get, pipeline_path) == pipeline)
    ensure(identity(get, actor, space) == principal)
    return result


def credential():
    ensure(sys.stdin.isatty())
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass("本机商业工作区令牌（不会回显） ")
        except (EOFError, getpass.GetPassWarning):
            raise ValueError("tty_required") from None


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument("--port", required=True, type=int)
    for field in (
        "space",
        "actor",
        "contacts",
        "pin",
        "baseline",
        "opening",
        "closing",
        "cutoff",
        "reasons",
        "thresholds",
    ):
        p.add_argument("--" + field, required=field in ("space", "actor"))
    p.add_argument("--prepare", action="store_true")
    options = vars(p.parse_args())
    port = options.pop("port")
    for field in ("contacts", "reasons", "thresholds", "baseline"):
        value = options.pop(field)
        if value:
            options["ledger" if field == "contacts" else field] = load(value)
    return inspect(local_reader(port, credential()), **options)


if __name__ == "__main__":
    run(main)
