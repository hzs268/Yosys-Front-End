#!/usr/bin/env python3
"""Create a concise QoR report from the detailed Yosys/ABC reports."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from sdc_utils import read_sdc_constraints


TOP_MODULE = "top_design"
SRAM_LIB = Path("techlib/ASAP7-Front-End/lib/srambank_64x4x32_6t122.lib")

FLOAT = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")


def find_balanced_blocks(text: str, pattern: str) -> list[str]:
    blocks: list[str] = []
    for match in re.finditer(pattern, text, flags=re.MULTILINE):
        open_brace = text.find("{", match.start(), match.end())
        if open_brace < 0:
            continue
        depth = 0
        in_quote = False
        escaped = False
        for index in range(open_brace, len(text)):
            char = text[index]
            if escaped:
                escaped = False
                continue
            if char == "\\" and in_quote:
                escaped = True
            elif char == '"':
                in_quote = not in_quote
            elif not in_quote and char == "{":
                depth += 1
            elif not in_quote and char == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(text[match.start() : index + 1])
                    break
    return blocks


def liberty_timing_envelopes(text: str) -> dict[str, tuple[int, float, float]]:
    grouped: dict[str, list[float]] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    for block in find_balanced_blocks(text, r"^\s*timing\s*\([^)]*\)\s*\{"):
        type_match = re.search(r"timing_type\s*:\s*([A-Za-z0-9_]+)", block)
        timing_type = type_match.group(1) if type_match else "combinational"
        if timing_type == "combinational":
            table_pattern = r"(?:cell_rise|cell_fall)\s*\([^)]*\)\s*\{(.*?)\n\s*\}"
        else:
            table_pattern = r"(?:rise_constraint|fall_constraint)\s*\([^)]*\)\s*\{(.*?)\n\s*\}"
        values: list[float] = []
        for table_match in re.finditer(table_pattern, block, flags=re.DOTALL):
            for values_match in re.finditer(
                r"values\s*\((.*?)\);", table_match.group(1), flags=re.DOTALL
            ):
                values.extend(float(item) for item in FLOAT.findall(values_match.group(1)))
        if values:
            counts[timing_type] += 1
            grouped[timing_type].extend(values)
    return {
        timing_type: (counts[timing_type], min(values), max(values))
        for timing_type, values in grouped.items()
    }


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: summarize_qor.py SYN_RUN_DIR")

    run_dir = Path(sys.argv[1])
    rpt_dir = run_dir / "rpt"
    area_report = rpt_dir / "top_design_area.rpt"
    timing_report = rpt_dir / "top_design_timing.rpt"
    netlist_json = run_dir / "top_design.json"
    sdc_file = run_dir / "top_design.sdc"
    output = rpt_dir / "top_design_qor_summary.rpt"

    area_text = area_report.read_text(encoding="utf-8")
    timing_text = timing_report.read_text(encoding="utf-8")
    sram_text = SRAM_LIB.read_text(encoding="utf-8")
    design = json.loads(netlist_json.read_text(encoding="utf-8"))
    constraints = read_sdc_constraints(sdc_file)
    clock_period_ps = 1000.0 * constraints.period_ns
    clock_uncertainty_ps = 1000.0 * constraints.uncertainty_ns
    input_delay_max_ps = 1000.0 * max(
        constraints.input_delay_max_ns, constraints.output_delay_max_ns
    )

    area_match = re.search(r"Chip area for module .*?:\s*([0-9.]+)", area_text)
    seq_match = re.search(
        r"used for sequential elements:\s*([0-9.]+)\s*\(([0-9.]+)%\)", area_text
    )
    timing_match = re.search(
        r"Gates\s*=\s*(\d+).*?Area\s*=\s*([0-9.]+).*?Delay\s*=\s*([0-9.]+)\s*ps",
        timing_text,
    )
    path_match = re.search(
        r"^ABC: Start-point\s*=\s*(.*?)\.\s+End-point\s*=\s*(.*)\.\s*$",
        timing_text,
        flags=re.MULTILINE,
    )
    if not (area_match and seq_match and timing_match and path_match):
        raise RuntimeError("Could not parse the generated area/timing reports")

    cell_types = [
        cell["type"] for cell in design["modules"][TOP_MODULE]["cells"].values()
    ]
    sram_count = cell_types.count("srambank_64x4x32_6t122")
    lvt_count = sum(cell_type.endswith("_ASAP7_6t_L") for cell_type in cell_types)
    sram_area_match = re.search(
        r"cell\s*\(srambank_64x4x32_6t122\).*?\barea\s*:\s*([-+0-9.eE]+)",
        sram_text,
        flags=re.DOTALL,
    )
    sram_area = float(sram_area_match.group(1)) if sram_area_match else float("nan")
    total_area = float(area_match.group(1))
    sram_total_area = sram_count * sram_area
    standard_cell_area = total_area - sram_total_area
    sequential_area = float(seq_match.group(1))
    sequential_standard_cell_pct = 100.0 * sequential_area / standard_cell_area

    abc_gates = int(timing_match.group(1))
    abc_area = float(timing_match.group(2))
    delay_ps = float(timing_match.group(3))
    raw_slack_ps = clock_period_ps - delay_ps
    uncertainty_slack_ps = clock_period_ps - clock_uncertainty_ps - delay_ps
    input_slack_ps = (
        clock_period_ps - clock_uncertainty_ps - input_delay_max_ps - delay_ps
    )

    envelopes = liberty_timing_envelopes(sram_text)
    lines = [
        "=========================================",
        "ASAP7 LVT + SRAM synthesis QoR summary",
        "=========================================",
        "",
        "-----------------------------------------",
        "Configuration",
        "-----------------------------------------",
        f"Top module                  : {TOP_MODULE}",
        f"SDC snapshot                : {sdc_file.as_posix()}",
        "Standard-cell corner        : ASAP7 6-track LVT TT",
        "SRAM macro                  : srambank_64x4x32_6t122 (256 x 32 bit)",
        f"Clock period                : {clock_period_ps:.2f} ps "
        f"({1000.0 / clock_period_ps:.3f} GHz)",
        f"Clock uncertainty           : {clock_uncertainty_ps:.2f} ps",
        f"Maximum input/output delay  : {input_delay_max_ps:.2f} ps",
        "ABC input driver            : BUFx2_ASAP7_6t_L",
        "ABC output load             : 1.00 fF",
        "",
        "-----------------------------------------",
        "Area",
        "-----------------------------------------",
        f"Mapped LVT instances        : {lvt_count}",
        f"SRAM macro instances        : {sram_count}",
        f"Standard-cell area          : {standard_cell_area:.6f}",
        f"Sequential-cell area        : {sequential_area:.6f} "
        f"({sequential_standard_cell_pct:.2f}% of standard cells; "
        f"{seq_match.group(2)}% of total)",
        f"SRAM library area per macro : {sram_area:.6f}",
        f"SRAM macro area total       : {sram_total_area:.6f}",
        f"Reported total area         : {total_area:.6f}",
        "",
        "-----------------------------------------",
        "Timing (ABC pre-layout NLDM)",
        "-----------------------------------------",
        f"ABC combinational gates     : {abc_gates}",
        f"ABC combinational area      : {abc_area:.2f}",
        f"Critical path delay         : {delay_ps:.2f} ps",
        f"Slack vs. clock period      : {raw_slack_ps:.2f} ps",
        f"Slack after uncertainty     : {uncertainty_slack_ps:.2f} ps",
        f"Input-path constrained slack: {input_slack_ps:.2f} ps",
        f"Critical start point        : {path_match.group(1)}",
        f"Critical end point          : {path_match.group(2)}",
        "Status                      : VIOLATED" if raw_slack_ps < 0 else "Status                      : MET",
        "",
        "-----------------------------------------",
        "SRAM Liberty timing-table envelopes (ns)",
        "-----------------------------------------",
    ]
    for timing_type in sorted(envelopes):
        count, minimum, maximum = envelopes[timing_type]
        lines.append(
            f"{timing_type:24s}: arcs={count:3d}, min={minimum: .6f}, max={maximum: .6f}"
        )
    lines.extend(
        [
            "",
            "Coverage and limitations",
            "------------------------",
            "The detailed timing report contains the full ABC critical-path trace using",
            "the merged LVT NLDM library. SRAM timing envelopes above come from the macro",
            "Liberty. No OpenSTA/OpenROAD executable is installed, so this is pre-layout",
            "library timing, not sign-off STA; interconnect parasitics and clock-tree delay",
            "are not available.",
            "",
            "Detailed reports",
            "----------------",
        f"Area   : {(rpt_dir / 'top_design_area.rpt').as_posix()}",
        f"Timing : {(rpt_dir / 'top_design_timing.rpt').as_posix()}",
        f"Log    : {(run_dir / 'top_design_yosys.log').as_posix()}",
        ]
    )
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Generated {output}.")


if __name__ == "__main__":
    main()
