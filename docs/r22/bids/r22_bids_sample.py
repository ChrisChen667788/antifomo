"""Small, sequential recheck of two previously unavailable public processes. Never download files."""

import json
import sys
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))
from app.services import commercial_channels_uk as uk
from app.services.commercial_bidroom_fts import wait_until


def main():
    source = Path(__file__).resolve().parents[2] / "r21/channels/comparison.json"
    selected = [r for r in json.loads(source.read_text())["rows"] if r.get("error")]
    output = []
    for prev in selected:
        if output:
            time.sleep(6)
        oid = prev["ocid"]
        item = {
            "ocid": oid,
            "prior": prev["error"],
            "checked_at": datetime.now(UTC).isoformat(),
        }
        output.append(item)
        try:
            response = uk.capture_process(oid)
            proc = uk.projection(response, oid)
        except HTTPError as error:
            item["error"] = error.code
            if error.code in (429, 503):
                item["retry"] = wait_until(
                    error.headers.get("Retry-After"), datetime.now(UTC)
                ).isoformat()
                break
        except (ValueError, OSError, KeyError) as error:
            item["error"] = type(error).__name__
        else:
            lots = [row for notice in proc["notices"] for row in notice["lots"]]
            item.update(
                public_body_sha256=sha256(response).hexdigest(),
                fp=proc["fingerprint"],
                notices=len(proc["notices"]),
                contains_seed=any(x["notice"] == prev["seed"] for x in proc["notices"]),
                lots=len(lots),
                special=sum(r["lot"].startswith("~") for r in lots),
                missing_subjects_all=all(
                    not r["subject"] for r in lots if r["lot"].startswith("~")
                ),
            )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
