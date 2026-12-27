"""Create a *separate* pinned MemOS source tree to test mixed search without extracted memories.

Never edit an installed copy. The experiment may only target the inspected source revision.
"""
import argparse
from hashlib import sha256
from pathlib import Path
from shutil import copytree, ignore_patterns

FILE = Path("memos/memories/textual/tree_text_memory/retrieve/searcher.py")
SHA = "8a228fd76d070d04ebda73d2cf8001da1507fa438477fb5221f98bef6536b3af"


def prepare(src, destination):
    src = src.resolve(strict=True)
    if destination.exists() or src in destination.resolve().parents:
        raise ValueError("Provide an unused, separate output directory")
    source = (src / FILE).read_bytes()
    if sha256(source).hexdigest() != SHA:
        raise ValueError("Unrecognized searcher, inspect it before adapting")
    marker = b"            query_embedding = self.embedder.embed(embed_texts)\n"
    if source.count(marker) != 1:
        raise ValueError("Unexpected embedding branch")
    copytree(src, destination, ignore=ignore_patterns("__pycache__", "*.pyc", ".env*"))
    (destination / FILE).write_bytes(source.replace(marker, marker +
        b"        elif query_embedding is None and kwargs.get('rerank', True):\n"
        b"            query_embedding = self.embedder.embed([query])\n"))
    return sha256((destination / FILE).read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(prepare(args.src, args.destination))
