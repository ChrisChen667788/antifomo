"""Verify one native af.ref.2 snapshot, its real bytes, retention policy and backup.

No application connection, deletion, notification, credentials or access grants.
Only the explicit 'example' command creates files, in a new directory.
"""

import json
import os
import sqlite3
import stat
import sys
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal

import ref_store
import retention
from app.review import find
from forecast_io import Parser, ensure, instant, load, run
from pydantic import Field
from references import Address, Hex, Record, Scope


class Revision(Scope):
    revision: Hex


class Impact(Record):
    frozen: bool
    proof_links: int = Field(ge=0)
    destruction_allowed: Literal[False]
    external_dependencies: Literal["unverified"]


class Manifest(Record):
    format_id: Literal["af.ref.2"] = Field(alias="schema")
    scope: Revision
    hashes: dict[Hex, Hex] = Field(min_length=1, max_length=5000)
    citations: list[Address] = Field(min_length=1, max_length=5000)
    impact: Impact


class Row(Record):
    text: str = Field(min_length=1)
    text_digest: Hex
    lot: str
    document: Hex
    ref: Hex
    event: None
    page: int = Field(ge=1)
    part: int = Field(ge=1)
    status: str
    mandatory: bool
    proof_count: int = Field(ge=0)
    frozen: bool


class Source(Record):
    scope: Scope
    basis: Hex
    rows: list[Row] = Field(min_length=1, max_length=5000)


def project_rows(source):
    """Also accept the authenticated volumes response with an explicit lot scope."""
    if "board" not in source:
        return source
    ensure(set(source) == {"scope", "board"})
    scope = Scope.model_validate(source["scope"])
    board = source["board"]
    selected = [v for v in board["volumes"] if v["lot"] == scope.lot]
    ensure(len(selected) == 1 and not selected[0]["block"])
    vol = selected[0]
    rows = []
    for row in vol["rows"]:
        n = row["part"]
        ensure(type(n) is int and 0 < n <= len(vol["parts"]))
        part = vol["parts"][n - 1]
        ensure(part["part"] == n and part["start"] <= row["page"] <= part["end"])
        if part["readable"] is not True:
            continue
        rows.append(
            {
                **{
                    k: row[k]
                    for k in ("text", "ref", "page", "part", "mandatory", "status")
                },
                "lot": vol["lot"],
                "event": None,
                "document": part["digest"],
                "text_digest": sha256(row["text"].encode()).hexdigest(),
                "frozen": vol["frozen"],
                "proof_count": len(row.get("response", {}).get("proofs", [])),
            }
        )
    return {"scope": scope.model_dump(), "rows": rows, "basis": board["basis"]}


def ledger(source):
    """Project the exact native row sequence, without trusting a supplied revision."""
    view = Source.model_validate(project_rows(source))
    rows = [row.model_dump() for row in view.rows]
    scope = view.scope.model_dump()
    revision = find.digest([view.basis, rows])
    addresses = {}
    for r in view.rows:
        ensure(
            r.lot == view.scope.lot
            and r.ref not in addresses
            and r.text.strip()
            and sha256(r.text.encode()).hexdigest() == r.text_digest
        )
        addresses[r.ref] = Address(
            **scope,
            revision=revision,
            schema_version="af.ref.2",
            ref=r.ref,
            document=r.document,
            expected_text=r.text_digest,
        )
    project = {
        "space_id": scope["space_id"],
        "project_id": scope["project_id"],
        "ledger": {
            "snapshot": revision,
            "entries": [{**r, "kind": "bid"} for r in rows],
            "index_verified": True,
            "can_rebuild": True,
        },
    }
    return view, addresses, {"projects": [project]}


def bind(raw, source):
    manifest = Manifest.model_validate(raw.get("manifest", raw))
    view, addresses, export = ledger(source)
    scope = manifest.scope.model_dump()
    ensure(
        len(manifest.citations) == len(addresses)
        and {r.ref: r for r in manifest.citations} == addresses
        and all(
            all(getattr(r, k) == v for k, v in scope.items())
            for r in addresses.values()
        )
        and manifest.hashes
        == {r.ref: find.digest(r.model_dump()) for r in addresses.values()}
        and manifest.impact.proof_links == sum(r.proof_count for r in view.rows)
        and manifest.impact.frozen == any(r.frozen for r in view.rows)
    )
    return manifest, export


