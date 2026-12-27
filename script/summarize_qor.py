#!/usr/bin/env python3
"""Create a concise QoR report from the detailed Yosys and OpenSTA reports."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from opensta_qor import read_metrics, timing_section
from sdc_utils import read_sdc_constraints


TOP_MODULE = "top_design"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRAM_LIB_DIR = PROJECT_ROOT / "techlib/asap7/macro/lib"
SRAM_CELL_PREFIX = "srambank_"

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


def liberty_cell_area(text: str, cell_type: str) -> float:
    blocks = find_balanced_blocks(
        text,
        rf"^\s*cell\s*\(\s*{re.escape(cell_type)}\s*\)\s*\{{",
    )
    if len(blocks) != 1:
        raise RuntimeError(
            f"Expected one Liberty cell block for {cell_type}, found {len(blocks)}"
        )
    area_match = re.search(
        rf"^\s*area\s*:\s*({FLOAT.pattern})\s*;",
        blocks[0],
        flags=re.MULTILINE,
    )
    if not area_match:
        raise RuntimeError(f"Could not parse Liberty area for {cell_type}")
    return float(area_match.group(1))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: summarize_qor.py SYN_RUN_DIR")

    run_dir = Path(sys.argv[1])
    rpt_dir = run_dir / "rpt"
    area_report = rpt_dir / "top_design_area.rpt"
    netlist_json = run_dir / "top_design.json"
    sdc_file = run_dir / "top_design.sdc"
    output = rpt_dir / "top_design_qor_summary.rpt"

    area_text = area_report.read_text(encoding="utf-8")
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
    if not (area_match and seq_match):
        raise RuntimeError("Could not parse the generated area report")
    metrics = read_metrics(run_dir, clock_period_ps)

    cell_types = [
        cell["type"] for cell in design["modules"][TOP_MODULE]["cells"].values()
    ]
    sram_counts = Counter(
        cell_type
        for cell_type in cell_types
        if cell_type.startswith(SRAM_CELL_PREFIX)
    )
    sram_macros: list[
        tuple[str, int, float, dict[str, tuple[int, float, float]]]
    ] = []
    for cell_type, count in sorted(sram_counts.items()):
        liberty_path = SRAM_LIB_DIR / f"{cell_type}.lib"
        if not liberty_path.is_file():
            raise FileNotFoundError(
                f"Missing Liberty for used SRAM macro {cell_type}: {liberty_path}"
            )
        liberty_text = liberty_path.read_text(encoding="utf-8")
        sram_macros.append(
            (
                cell_type,
                count,
                liberty_cell_area(liberty_text, cell_type),
                liberty_timing_envelopes(liberty_text),
            )
        )

    sram_count = sum(count for _, count, _, _ in sram_macros)
    # Report the configured library separately from the VTs actually mapped.
    suffixes = {"R": "RVT", "L": "LVT", "SL": "SLVT"}
    vt_counts = Counter(
        suffixes[m[1]]
        for cell in cell_types
        if (m := re.search(r"_ASAP7_75t_(R|L|SL)$", cell))
    )
    with (run_dir / "asap7_tt_merged.lib").open(encoding="utf-8") as stream:
        library = re.search(r"library\s*\(asap7sc7p5t_([A-Z_]+)_TT_merged\)", stream.read(16384))
    if not library:
        raise ValueError("Cannot identify the merged ASAP7 library")
    configured = library[1].replace("_", "+")
    total_area = float(area_match.group(1))
    sram_total_area = sum(count * area for _, count, area, _ in sram_macros)
    standard_cell_area = total_area - sram_total_area
    sequential_area = float(seq_match.group(1))
    sequential_standard_cell_pct = (
        100.0 * sequential_area / standard_cell_area
        if standard_cell_area
        else float("nan")
    )

    lines = [
        "=========================================",
        "ASAP7 + SRAM synthesis QoR summary",
        "=========================================",
        "",
        "-----------------------------------------",
        "Configuration",
        "-----------------------------------------",
        f"Top module                  : {TOP_MODULE}",
        f"SDC snapshot                : {sdc_file.as_posix()}",
        f"Standard-cell corner        : ASAP7 7.5-track {configured} TT",
        f"Used SRAM macro types       : {len(sram_macros)}",
        f"Clock period                : {clock_period_ps:.2f} ps "
        f"({1000.0 / clock_period_ps:.3f} GHz)",
        f"Clock uncertainty           : {clock_uncertainty_ps:.2f} ps",
        f"Maximum input/output delay  : {input_delay_max_ps:.2f} ps",
        f"Input driver                : {metrics['driver']}",
        f"Output load                 : {float(metrics['load_ff']):.2f} fF",
        "",
        "-----------------------------------------",
        "Area",
        "-----------------------------------------",
        f"Mapped standard cells       : {sum(vt_counts.values())}",
        f"Mapped RVT instances        : {vt_counts['RVT']}",
        f"Mapped LVT instances        : {vt_counts['LVT']}",
        f"Mapped SLVT instances       : {vt_counts['SLVT']}",
        f"SRAM macro instances        : {sram_count}",
        f"Standard-cell area          : {standard_cell_area:.6f}",
        f"Sequential-cell area        : {sequential_area:.6f} "
        f"({sequential_standard_cell_pct:.2f}% of standard cells; "
        f"{seq_match.group(2)}% of total)",
        f"SRAM macro area total       : {sram_total_area:.6f}",
        f"Reported total area         : {total_area:.6f}",
        "",
        "SRAM macro area breakdown",
        "-------------------------",
    ]
    if sram_macros:
        lines.append(
            f"{'Cell type':36s} {'Instances':>10s} "
            f"{'Area/instance':>15s} {'Total area':>15s}"
        )
        for cell_type, count, area, _ in sram_macros:
            lines.append(
                f"{cell_type:36s} {count:10d} {area:15.6f} {count * area:15.6f}"
            )
    else:
        lines.append("No SRAM macro instances found in the synthesized top module.")
    lines.extend(timing_section(run_dir, metrics, "max"))
    lines.extend(timing_section(run_dir, metrics, "min"))
    lines.extend(
        [
            "",
            "-----------------------------------------",
            "SRAM Liberty timing-table envelopes by used macro (ns)",
            "-----------------------------------------",
        ]
    )
    if sram_macros:
        for cell_type, _, _, envelopes in sram_macros:
            lines.append(cell_type)
            for timing_type in sorted(envelopes):
                count, minimum, maximum = envelopes[timing_type]
                lines.append(
                    f"  {timing_type:22s}: arcs={count:3d}, "
                    f"min={minimum: .6f}, max={maximum: .6f}"
                )
    else:
        lines.append("No used SRAM Liberty timing tables to report.")
    lines.extend(
        [
            "",
            "Coverage and limitations",
            "------------------------",
            "OpenSTA uses ideal clocks, SDC uncertainty and I/O delays, register",
            "and SRAM Liberty checks, input drivers and output loads. No routed RC.",
            "WNS and TNS cover all constrained endpoints, even when paths are capped.",
            "Violating endpoints count each failing pin once. Reported paths may",
            "share endpoints. Levels count combinational data arcs including buffers.",
            "",
            "Detailed reports",
            "----------------",
            f"Area            : {area_report.as_posix()}",
            f"Setup           : {rpt_dir.as_posix()}/top_design_timing.rpt",
            f"Hold            : {rpt_dir.as_posix()}/top_design_hold_timing.rpt",
            f"Setup endpoints : {rpt_dir.as_posix()}/top_design_endpoints.rpt",
            f"Hold endpoints  : {rpt_dir.as_posix()}/top_design_hold_endpoints.rpt",
            f"SDC checks      : {rpt_dir.as_posix()}/top_design_check_setup.rpt",
            f"OpenSTA log     : {run_dir.as_posix()}/top_design_opensta.log",
            f"Yosys log       : {run_dir.as_posix()}/top_design_yosys.log",
        ]
    )
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Generated {output}.")


if __name__ == "__main__":
    main()
