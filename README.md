# Yosys-Front-End

Yosys-Front-End is a compact RTL synthesis project using Yosys and ABC for mapping and OpenSTA for timing.
It demonstrates a reproducible front-end flow that maps synthesizable Verilog
to the ASAP7 7.5-track TT NLDM standard-cell libraries while
preserving an ASAP7 SRAM macro.

The included `top_design` example contains a small 32-bit arithmetic/logic
datapath, registered outputs, and one 256 x 32-bit synchronous SRAM instance.
Each synthesis run produces a mapped gate-level netlist, detailed area and
pre-layout timing reports, a concise QoR summary, intermediate design formats,
and separate Yosys and OpenSTA logs.

## Features

- Recursive Verilog/SystemVerilog source loading through `rtl/rtl.lst`.
- Single-VT and mixed-VT mapping with RVT + LVT as the default.
- Preservation and reporting of the `srambank_64x4x32_6t122` SRAM macro.
- Parameterized clock, uncertainty, and I/O-delay settings in SDC.
- Automatic conversion of the SDC clock period into the ABC delay target.
- OpenSTA setup and hold analysis with configurable path limits.
- Run-specific snapshots of the merged Liberty, register library and driver/load constraints.
- A separate timestamped result directory for every synthesis run.
- Gate-level Verilog, JSON, RTLIL, area, timing, design-check, and QoR outputs.

## Project Structure

```text
Yosys-Front-End/
|-- rtl/
|   |-- rtl.lst                 # Root RTL file list
|   `-- src/top_design.v        # Example top-level RTL
|-- sdc/
|   `-- top_design.sdc          # Timing-constraint variables
|-- script/
|   |-- run_synthesis.sh        # Main synthesis entry point
|   |-- synth.ys                # Yosys synthesis template
|   |-- abc.constr              # Shared driver and output-load template
|   |-- opensta.tcl             # Post-mapping setup and hold analysis
|   |-- merge_lib.py            # ASAP7 7.5T TT NLDM merger
|   `-- *.py                    # File-list, Liberty, script, and QoR helpers
|-- techlib/
|   `-- asap7/                  # stdcell/lib and macro/lib
|-- syn/                        # Generated libraries and synthesis runs
`-- doc/BUILD_GUIDE.md          # MSYS2 UCRT64 usage notes
```

## Environment Requirements

The flow is intended for Windows with an MSYS2 UCRT64 environment. It has been
tested with:

- MSYS2 UCRT64
- Yosys 0.56, including the bundled `yosys-abc` executable
- OpenSTA 3.2.0 (sta on PATH, installed separately)
- Python 3.12 or newer
- Bash and standard MSYS2 command-line utilities
- Git

Install the MSYS2 packages from an MSYS2 UCRT64 terminal:

```bash
pacman -S --needed git python mingw-w64-ucrt-x86_64-yosys
```

Add the directory containing the native OpenSTA executable to the shell PATH.
Keep its DLLs and Tcl runtime in the installation directory. Confirm all tools
are available in the shell used for synthesis.

```bash
export PATH=/ucrt64/bin:/usr/bin:$PATH
hash -r
yosys -V
sta -version
python3 --version
```

Use the `mingw-w64-ucrt-x86_64-yosys` package in UCRT64. The similarly named
`mingw-w64-x86_64-yosys` package installs Yosys for the MINGW64 environment and
does not place it in `/ucrt64/bin`.

## Library setup

Run the scripts from the project root. Supply the 7.5T TT NLDM standard cells in
`techlib/asap7/stdcell/lib/` and the SRAM macros in `techlib/asap7/macro/lib/`.
Each selected VT needs one file per family (INVBUF, SIMPLE, AO, OA, ADDED,
SEQ and TBUF). The legacy 6T submodule alone does not provide these inputs.

## Select a threshold configuration

Both entry points accept `--vt` with a case-insensitive value. Cell counts below
refer to the current 7.5T library release.

| Value | Available cells | DFFs and ABC input driver |
|---|---:|---|
| `rvt` | 267 | RVT |
| `lvt` | 267 | LVT |
| `slvt` | 267 | SLVT |
| `rvt+lvt` (default) | 534 | RVT |
| `rvt+lvt+slvt` | 801 | RVT |

To generate just the merged Liberty, run one of these commands.

```bash
python3 script/merge_lib.py
python3 script/merge_lib.py --vt lvt syn/lvt.lib
python3 script/merge_lib.py --vt rvt+lvt+slvt syn/all_vt.lib
```

With no output path the merger writes `syn/asap7_tt_merged.lib`. In mixed
modes ABC can choose any enabled VT for combinational logic. The synthesis
script maps registers against a separate RVT SEQ file so that the order of
equivalent cells cannot change the register VT. Check the per-VT instance
counts in the QoR report to see which cells the mapper selected.

## Run Synthesis

```bash
bash script/run_synthesis.sh
bash script/run_synthesis.sh --vt rvt+lvt+slvt
bash script/run_synthesis.sh --vt rvt+lvt --paths 100
```

Each run expands the RTL list, converts the SDC clock period to an ABC target,
and builds a new library from the selected source files. Yosys maps
`top_design` and preserves the SRAM macro. Each run keeps its own inputs and
outputs under `syn/`. OpenSTA reads the final gate-level netlist and
the standard-cell and SRAM timing models. The default limit is 1000 full
paths for setup and 1000 for hold. Use `--paths N` to change both limits.
The endpoint summaries and WNS/TNS always cover the full design.

## RTL File Lists

The root file list is `rtl/rtl.lst`. Each non-comment line may contain:

- A `.v` or `.sv` source path.
- A nested `.lst` or `.f` file path.
- A nested list introduced with `-f` or `-F`.
- One or more include directories introduced with `+incdir+DIR[+DIR...]`.

Paths may be relative to the project root or to the list file containing them.
Duplicate source and include-directory entries are ignored, and recursive list
cycles are rejected.

The current top module is `top_design`.

## Timing Configuration

Timing variables are defined in `sdc/top_design.sdc`. All time values are in
nanoseconds:

```tcl
set period            0.500
set uncertainty_ratio 0.05
set delay_min_ratio   0.03
set delay_max_ratio   0.03
```

The uncertainty and I/O delays are calculated as ratios of `period`, so timing
assumptions can be adjusted without rewriting the individual constraints. The
clock period is converted to picoseconds and passed to ABC through its `-D`
delay target. OpenSTA reads the run's SDC in ns and reports timing in ps.
Both tools use the selected input driver and output load from abc.constr.
OpenSTA applies the driver to the data inputs only. The clock is ideal and
the asynchronous reset is a false path.

## Generated Results

Every run creates a directory using the following naming convention:

```text
syn/YYYY_MMDD_HHMMSS/
```

For example:

```text
syn/2026_0718_211922/
|-- output/
|   `-- top_design_netlist.v
|-- rpt/
|   |-- top_design_area.rpt
|   |-- top_design_check.rpt
|   |-- top_design_check_setup.rpt
|   |-- top_design_slacks.rpt
|   |-- top_design_hold_endpoints.rpt
|   |-- top_design_hold_timing.rpt
|   |-- top_design_endpoints.rpt
|   |-- top_design_timing.rpt
|   `-- top_design_qor_summary.rpt
|-- tmp/
|-- abc.constr
|-- abc_mapping.ys
|-- mapping.abc
|-- opensta.tcl
|-- worst_max.json
|-- worst_min.json
|-- top_design_opensta.log
|-- asap7_tt_merged.lib
|-- seq.lib
|-- rtl_sources.ys
|-- synth.ys
|-- top_design.il
|-- top_design.json
|-- top_design.sdc
`-- top_design_yosys.log
```