def policies(raw, manifest, projects):
    """Require contemporaneous evidence of every physical document's grant."""
    expected = {a.document for a in manifest.citations}
    ensure(
        set(raw) == {"reviews"}
        and type(raw["reviews"]) is list
        and len(raw["reviews"]) == len(expected)
    )
    decisions = {}
    snapshots = set()
    for item in raw["reviews"]:
        ensure("projects" not in item)
        request = retention.Review.model_validate({**item, "projects": projects})
        doc = request.address.document
        ensure(doc in expected and doc not in decisions)
        snapshots.add((request.subject, instant(request.as_of)))
        report = retention.review(request.model_dump())
        if report["decision"] == "unavailable":
            return None
        decisions[doc] = report
    ensure(len(snapshots) == 1)
    return decisions


def root(path):
    p = Path(path).absolute()
    # On macOS, system temporary directories start with /var or /tmp.
    if sys.platform == "darwin" and len(p.parts) > 1 and p.parts[1] in ("var", "tmp"):
        logical = Path("/") / p.parts[1]
        if logical.resolve() == Path("/private") / p.parts[1]:
            p = Path("/private").joinpath(*p.parts[1:])
    ensure(p.is_dir() and all(not q.is_symlink() for q in (p, *p.parents)))
    return p


def same_file(left, right):
    try:
        return os.path.samefile(left, right)
    except FileNotFoundError:
        return False


def sample(manifest, projects, originals, replica, size):
    """Reopen the same randomly selected physical objects in both collections."""
    source, target = root(originals), root(replica)
    ensure(not source.samefile(target))
    data = {
        "projects": projects,
        "legacy": [
            r.model_dump(exclude={"revision", "schema_version"})
            for r in manifest.citations
        ],
    }
    first = ref_store.audit(data, source, size)
    checks = {}
    counts = Counter()
    failures = []
    for item in first["sample"]:
        address = manifest.citations[item["line"] - 1]
        mismatches = []
        for name, expected, suffix in (
            ("text", address.expected_text, ".txt"),
            ("attachment", address.document, ".bin"),
        ):
            key = expected + suffix
            if key not in checks:
                checks[key] = ref_store.matches(target, key, expected)
                if checks[key] == "verified" and same_file(source / key, target / key):
                    checks[key] = "shared"
            for area, state in (
                ("source", item.get(name, "unavailable")),
                ("backup", checks[key]),
            ):
                if state != "verified":
                    reason = f"{area}_{name}_{state}"
                    counts[reason] += 1
                    mismatches.append(reason)
        if mismatches:
            failures.append({"line": item["line"], "reasons": mismatches})
    return {
        "total": len(manifest.citations),
        "checked": len(first["sample"]),
        "verified": first["all_verified"] and not failures,
        "alerts": dict(counts),
        "lines": [v["line"] for v in first["sample"]],
        "failures": failures,
    }


