from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZipInfo

import pytest
from release_archive import FORMATS, freeze, restore, seal

AT = datetime(2026, 1, 1, tzinfo=UTC)


def fixture():
    package = BytesIO()
    formats = sorted(FORMATS)
    rows = []
    names = ["response.md", *(f"{f}.{ext}" for f in formats for ext in ("docx", "pdf"))]
    with ZipFile(package, "w") as z:
        for name in names:
            body = name.encode()
            z.writestr(ZipInfo(name), body)
            rows.append(
                {
                    "name": name,
                    "sha256": sha256(body).hexdigest(),
                    "pages": 1 if name.endswith(".pdf") else None,
                    "bytes": len(body),
                }
            )
    item = {
        "approved": "B",
        "by": "A",
        "revoked": False,
        "live": True,
        "expires": (AT + timedelta(days=2)).isoformat(),
        "receipt": "r",
        "recipient": "team",
        "formats": formats,
        "manifest": rows,
        "files": [r["sha256"] for r in rows],
        "size": 500,
        "pages": 3,
    }
    view = {
        "receipt": {"id": "r", "sha256": rows[0]["sha256"]},
        "lot": "L",
        "release": item,
        "revision": 1,
        "bid_revision": 2,
        "dispatch_revision": 3,
        "stops": [],
        "commitments": [],
        "sections": [{"id": k, "wording": "Secret " + k} for k in ("s", "e", "a")],
    }
    return (
        view,
        {
            "lot": "L",
            "receipt": "r",
            "scope": ["s"],
            "exclusions": ["e"],
            "acceptance": ["a"],
        },
        seal(rows),
        package.getvalue(),
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"live": False},
        {"revoked": True},
        {"by": "B"},
        {"receipt": "wrong"},
        {"files": []},
        {"approved": None},
        {"pages": 1},
        {"size": 1},
        {"expires": AT.isoformat()},
    ],
)
def test_unverified_release_blocked(patch):
    view, terms, manifest, _ = fixture()
    view["release"].update(patch)
    with pytest.raises(ValueError):
        freeze(view, terms, manifest, AT)


@pytest.mark.parametrize(
    "patch",
    [
        {"lot": "other"},
        {"scope": ["bad"]},
        {"acceptance": ["s"]},
        {"exclusions": ["e", "e"]},
        {"scope": []},
        {"receipt": "other"},
    ],
)
def test_inconsistent_mapping_blocked(patch):
    view, terms, manifest, _ = fixture()
    with pytest.raises(ValueError):
        freeze(view, {**terms, **patch}, manifest, AT)


def test_changed_text_new_recipient_and_modified_archive_fail_closed():
    view, terms, manifest, package = fixture()
    original = freeze(view, terms, manifest, AT)
    expected = seal(original)
    assert "Secret" not in str(original)
    assert restore(package, view, terms, manifest, expected, AT)[1] == package
    with pytest.raises(ValueError):
        restore(package + b"tail", view, terms, manifest, expected, AT)
    view["release"]["recipient"] = "other"
    with pytest.raises(ValueError):
        restore(package, view, terms, manifest, expected, AT)
    view["release"]["recipient"] = "team"
    view["sections"][0]["wording"] = "changed"
    with pytest.raises(ValueError):
        restore(package, view, terms, manifest, expected, AT)
    view["commitments"] = [{"status": "different"}]
    with pytest.raises(ValueError):
        freeze(view, terms, manifest, AT)
