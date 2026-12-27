"""Read-only, single-lot evidence search over an authorized ledger export."""

import sys
from pathlib import Path

from forecast_io import Parser, load, run

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.review.find import (
    CHANNELS,
    LABELS,
    MONEY,
    Corpus,
    Engine,
    Feature,
    Lexicon,
    Role,
    Snapshot,
    Term,
    Vector,
    amounts,
    compare,
    digest,
    edit,
    execute,
    key,
    lexicon,
    locate,
    normalize,
    parse_tree,
    satisfies,
    score,
    term,
    unit,
)

__all__ = [
    "CHANNELS",
    "LABELS",
    "MONEY",
    "Corpus",
    "Engine",
    "Feature",
    "Lexicon",
    "Role",
    "Snapshot",
    "Term",
    "Vector",
    "amounts",
    "compare",
    "digest",
    "edit",
    "execute",
    "key",
    "lexicon",
    "locate",
    "main",
    "normalize",
    "parse_tree",
    "satisfies",
    "score",
    "term",
    "unit",
]


def main():
    parser = Parser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=["query", "compare", "edit", "amounts", "locate", "score", "relax"],
    )
    parser.add_argument("input")
    args = parser.parse_args()
    return execute(args.mode, load(args.input))


if __name__ == "__main__":
    run(main)
