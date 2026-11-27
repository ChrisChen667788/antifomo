"""Restore a portable commercial archive into a NEW, read-only local workspace reader.

export: authenticate against the existing API (bearer token in AF_ARCHIVE_TOKEN).
restore: create a new SQLite catalog and one offline reader credential per original member.
list / show / attachment: authorized readback. serve: serve the same views on loopback.
"""

import argparse
import json
import os
import secrets
import shutil
import sqlite3
from collections import Counter
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID
from zipfile import ZipFile

FORMAT = "antifomo-workspace-archive-v1"
MAX_BYTES = 512 * 1024 * 1024
CATALOG = "workspace.sqlite"


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def sha(body):
    return sha256(body).hexdigest()


def verify(z):
    names = z.namelist()
    if (
        len(names) != len(set(names))
        or sum(i.file_size for i in z.infolist()) > MAX_BYTES
    ):
        raise ValueError(
            "Duplicate archive entry or archive exceeds unpacked size limit"
        )
    manifest = json.loads(z.read("manifest.json"))
    expected_digest = manifest.pop("digest")
    if manifest.get("format") != FORMAT or sha(canonical(manifest)) != expected_digest:
        raise ValueError("Archive format or manifest checksum is invalid")
    manifest["digest"] = expected_digest
    if set(names) != {"manifest.json"} | {"blobs/" + key for key in manifest["blobs"]}:
        raise ValueError("Archive inventory mismatch")
    members = manifest["members"]
    for uid in members:
        UUID(uid)
        if members[uid]["role"] not in ("owner", "editor", "reviewer", "viewer"):
            raise ValueError("Invalid restored membership role")
    rows = manifest["objects"]
    keys = set()
    used = set()
    visible_targets = {
        (uid, obj["kind"], obj["id"]) for obj in rows for uid in obj["views"]
    }
    for obj in rows:
        UUID(obj["id"])
        if (
            obj["key"] != f"{obj['kind']}/{obj['id']}/{obj['revision']}"
            or obj["revision"] < 1
            or obj["key"] in keys
        ):
            raise ValueError("Object revision identity mismatch")
        keys.add(obj["key"])
        if (
            not obj["views"]
            or set(obj["views"]) - members.keys()
            or set(obj["links"]) != set(obj["views"])
        ):
            raise ValueError("Invalid access list")
        for uid, links in obj["links"].items():
            if any(
                (uid, kind, target) not in visible_targets for kind, target in links
            ):
                raise ValueError("Reference outside member's readable records")
        used.update(obj["views"].values())
        if "attachment" in obj:
            used.add(obj["attachment"])
    counts = Counter(r["kind"] for r in rows)
    if dict(counts) != manifest["counts"] or used != set(manifest["blobs"]):
        raise ValueError("Manifest counts or referenced files do not match")
    for digest, size in manifest["blobs"].items():
        raw = z.read("blobs/" + digest)
        if len(raw) != size or sha(raw) != digest:
            raise ValueError("Object content hash mismatch")
    return manifest


def protected_file(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)


