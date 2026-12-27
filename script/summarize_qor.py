#!/usr/bin/env python3
"""Create a concise QoR report from the detailed Yosys/ABC reports."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from abc_endpoints import logic_levels, report_endpoints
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
    timing_report = rpt_dir / "top_design_timing.rpt"
    netlist_json = run_dir / "top_design.json"
    sdc_file = run_dir / "top_design.sdc"
    output = rpt_dir / "top_design_qor_summary.rpt"

    area_text = area_report.read_text(encoding="utf-8")
    timing_text = timing_report.read_text(encoding="utf-8")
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
    legacy = sum(t.endswith("_ASAP7_6t_L") for t in cell_types)
    if legacy and vt_counts:
        raise ValueError("Mixed 6T and 7.5T standard cells in one netlist")
    if legacy:
        vt_counts["LVT"] = legacy
    track = "6" if legacy else "7.5"
    library = re.search(r'Library "asap7sc7p5t_([A-Z_]+)_TT_merged"', timing_text)
    configured = library[1].replace("_", "+") if library else "+".join(sorted(vt_counts))
    driver_match = re.search(r'Setting driving cell to be "([^"]+)"', timing_text)
    driver = driver_match[1] if driver_match else "unknown"
    load_match = re.search(r"Setting output load to be ([0-9]+[.][0-9]+)", timing_text)
    load = f"{float(load_match[1]):.2f} fF" if load_match else "unknown"
    total_area = float(area_match.group(1))
    sram_total_area = sum(count * area for _, count, area, _ in sram_macros)
    standard_cell_area = total_area - sram_total_area
    sequential_area = float(seq_match.group(1))
    sequential_standard_cell_pct = (
        100.0 * sequential_area / standard_cell_area
        if standard_cell_area
        else float("nan")
    )

    abc_gates = int(timing_match.group(1))
    abc_area = float(timing_match.group(2))
    delay_ps = float(timing_match.group(3))
    raw_slack_ps = round(clock_period_ps - delay_ps, 9)
    levels = logic_levels(timing_text)
    endpoint_lines = report_endpoints(run_dir, clock_period_ps, delay_ps)
    uncertainty_slack_ps = clock_period_ps - clock_uncertainty_ps - delay_ps
    input_slack_ps = (
        clock_period_ps - clock_uncertainty_ps - input_delay_max_ps - delay_ps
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
        f"Standard-cell corner        : ASAP7 {track}-track {configured} TT",
        f"Used SRAM macro types       : {len(sram_macros)}",
        f"Clock period                : {clock_period_ps:.2f} ps "
        f"({1000.0 / clock_period_ps:.3f} GHz)",
        f"Clock uncertainty           : {clock_uncertainty_ps:.2f} ps",
        f"Maximum input/output delay  : {input_delay_max_ps:.2f} ps",
        f"ABC input driver            : {driver}",
        f"ABC output load             : {load}",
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
    lines.extend(
        [
            "",
            "-----------------------------------------",
            "Timing (ABC pre-layout NLDM)",
            "-----------------------------------------",
            f"ABC combinational gates     : {abc_gates}",
            f"ABC combinational area      : {abc_area:.2f}",
            f"WNS                         : {min(0.0, raw_slack_ps):.2f} ps",
            *endpoint_lines,
            f"Worst path slack            : {raw_slack_ps:.2f} ps",
            f"Worst path delay            : {delay_ps:.2f} ps",
            f"Worst path logic levels     : {levels if levels is not None else 'N/A'}",
            f"Slack after uncertainty     : {uncertainty_slack_ps:.2f} ps",
            f"With uncertainty + I/O      : {input_slack_ps:.2f} ps",
            f"Worst path start point      : {path_match.group(1)}",
            f"Worst path end point        : {path_match.group(2)}",
            "Status (ABC period budget)  : VIOLATED"
            if raw_slack_ps < 0
            else "Status (ABC period budget)  : MET",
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
            "ABC estimates use the same period for every combinational output.",
            "WNS is the negative part of the worst slack. TNS sums negative slack",
            "once per output. Violating paths count one worst path per failing output.",
            "Levels include buffers and inverters and exclude the input (Path 0).",
            "Node arrivals have 0.1 ps resolution. The worst delay uses 0.01 ps.",
            "Uncertainty and I/O margins are separate estimates. No clock-to-Q, setup,",
            "hold, SRAM arcs or routing parasitics enter these metrics.",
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
