"""Offline reproduction of an EU TED search response. This command cannot make a request."""

import argparse
import json
import sys
from pathlib import Path


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("response", type=Path)
    for name in ("country", "cpv", "since", "until"):
        cli.add_argument("--" + name, required=True)
    cli.add_argument("--limit", default=5, type=int, choices=range(1, 21))
    args = cli.parse_args()
    if not args.response.is_file():
        cli.error("expected a local file")
    with args.response.open("rb") as f:
        data = f.read(2_000_001)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.services.commercial_ted_search import Search, replay

    try:
        selection = Search(
            action="ted_search",
            confirmed=True,
            country=args.country,
            cpv=args.cpv,
            since=args.since,
            until=args.until,
            limit=args.limit,
        )
        result = replay(selection, data)
    except (ValueError, RecursionError):
        cli.error("unsupported or incomplete search response or invalid filters")
    for row in result["items"]:
        row.pop("title")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
