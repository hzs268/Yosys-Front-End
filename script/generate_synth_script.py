#!/usr/bin/env python3
"""Instantiate the Yosys synthesis template for one timestamped run."""

from __future__ import annotations

import sys
from pathlib import Path


PLACEHOLDER = "@RUN_DIR@"


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(
            "usage: generate_synth_script.py TEMPLATE.ys RUN_DIR OUTPUT.ys"
        )

    template = Path(sys.argv[1])
    run_dir = Path(sys.argv[2])
    output = Path(sys.argv[3])
    if run_dir.is_absolute() or ".." in run_dir.parts:
        raise ValueError(f"Run directory must be project-relative: {run_dir}")
    run_text = run_dir.as_posix()
    if not re_safe_run_dir(run_text):
        raise ValueError(f"Unsafe run directory for Yosys script: {run_text}")

    text = template.read_text(encoding="utf-8")
    count = text.count(PLACEHOLDER)
    if count == 0:
        raise ValueError(f"No {PLACEHOLDER} placeholders in {template}")

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        text.replace(PLACEHOLDER, run_text),
        encoding="utf-8",
        newline="\n",
    )
    print(f"Generated {output} from {template} ({count} path substitutions).")


def re_safe_run_dir(value: str) -> bool:
    return bool(value) and all(
        character.isalnum() or character in {"/", "_", "-", "."}
        for character in value
    )


if __name__ == "__main__":
    main()
