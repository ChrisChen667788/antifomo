"""Build a portable, self-contained review page from the original PNGs."""

import base64
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def render():
    images = {}
    for group in ("ux", "ux/before", "organization", "project", "global"):
        checks = json.loads((root / group / "report.json").read_text())["checks"]
        for name in checks:
            path = f"{group}/{name}.png"
            data = base64.b64encode((root / path).read_bytes()).decode("ascii")
            images[path] = "data:image/png;base64," + data
    page = (root / "showcase.html").read_text()
    placeholder = "const embedded = {};"
    if page.count(placeholder) != 1 or len(images) != 23:
        raise ValueError("Unexpected image inventory or placeholder")
    return page.replace(placeholder, "const embedded = " + json.dumps(images, sort_keys=True) + ";")


if __name__ == "__main__":
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "output/r20/Anti-FOMO-2.246.2.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render())
    print(output)
