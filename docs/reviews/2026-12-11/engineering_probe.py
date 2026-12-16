"""Read-path measurements on the commercial branch. Run with pytest as described in engineering.md."""
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import time

from sqlalchemy import event

from test_commercial_r7_radar import capture, ok
from test_commercial_r12_bid import build_workflow, signed
from test_r5_commercial_journey import team
from test_r12_radar import db_factory


def snapshot(req, label, path, engine, samples=3):
    queries = []
    elapsed_ms = []
    sizes = []
    for _ in range(samples):
        count = 0

        def count_statement(*_args):
            nonlocal count
            count += 1

        event.listen(engine, "before_cursor_execute", count_statement)
        try:
            started = time.perf_counter()
            response = req("editor", "GET", path)
            elapsed_ms.append(round((time.perf_counter() - started) * 1000, 1))
            assert response.is_success
            sizes.append(len(response.content))
        finally:
            event.remove(engine, "before_cursor_execute", count_statement)
        queries.append(count)
    return {"label": label, "sql_per_request": queries, "ms_per_request": elapsed_ms,
            "median_ms": statistics.median(elapsed_ms), "response_bytes": sizes}


def test_commercial_read_paths(team):
    req, people = team
    w = build_workflow(team)
    with db_factory()() as db:
        engine = db.get_bind()
    metrics = []
    metrics.append(snapshot(req, "book_one_approved_row", w["url"], engine))
    _, signature = signed(w)
    download = req("editor", "GET", w["url"] + "/download?receipt_id=" + signature["id"])
    assert download.is_success
    assert sha256(download.content).hexdigest() == signature["sha256"]
    metrics.append(snapshot(req, "book_one_signed_criterion", w["url"], engine))
    summary = {"signed_output_bytes": len(download.content), "signed_hash_matches": True,
               "format": download.headers["content-type"], "benchmarks": metrics}

    right = capture(req, w["src"], "采购人答复", "real-reply",
                    w["header"] + "采购人答复：接受电子原件。")
    other_header = w["header"].replace("2026-BOOK", "2026-OTHER")
    other = capture(req, w["src"], "采购人答复", "other-reply",
                    other_header + "采购人答复：要求纸质文件。")
    listing = "/api/intelligence/signals?space_id=" + people["space"]

    def eligible(signals):
        return [s["id"] for s in signals if s["kind"] == "procurement"
                and (s.get("project") or {}).get("package_number", "").lower() == "a"
                and any(term in s["title"] + " " + " ".join(p["text"] for p in s["spans"])
                        for term in ("答疑", "答复", "采购人回复"))]

    candidates = eligible(ok(req("editor", "GET", listing)))
    assert right["id"] in candidates and other["id"] in candidates
    summary["clarification_picker"] = {"same_package_other_project_in_candidates": True}
    time.sleep(1.1)  # SQLite server timestamps are second-granular in this fixture.
    for i in range(101):
        body = f"采购人：样例机构{i}\n项目编号：FILL-{i}\n包号：B\n采购标的：项目{i}维护服务。"
        capture(req, w["src"], f"采购公告{i}", f"sample-{i}", body)
    listed = ok(req("editor", "GET", listing))
    assert right["id"] not in eligible(listed)
    direct = req("editor", "GET", "/api/intelligence/signals/" + right["id"])
    assert direct.status_code == 200
    summary["clarification_picker"].update(newer_unrelated_notices=101, distinct_items_returned=len(listed),
                                            archived_clarification_in_candidates=False, direct_read_http=direct.status_code)
    metrics.append(snapshot(req, "signal_picker_with_101_newer_notices", listing, engine))

    root = "/api/commercial/spaces/" + people["space"]
    track = ok(req("admin", "POST", root + "/tracks", {
        "name": "行业机会", "terms": ["知识库"], "source_ids": [w["src"]["id"]],
        "idempotency_key": "track"}))
    path = root + "/radar-cycles"
    for i in range(26):
        if i in (0, 1, 5, 25):
            metrics.append(snapshot(req, f"radar_cycles_{i}", path, engine))
        if i < 25:
            ok(req("admin", "POST", path, {"track_id": track["id"], "duration_hours": 1,
               "max_rounds": 2, "sample_size": 2, "idempotency_key": f"cycle-{i}"}))
    output = Path(os.environ["REVIEW_METRICS"])
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")


def test_rejected_assessment_message(team):
    import subprocess

    w = build_workflow(team)
    criterion = w["send"]("split", **w["clause"])["criteria"][0]["id"]
    error = w["send"]("assess", target=criterion, result="full",
                      note="新售前演练", use_row_proof=False, expected=422)
    root = Path(__file__).resolve().parents[3]
    mapping = """
        import { CommercialApiError, commercialErrorMessage } from './src/lib/api/commercial.ts';
        const detail=JSON.parse(process.argv[1]);
        console.log(commercialErrorMessage(new CommercialApiError(422, detail)));
    """
    displayed = subprocess.check_output(
        ["node", "--experimental-transform-types", "--input-type=module", "--eval", mapping,
         json.dumps(error["detail"], ensure_ascii=False)], cwd=root, text=True,
    ).strip()
    assert error["detail"] != displayed
    out = {"http_status": 422, "selection": "完全满足，未选证明", "api_detail": error["detail"],
           "frontend_formatter_output": displayed}
    Path(os.environ["REVIEW_METRICS"]).with_name("engineering-feedback.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n")
