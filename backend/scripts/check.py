"""Lint and run every test file side by side, each with its own test database.

uv run python scripts/check.py
"""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).parent.parent
WORKERS = 2  # Each loads two SDKs, and four left a 16 GB laptop with 0.5 GB free


def run(name: str, *command: str) -> bool:
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", *command],
        cwd=BACKEND,
        env={**os.environ, "TEST_DATABASE": f"gh_{name}"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    ok = done.returncode == 0
    lines = (done.stdout + done.stderr).strip().splitlines()
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {lines[-1] if lines else ''} "
          f"[{time.monotonic() - start:.1f}s]")  # fmt: skip
    if not ok:
        print("\n".join(lines[-60:]))
    return ok


def main() -> int:
    tests = (BACKEND / "tests").glob("test_*.py")
    jobs = [("lint", "ruff", "check", "."), ("format", "ruff", "format", "--check", ".")]
    jobs += [
        (path.stem, "pytest", "-q", "-p", "no:cacheprovider", f"tests/{path.name}")
        for path in sorted(tests, key=lambda path: -path.stat().st_size)  # Long ones first
    ]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda job: run(*job), jobs))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
