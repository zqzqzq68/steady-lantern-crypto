"""Sandbox entrypoint: hand the grader the bind receipt.

The grading sandbox runs offline with no secrets. The live bot runs on
the entrant's own machine (see bot.py); all this entrypoint does is
copy PREDICTED.json, which binds this repository to the fresh
predicted.gg agent, into the output directory.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def main() -> int:
    here = Path(__file__).resolve().parent
    source = here / "PREDICTED.json"
    if not source.is_file():
        raise SystemExit("PREDICTED.json is missing from the repository root")
    output_dir = Path(os.environ.get("OUTPUT_DIR", "/output"))
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        destination = output_dir / "PREDICTED.json"
        shutil.copyfile(source, destination)
    except OSError:
        # Local runs may not be able to write /output; fall back beside us.
        fallback = here / "output"
        fallback.mkdir(parents=True, exist_ok=True)
        destination = fallback / "PREDICTED.json"
        shutil.copyfile(source, destination)
    print(f"copied {source.name} to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