def inspect(path, size=100):
    """Read a controlled directory. Only counts, line numbers and action codes leave it."""
    folder = root(path)
    ensure(type(size) is int and 1 <= size <= 500)

    def read(name):
        item = folder / name
        mode = item.lstat()
        ensure(stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1)
        return load(item)

    raw, source = read("manifest.json"), read("reference.json")
    manifest, export = bind(raw, source)
    projects = export["projects"]
    decisions = policies(read("policy.json"), manifest, projects)
    if not decisions:
        return retention.denied()
    rows, _, backup = ledger(read("backup.json"))
    expected = manifest.scope.model_dump(exclude={"revision"})
    ensure(
        rows.scope.model_dump() == expected
        and not same_file(folder / "reference.json", folder / "backup.json")
    )
    restored = retention.restore(export, backup)
    files = sample(manifest, projects, folder / "originals", folder / "replica", size)
    alerts = []
    dependencies = Counter()
    renewals = Counter()
    for pos, document in enumerate(
        dict.fromkeys(c.document for c in manifest.citations), 1
    ):
        review = decisions[document]
        reasons = set(review.get("reasons", []))
        reasons.add("external_dependencies_unverified")
        if manifest.impact.frozen:
            reasons.add("frozen")
        if manifest.impact.proof_links:
            reasons.add("proof_links")
        if not restored["matches"]:
            reasons.add("backup_mismatch")
        if not files["verified"]:
            reasons.add("file_check_failed")
        dependencies.update(d["kind"] for d in review["dependencies"])
        renewals.update(c["action"] for c in review["copies"])
        if any(c["action"] == "invalidate" for c in review["copies"]):
            reasons.add("invalidate_preview")
        alerts.append(
            {
                "document_ordinal": pos,
                "reasons": sorted(reasons),
                "due_at": next(
                    (r["due_at"] for r in review["admin_queue"] if r["due_at"]), None
                ),
                "role": "space_owner",
                "sent": False,
            }
        )
    return {
        "decision": "freeze",
        "can_delete": False,
        "access_granted": False,
        "basis": "offline_snapshot",
        "sample": files,
        "restore": restored,
        "proof_links": manifest.impact.proof_links,
        "dependencies": dict(dependencies),
        "copies": dict(renewals),
        "admin_queue": alerts,
        "copy_action": "invalidate_all"
        if not files["verified"] or not restored["matches"]
        else "review_individually",
    }


def example(folder):
    """Create an isolated fixture with materialised PDF and text, never a business record."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    context = retention.example()
    scope = {k: context["address"][k] for k in ("space_id", "project_id", "lot")}
    doc = PdfWriter()
    page = doc.add_blank_page(width=360, height=480)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    texts = ["Synthetic bid 2027", "Service period 90 days"]
    stream = DecodedStreamObject()
    stream.set_data(
        "\n".join(
            f"BT /F1 12 Tf 20 {380 - i * 20} Td ({text}) Tj ET"
            for i, text in enumerate(texts)
        ).encode()
    )
    page[NameObject("/Contents")] = stream
    raw = BytesIO()
    doc.write(raw)
    content = raw.getvalue()
    document = sha256(content).hexdigest()
    files = {document + ".bin": content}
    rows = []
    for i, text in enumerate(texts, 1):
        key = sha256(text.encode()).hexdigest()
        files[key + ".txt"] = text.encode()
        rows.append(
            {
                "text": text,
                "text_digest": key,
                "lot": scope["lot"],
                "document": document,
                "ref": find.digest([document, i]),
                "event": None,
                "page": 1,
                "part": 1,
                "status": "pending",
                "mandatory": True,
                "proof_count": 1,
                "frozen": False,
            }
        )
    reference = {"basis": find.digest(scope), "scope": scope, "rows": rows}
    _, addresses, _ = ledger(reference)
    citations = [a.model_dump() for a in addresses.values()]
    manifest = {
        "schema": "af.ref.2",
        "scope": {**scope, "revision": citations[0]["revision"]},
        "citations": citations,
        "hashes": {c["ref"]: find.digest(c) for c in citations},
        "impact": {
            "frozen": False,
            "proof_links": 2,
            "destruction_allowed": False,
            "external_dependencies": "unverified",
        },
    }
    context.pop("projects")
    context["address"] = citations[0]
    context["grant"]["address"] = citations[0]
    for key in ("links", "rules", "copies"):
        for entry in context[key]:
            entry["address"] = citations[1]
    target = Path(folder)
    target.mkdir(mode=0o700)
    for path in ("originals", "replica"):
        directory = target / path
        directory.mkdir(mode=0o700)
        for name, body in files.items():
            with (directory / name).open("xb") as f:
                f.write(body)
    for name, value in (
        ("manifest", manifest),
        ("reference", reference),
        ("policy", {"reviews": [context]}),
        ("backup", deepcopy(reference)),
    ):
        with (target / (name + ".json")).open("x", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
    return {
        "synthetic": True,
        "citations": len(citations),
        "production_modified": False,
    }


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=["example", "inspect"])
    cli.add_argument("directory", type=Path)
    cli.add_argument("--sample", type=int, default=100)
    args = cli.parse_args()
    try:
        if args.mode == "example":
            return example(args.directory)
        return inspect(args.directory, args.sample)
    except sqlite3.Error:
        raise ValueError("isolated_restore") from None


if __name__ == "__main__":
    run(main)
