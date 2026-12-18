from types import SimpleNamespace

import pytest

from app.services.commercial_release_controls import gaps, REQUIRED


def receipts(component):
    extra = {
        "permission": dict(production_scope=False),
        "reconciliation": dict(mismatches=0, duplicate_writes=0, unauthorized_fields=0, unresolved=0),
        "loss": dict(lost_drafts=1, reentry_minutes=2, duplicate_revisions=0),
        "deletion": dict(deleted_ids=2, controls=1, unresolved_ids=0, calls_while_disabled=0),
        "transfer": dict(unseen_cases=72),
    }
    return {tag: (tag, SimpleNamespace(evidence_sha256=tag, values={
        **{k: True for _, group in groups for k in group}, **extra.get(tag, {})}))
        for tag, groups in REQUIRED[component].items()}


@pytest.mark.parametrize("component", ["memos", "crm", "mobile"])
def test_each_missing_field_holds(component):
    facts = receipts(component)
    assert gaps(component, facts) == []
    for tag, (_, proof) in facts.items():
        for key in proof.values:
            partial = receipts(component)
            del partial[tag][1].values[key]
            assert gaps(component, partial), (tag, key)
        proof.evidence_sha256 = "duplicate"
    assert gaps(component, facts)


@pytest.mark.parametrize("component,tag,field,value", [
    ("memos", "deletion", "calls_while_disabled", False),
    ("memos", "transfer", "unseen_cases", 71),
    ("memos", "deletion", "vector_absent", False),
    ("crm", "reconciliation", "duplicate_writes", 1),
    ("crm", "permission", "status_only", 1),
    ("mobile", "loss", "reentry_minutes", float("inf")),
    ("mobile", "loss", "lost_drafts", 0),
])
def test_bad_facts(component, tag, field, value):
    facts = receipts(component)
    facts[tag][1].values[field] = value
    assert gaps(component, facts)

def test_sandbox_evidence_never_implies_production():
    from app.services.commercial_release_review import assess, today

    facts = receipts("crm")
    for tag, (_, p) in facts.items():
        vars(p).update(component="crm", role="sales", scope="pilot", provenance="internal",
                       fact=tag, expires_at=today(), issued_on=today(), signed_by="reviewer",
                       result="verified")

    def check():
        return assess("crm", "sales", "pilot", list(facts.values()), "internal", [], "owner", today())[0]

    assert check() == "sandbox"
    facts["permission"][1].values["production_scope"] = True
    assert check() == "ready"
    facts["permission"][1].result = "withdrawn"
    assert check() == "hold"