To repeat timing analysis without synthesizing again, run the following from
the project root with the appropriate run name. Keep the SRAM libraries in
their original project location.

```bash
run=syn/2026_0718_211922
sta -no_init -no_splash -exit "$run/opensta.tcl"
python3 script/summarize_qor.py "$run"
```

## Report scope

OpenSTA checks the mapped design with ideal clocks and Liberty timing arcs,
including registers and SRAM. The estimates exclude clock-tree insertion,
routed parasitics and signal integrity effects. Setup and hold use the same
TT libraries. Negative slack is reported as a design violation. A successful
run means the tools completed and the QoR checks passed.

| Report or field | Meaning |
|---|---|
| top_design_timing.rpt | Full setup paths in ascending slack order |
| top_design_hold_timing.rpt | Full hold paths in ascending slack order |
| top_design_slacks.rpt | OpenSTA design-wide WNS, TNS and worst signed slack in ps |
| top_design_check_setup.rpt | Constraint checks, including missing input delays. The asynchronous reset is intentionally excluded from I/O timing. |
| WNS | Negative part of the worst signed slack |
| TNS | Sum of negative endpoint slacks, one per failing pin |
| Violating endpoints | Failing pins in the complete endpoint report for that analysis |
| Violating paths in report | Negative-slack paths in the limited detail report. Multiple paths may share a pin. |
| Worst path logic levels | Combinational arcs along the worst data path, including buffers and inverters |

The QoR script checks endpoint slacks against OpenSTA totals and verifies the
worst reported slack. It sorts near ties by printed slack and caps the total
across groups. The path limit is an upper bound when fewer paths exist.
