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
which would miss every parametrised case. The same collection rewrites the
`# N tests` comment on the pytest line of each implementation README.

    python scripts/gen_stats.py            # rewrite the numbers
    python scripts/gen_stats.py --check    # fail if any is stale
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["README.md", "GAPS.md"]
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__", ".venv", ".pytest_cache"}
MARK = re.compile(r"(<!-- stat:(\w+) -->)(.*?)(<!-- /stat -->)")
TEST_LINE = re.compile(r"(pytest (test_\w+\.py) -q\s+# )(\d+)( tests)")
MERMAID = re.compile(r"```mermaid\n(.*?)```", re.S)
IMAGE = re.compile(r'!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img\b[^>]*?\bsrc="([^"]+)"')
ANSWER = re.compile(r"<details[^>]*>\s*<summary[^>]*>(?:\s*<[^>]+>)*\s*Answer")

# What each count means:
#   pages     content pages: every .md except templates (_templates/ and
#             ADRs/adr-template.md) and this repo's own README, ROADMAP and GAPS
#   diagrams  unique diagrams on every page but the templates: a mermaid block
#             once per source, a picture once per file however many pages embed
#             it, plus the .mmd sources
#   hidden    <details> blocks on content pages whose <summary> starts "Answer"
TEMPLATES = {"ADRs/adr-template.md"}
META = {"README.md", "ROADMAP.md", "GAPS.md"}


def files(ext: str) -> list[Path]:
    return sorted(p for p in ROOT.rglob(f"*{ext}")
                  if not any(part in SKIP_DIRS for part in p.parts))


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def diagrams(page: Path, text: str) -> set:
    """Mermaid blocks (found as check_mermaid.py finds them) and pictures, once each."""
    found: set = {m[1].strip() for m in MERMAID.finditer(text)}
    for m in IMAGE.finditer(text):
        src = m[1] or m[2]
        found.add(src if "://" in src else (page.parent / src).resolve())
    return found


def data(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def count() -> tuple[dict[str, int], Counter]:
    shown = {p: p.read_text(encoding="utf-8") for p in files(".md")
             if not rel(p).startswith("_templates/") and rel(p) not in TEMPLATES}
    pages = {p: t for p, t in shown.items() if rel(p) not in META}
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "18-implementations", "--collect-only", "-q",
         "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    # One node id per line, "18-implementations/<dir>/test_x.py::test_name".
    per_file = Counter(line.split("::")[0].rsplit("/", 1)[-1]
                       for line in tests.splitlines() if "::" in line)
    # The JSON the generators emit and the app reads. The quiz questions and
    # studio briefs are derived in JavaScript, so they are not counted here.
    interview = [q for track in data("20-system-design-interview/questions.json")["tracks"]
                 for q in track["questions"]]
    return {
        "pages": len(pages),
        "illustrated": sum(1 for p, t in pages.items() if diagrams(p, t)),
        "diagrams": len(set().union(*(diagrams(p, t) for p, t in shown.items())))
                    + len(files(".mmd")),
        "hidden": sum(len(ANSWER.findall(t)) for t in pages.values()),
        "measured": len(list((ROOT / "18-implementations").glob("*/bench.py"))),
        "tests": int(re.search(r"(\d+) tests? collected", tests)[1]),
        "patterns": sum(len(f["patterns"])
                        for f in data("13-design-patterns/patterns.json")["families"]),
        "cases": len(data("17-case-studies/cases.json")["cases"]),
        "interview": len(interview),
        "followups": sum(len(q["followUps"]) for q in interview),
        "decisions": sum(len(data(rel(f))["decisions"])
                         for f in (ROOT / "19-diagrams/scenes/decisions").glob("*.json")),
    }, per_file


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    stats, per_file = count()
    stale, unknown = [], []

    def fill(m: re.Match) -> str:
        if m[2] not in stats:
            unknown.append(m[2])
            return m[0]
        return f"{m[1]}{stats[m[2]]}{m[4]}"

    def fill_tests(m: re.Match) -> str:
        if m[2] not in per_file:
            unknown.append(m[2])
            return m[0]
        return f"{m[1]}{per_file[m[2]]}{m[4]}"

    readmes = sorted((ROOT / "18-implementations").glob("*/README.md"))
    for f in [ROOT / name for name in FILES] + readmes:
        name = rel(f)
        current = f.read_text(encoding="utf-8")
        updated = TEST_LINE.sub(fill_tests, MARK.sub(fill, current))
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
