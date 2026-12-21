"""Run the whole test suite in parallel parts, one for each processor.

    .venv/bin/python scripts/test.py

The slow test files are spread over the parts. Only failures and one total line are shown.
"""

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = min(os.cpu_count() or 4, 8)


def parts(files, count) -> list:
    """Big files first, each into the part that is smallest so far."""
    groups = [[0, []] for _ in range(count)]
    for file in sorted(files, key=lambda f: -f.stat().st_size):
        group = min(groups, key=lambda g: g[0])
        group[0] += file.stat().st_size
        group[1].append(str(file.relative_to(ROOT)))
    return [names for _, names in groups if names]


def run(names):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", *names], cwd=ROOT,
                          capture_output=True, text=True)


def main():
    started = time.monotonic()
    with ThreadPoolExecutor(PARTS) as pool:
        results = list(pool.map(run, parts((ROOT / "tests").glob("test_*.py"), PARTS)))
    passed = failed = 0
    for result in results:
        last = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
        passed += sum(int(n) for n in re.findall(r"(\d+) passed", last))
        failed += sum(int(n) for n in re.findall(r"(\d+) (?:failed|errors?)", last))
        if result.returncode:
            print(result.stdout[-6000:], result.stderr[-2000:], sep="\n")
    broken = any(result.returncode for result in results)
    print(f"{passed} passed, {failed} failed in {time.monotonic() - started:.0f}s ({len(results)} parts)")
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
