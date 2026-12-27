"""Re-run the two public title/subject controls from the 2026-12-11 review."""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend")]

from app.services.commercial_track_candidates import classify_candidates
from r10_public_source_pilot import PublicReader, detail_title, primary_body


def replay():
    original = json.loads((HERE / "keyword-control.json").read_text())
    reader = PublicReader()
    hits = []
    for sample in original["inputs"]:
        html = reader.fetch(sample["url"], "中国政府采购网", "document")
        title = detail_title(html, sample["title"])
        body = primary_body(html, ".vF_detail_content")
        digest = hashlib.sha256(body.encode()).hexdigest()
        if title != sample["title"] or digest != sample["original_body_sha256"]:
            raise ValueError("The original notice changed; recheck its revision.")
        hits.append(dict(title=title, source_title=title, url=sample["url"],
                         source_text=body, verified_detail=True))
    for run in original["rules"]:
        rows = classify_candidates(hits, terms=run["terms"], as_of=original["as_of"])
        expected = run["candidates"]
        if len(rows) != len(expected) or any(
            {key: row.get(key) for key in saved} != saved for row, saved in zip(rows, expected)
        ):
            raise AssertionError("The classifier output differs from the saved control.")
        print(f"{' / '.join(run['terms'])} -> {len(rows)} candidates")


if __name__ == "__main__":
    replay()
