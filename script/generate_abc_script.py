#!/usr/bin/env python3
"""Generate the Yosys ABC command using the clock period from SDC."""

from __future__ import annotations

import sys
from pathlib import Path

from sdc_utils import read_sdc_constraints


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: generate_abc_script.py INPUT.sdc OUTPUT.ys")

    sdc_path = Path(sys.argv[1])
    output = Path(sys.argv[2])
    constraints = read_sdc_constraints(sdc_path)
    period_ps = 1000.0 * constraints.period_ns
    period_text = f"{period_ps:.12g}"
    run_dir = output.parent.as_posix()

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "# Generated from sdc/top_design.sdc; do not edit.\n"
        f"tee -o {run_dir}/rpt/top_design_timing.rpt abc "
        "-liberty syn/asap7_lvt_tt_merged.lib "
        f"-constr script/abc.constr -D {period_text}\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Generated {output} with ABC delay target {period_text} ps.")


if __name__ == "__main__":
    main()