def restore(archive, destination):
    destination = Path(destination)
    with ZipFile(archive) as z:
        m = verify(z)
        destination.mkdir(mode=0o700, parents=False, exist_ok=False)
        try:
            db_path = destination / CATALOG
            protected_file(db_path, b"")
            with sqlite3.connect(db_path) as db:
                db.executescript("""
                    pragma foreign_keys=ON;
                    create table metadata (manifest_digest text, space_id text);
                    create table members (id text primary key, role text not null, token_hash text not null unique);
                    create table blobs (digest text primary key, body blob not null);
                    create table objects (key text primary key, kind text, id text, revision integer, attachment text references blobs);
                    create table views (member text references members, key text references objects, digest text references blobs,
                                        primary key(member,key));
                    create table links (member text, key text, kind text, target_id text,
                                        foreign key(member,key) references views(member,key));
                    create index objects_lookup on objects(kind,id,revision);
                """)
                db.execute(
                    "insert into metadata values (?,?)", (m["digest"], m["space_id"])
                )
                credentials = destination / "credentials"
                credentials.mkdir(mode=0o700)
                for uid, a in m["members"].items():
                    token = secrets.token_urlsafe(32)
                    db.execute(
                        "insert into members values (?,?,?)",
                        (uid, a["role"], sha(token.encode())),
                    )
                    protected_file(
                        credentials / (uid + ".json"),
                        canonical({"member": uid, "token": token}),
                    )
                for digest in m["blobs"]:
                    db.execute(
                        "insert into blobs values (?,?)",
                        (digest, z.read("blobs/" + digest)),
                    )
                for obj in m["objects"]:
                    db.execute(
                        "insert into objects values (?,?,?,?,?)",
                        (
                            obj["key"],
                            obj["kind"],
                            obj["id"],
                            obj["revision"],
                            obj.get("attachment"),
                        ),
                    )
                    for uid, digest in obj["views"].items():
                        db.execute(
                            "insert into views values (?,?,?)",
                            (uid, obj["key"], digest),
                        )
                        db.executemany(
                            "insert into links values (?,?,?,?)",
                            [
                                (uid, obj["key"], kind, target)
                                for kind, target in obj["links"][uid]
                            ],
                        )
                if db.execute("pragma foreign_key_check").fetchall() or db.execute(
                    "pragma integrity_check"
                ).fetchone() != ("ok",):
                    raise ValueError(
                        "Restored archive failed database integrity checks"
                    )
                actual = dict(
                    db.execute("select kind,count(*) from objects group by kind")
                )
                actual_acl = {
                    r[0]: r[1] for r in db.execute("select id,role from members")
                }
                expected_acl = {
                    uid: member["role"] for uid, member in m["members"].items()
                }
                if actual != m["counts"] or actual_acl != expected_acl:
                    raise ValueError("Restored counts or member roles differ")
                for digest, body in db.execute("select digest,body from blobs"):
                    if sha(body) != digest:
                        raise ValueError("Restored object checksum mismatch")
                restored_views = set(db.execute("select member,key,digest from views"))
                expected_views = {
                    (uid, obj["key"], digest)
                    for obj in m["objects"]
                    for uid, digest in obj["views"].items()
                }
                restored_links = set(
                    db.execute("select member,key,kind,target_id from links")
                )
                expected_links = {
                    (uid, obj["key"], kind, target)
                    for obj in m["objects"]
                    for uid, links in obj["links"].items()
                    for kind, target in links
                }
                if restored_links != expected_links or restored_views != expected_views:
                    raise ValueError("Restored references or object visibility differ")
            return {
                "space_id": m["space_id"],
                "digest": m["digest"],
                "counts": actual,
                "members": len(actual_acl),
                "verified_views": len(restored_views),
                "verified_references": len(restored_links),
                "attachment_revisions": actual.get("attachment", 0),
            }
        except BaseException:
            shutil.rmtree(destination)
            raise


def open_reader(directory):
    db = sqlite3.connect(
        (Path(directory) / CATALOG).resolve().as_uri() + "?mode=ro", uri=True
    )
    db.row_factory = sqlite3.Row
    return db


def member_for(db, token):
    member = db.execute(
        "select id from members where token_hash=?", (sha(token.encode()),)
    ).fetchone()
    if not member:
        raise PermissionError("Invalid archive reader credential")
    return member["id"]


def entries(db, member, kind=None):
    rows = db.execute(
        """select o.kind,o.id,o.revision from objects o join views v on o.key=v.key
                       where v.member=? and (? is null or o.kind=?) order by o.kind,o.id,o.revision""",
        (member, kind, kind),
    )
    return [dict(row) for row in rows]


def read(db, member, kind, key, rev, attachment=False):
    record = db.execute(
        """select o.key,o.attachment,v.digest from objects o join views v on o.key=v.key
        where v.member=? and o.kind=? and o.id=? and (? is null or o.revision=?) order by o.revision desc limit 1""",
        (member, kind, key, rev, rev),
    ).fetchone()
    if not record or (
        attachment and (kind != "attachment" or not record["attachment"])
    ):
        raise KeyError("Record unavailable")
    digest = record["attachment" if attachment else "digest"]
    payload = db.execute("select body from blobs where digest=?", (digest,)).fetchone()[
        0
    ]
    if sha(payload) != digest:
        raise ValueError("Stored content failed verification")
    if attachment:
        return payload
    refs = db.execute(
        """select distinct l.kind,l.target_id from links l where l.member=? and l.key=?
        and exists(select 1 from objects o join views v on v.key=o.key where v.member=l.member and o.kind=l.kind and o.id=l.target_id)
        order by l.kind,l.target_id""",
        (member, record["key"]),
    )
    return {
        "content": json.loads(payload),
        "digest": digest,
        "references": [dict(r) for r in refs],
    }


