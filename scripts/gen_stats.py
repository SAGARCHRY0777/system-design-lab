#!/usr/bin/env python3
"""Keep the headline counts in README.md and GAPS.md true.

They were typed by hand and every one went stale: "382 diagrams" stayed put
while twenty-one more were drawn, and "103 tests" survived the suite more than
doubling. A count that is wrong in the first line of a README tells a reader
how much to trust the rest.

So each number sits between markers and is recounted from the repository:

    <!-- stat:pages -->141<!-- /stat -->

Prose outside the markers is never touched. pytest must be importable, because
the test count is pytest's own collection rather than a grep for `def test_`,
which would miss every parametrised case.

    python scripts/gen_stats.py            # rewrite the numbers
    python scripts/gen_stats.py --check    # fail if any is stale
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["README.md", "GAPS.md"]
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__", ".venv", ".pytest_cache"}
MARK = re.compile(r"(<!-- stat:(\w+) -->)(.*?)(<!-- /stat -->)")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img ")


def files(ext: str) -> list[Path]:
    return sorted(p for p in ROOT.rglob(f"*{ext}")
                  if not any(part in SKIP_DIRS for part in p.parts))


def diagrams(text: str) -> int:
    """Mermaid blocks (counted as check_mermaid.py counts them) plus pictures."""
    return text.count("```mermaid\n") + len(IMAGE.findall(text))


def count() -> dict[str, int]:
    pages = {p: p.read_text(encoding="utf-8") for p in files(".md")}
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "18-implementations", "--collect-only", "-q",
         "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return {
        "pages": len(pages),
        "illustrated": sum(1 for t in pages.values() if diagrams(t)),
        "diagrams": sum(diagrams(t) for t in pages.values()) + len(files(".mmd")),
        "hidden": sum(t.count("<details") for t in pages.values()),
        "measured": len(list((ROOT / "18-implementations").glob("*/bench.py"))),
        "tests": int(re.search(r"(\d+) tests? collected", tests)[1]),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    stats = count()
    stale, unknown = [], []

    def fill(m: re.Match) -> str:
        if m[2] not in stats:
            unknown.append(m[2])
            return m[0]
        return f"{m[1]}{stats[m[2]]}{m[4]}"

    for name in FILES:
        f = ROOT / name
        current = f.read_text(encoding="utf-8")
        updated = MARK.sub(fill, current)
        if current == updated:
            continue
        if args.check:
            stale.append(name)
        else:
            f.write_text(updated, encoding="utf-8", newline="\n")
            print(f"updated {name}")

    if unknown:
        print(f"unknown stat marker(s): {', '.join(sorted(set(unknown)))}")
        return 1
    summary = ", ".join(f"{v} {k}" for k, v in stats.items())
    if stale:
        print("Headline counts are stale -- run: python scripts/gen_stats.py")
        for s in stale:
            print(f"  {s}")
        return 1
    print(f"headline counts current: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
