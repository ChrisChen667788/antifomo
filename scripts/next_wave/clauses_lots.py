"""Report missing lot-specific acknowledgements. This tool never creates authorization."""

from collections import Counter
from datetime import UTC, datetime

from clauses import Blocked, check, fingerprint, index_volume, load_scope
from forecast_io import Parser, ensure, identifier, instant, load, run


def review_scope(view, ledger, now):
    ensure(set(ledger) == {"basis", "revision", "entries"})
    volumes = load_scope(view, ledger, now)
    ensure(isinstance(view["proofs"], list) and len(view["proofs"]) <= 128)
    docs = {}
    digests = set()
    for doc in view["proofs"]:
        key = identifier(doc["id"])
        ensure(key not in docs and fingerprint(doc["digest"]) not in digests)
        docs[key] = doc
        digests.add(doc["digest"])
    entries = ledger["entries"]
    ensure(isinstance(entries, list) and len(entries) <= 4800)
    grants = {}
    used = set()
    for entry in entries:
        ensure(
            set(entry)
            == {
                "id",
                "lot",
                "volume",
                "ref",
                "proof",
                "digest",
                "reviewer",
                "expires",
                "decision",
            }
        )
        record = identifier(entry["id"])
        ensure(record not in used and entry["decision"] in ("confirm", "revoke"))
        used.add(record)
        volume, ref, proof = (
            identifier(entry["volume"]),
            fingerprint(entry["ref"]),
            identifier(entry["proof"]),
        )
        ensure(
            volume in volumes
            and volumes[volume]["lot"] == entry["lot"]
            and proof in docs
        )
        ensure(docs[proof]["digest"] == entry["digest"])
        identifier(entry["reviewer"])
        instant(entry["expires"])
        key = (volume, ref, proof)
        ensure(key not in grants)
        grants[key] = entry
    return volumes, docs, grants


def assess(vol, row, docs, grants, now):
    check(row["status"] not in ("scope", "mapping"), "scope_review")
    check(row.get("owner"), "assign_owner")
    response = row.get("response")
    check(response and response.get("proofs"), "attach_proof")
    check(response["actor"] == row["owner"], "reassign")
    result = row.get("check")
    check(
        result
        and result["usable"] is True
        and not result["errors"]
        and not result["manual"]
        and not result["gaps"],
        "repair_proof",
    )
    matched = [pid for chain in result["match"] for pid in chain]
    check(
        matched
        and len(matched) == len(set(matched))
        and set(response["proofs"]).issuperset(matched),
        "check_allocation",
    )
    review = row.get("review")
    check(
        row["status"] == "approved"
        and review
        and review["approve"] is True
        and review["actor"] != response["actor"],
        "independent_review",
    )
    issues = []
    for pid in matched:
        doc = docs.get(pid)
        if doc is None:
            issues.append("missing_proof")
            continue
        grant = grants.get((vol["id"], row["ref"], pid))
        if (
            doc.get("revoked")
            or not isinstance(doc.get("lots"), list)
            or vol["lot"] not in doc["lots"]
            or any(vol[k] != doc.get(k) for k in ("issuer", "bidder", "product"))
            or type(vol.get("delegated")) is not bool
            or (vol["delegated"] and doc.get("delegate") is not True)
        ):
            issues.append("proof_out_of_scope")
        elif not grant:
            issues.append("missing_lot_ack")
        elif grant["decision"] == "revoke":
            issues.append("ack_revoked")
        elif instant(grant["expires"]) <= now:
            issues.append("ack_expired")
        elif grant["reviewer"] != review["actor"]:
            issues.append("reviewer_changed")
    return issues


def audit(view, ledger, *, now):
    volumes, docs, grants = review_scope(view, ledger, now)
    owners = {}
    counts = Counter()
    items = []
    referenced = set()
    for n, vol in enumerate(volumes.values(), 1):
        try:
            index_volume(vol)
        except Blocked:
            counts["volume_incomplete"] += 1
            items.append({"volume_index": n, "issues": ["volume_incomplete"]})
            continue
        for row in vol["rows"]:
            if row["status"] in ("shared", "exclude") or not (
                row["needs_proof"] or row.get("check")
            ):
                continue
            for pid in (row.get("response") or {}).get("proofs", []):
                referenced.add((vol["id"], row["ref"], pid))
            owner = row.get("owner")
            if owner:
                identifier(owner)
                owners.setdefault(owner, len(owners) + 1)
            try:
                issues = assess(vol, row, docs, grants, now)
            except Blocked as exc:
                issues = [str(exc)]
            counts["needs_review" if issues else "matched"] += 1
            items.append(
                {
                    "volume_index": n,
                    "owner_index": owners.get(owner),
                    "page": row["page"],
                    "ref": row["ref"],
                    "issues": sorted(set(issues)),
                }
            )
    # No receipt may refer to a stale clause or replacement proof.
    ensure(referenced.issuperset(grants))
    return {"mode": "offline_lot_review", "counts": dict(counts), "items": items}


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument("--volumes", required=True)
    p.add_argument("--ledger", required=True)
    args = p.parse_args()
    return audit(load(args.volumes), load(args.ledger), now=datetime.now(UTC))


if __name__ == "__main__":
    run(main)