def serve(directory, port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs

    class Reader(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/":
                body = Path(__file__).with_name("r5_workspace_reader.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            token = self.headers.get("Authorization", "")
            db = open_reader(directory)
            try:
                if not token.startswith("Bearer "):
                    raise PermissionError()
                member = member_for(db, token[7:])
                args = {k: v[0] for k, v in parse_qs(url.query).items()}
                if url.path == "/records":
                    data = canonical(entries(db, member, args.get("kind")))
                elif url.path in ("/record", "/attachment"):
                    raw = read(
                        db,
                        member,
                        args["kind"],
                        args["id"],
                        int(args["revision"]) if "revision" in args else None,
                        url.path == "/attachment",
                    )
                    data = raw if isinstance(raw, bytes) else canonical(raw)
                else:
                    raise KeyError()
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/octet-stream"
                    if url.path == "/attachment"
                    else "application/json",
                )
                if url.path == "/attachment":
                    self.send_header("Content-Disposition", "attachment")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except (KeyError, ValueError, PermissionError) as exc:
                self.send_error(401 if isinstance(exc, PermissionError) else 404)
            finally:
                db.close()

        def log_message(self, fmt, *args):
            return

    with ThreadingHTTPServer(("127.0.0.1", port), Reader) as server:
        print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}"}), flush=True)
        server.serve_forever()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    e = sub.add_parser("export")
    e.add_argument("base_url")
    e.add_argument("space", type=UUID)
    e.add_argument("output", type=Path)
    s = sub.add_parser("restore")
    s.add_argument("archive", type=Path)
    s.add_argument("directory", type=Path)
    s = sub.add_parser("serve")
    s.add_argument("directory", type=Path)
    s.add_argument("--port", type=int, default=8765)
    for name in ("list", "show", "attachment"):
        c = sub.add_parser(name)
        c.add_argument("directory", type=Path)
        c.add_argument("credential", type=Path)
        if name == "list":
            c.add_argument("--kind")
        else:
            c.add_argument("kind")
            c.add_argument("id")
            c.add_argument("--revision", type=int)
        if name == "attachment":
            c.add_argument("output", type=Path)
    args = p.parse_args()
    if args.action == "restore":
        result = restore(args.archive, args.directory)
    elif args.action == "serve":
        return serve(args.directory, args.port)
    elif args.action == "export":
        url = args.base_url.rstrip("/")
        origin = urlsplit(url)
        if origin.scheme != "https" and not (
            origin.scheme == "http"
            and origin.hostname in ("127.0.0.1", "localhost", "::1")
        ):
            p.error("Use HTTPS or a loopback API")
        if origin.username or origin.password or origin.query or origin.fragment:
            p.error("Provide the API address without credentials, query or fragment")

        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        req = Request(
            f"{url}/api/commercial/spaces/{args.space}/pilot/archive",
            headers={"Authorization": "Bearer " + os.environ["AF_ARCHIVE_TOKEN"]},
        )
        with build_opener(NoRedirect()).open(req, timeout=120) as resp:
            expected = resp.headers.get("X-Content-Digest")
            raw = resp.read(MAX_BYTES + 1)
        if not expected or len(raw) > MAX_BYTES:
            p.error("Archive response was incomplete or too large")
        from io import BytesIO

        with ZipFile(BytesIO(raw)) as z:
            if verify(z)["digest"] != expected:
                p.error("Archive response checksum mismatch")
        protected_file(args.output, raw)
        result = {"digest": expected, "bytes": len(raw)}
    else:
        with open_reader(args.directory) as db:
            member = member_for(db, json.loads(args.credential.read_text())["token"])
            if args.action == "list":
                result = entries(db, member, args.kind)
            else:
                result = read(
                    db,
                    member,
                    args.kind,
                    args.id,
                    args.revision,
                    args.action == "attachment",
                )
                if isinstance(result, bytes):
                    protected_file(args.output, result)
                    result = {"sha256": sha(result)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
