# Yosys-Front-End

Yosys-Front-End is a compact RTL synthesis project built around Yosys and ABC.
It demonstrates a reproducible front-end flow that maps synthesizable Verilog
to the ASAP7 7.5-track TT NLDM standard-cell libraries while
preserving an ASAP7 SRAM macro.

The included `top_design` example contains a small 32-bit arithmetic/logic
datapath, registered outputs, and one 256 x 32-bit synchronous SRAM instance.
Each synthesis run produces a mapped gate-level netlist, detailed area and
pre-layout timing reports, a concise QoR summary, intermediate design formats,
and a complete Yosys log.

## Features

- Recursive Verilog/SystemVerilog source loading through `rtl/rtl.lst`.
- Single-VT and mixed-VT mapping with RVT + LVT as the default.
- Preservation and reporting of the `srambank_64x4x32_6t122` SRAM macro.
- Parameterized clock, uncertainty, and I/O-delay settings in SDC.
- Automatic conversion of the SDC clock period into the ABC delay target.
- Run-specific snapshots of the merged Liberty, register library and ABC constraints.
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
|   |-- abc.constr              # ABC driver and output-load template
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
- Python 3.12
- Bash and standard MSYS2 command-line utilities
- Git

Install the required packages from an MSYS2 UCRT64 terminal:

```bash
pacman -S --needed git python mingw-w64-ucrt-x86_64-yosys
```

Ensure that the UCRT64 tools take precedence in the shell:

```bash
export PATH=/ucrt64/bin:/usr/bin:$PATH
hash -r
yosys -V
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
```

Each run expands the RTL list, converts the SDC clock period to an ABC target,
and builds a new library from the selected source files. Yosys maps
`top_design` and preserves the SRAM macro. Each run keeps its own inputs and
outputs under `syn/`.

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
set period            0.833
set uncertainty_ratio 0.025
set delay_min_ratio   0.03
set delay_max_ratio   0.03
```

The uncertainty and I/O delays are calculated as ratios of `period`, so timing
assumptions can be adjusted without rewriting the individual constraints. The
clock period is converted to picoseconds and passed to ABC through its `-D`
delay target.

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
|   |-- abc_nodes.rpt
|   |-- top_design_endpoints.rpt
|   |-- top_design_timing.rpt
|   `-- top_design_qor_summary.rpt
|-- tmp/
|-- abc.constr
|-- abc_mapping.ys
|-- abc_mapped.blif
|-- abc_network.gml
|-- timing.abc
|-- asap7_tt_merged.lib
|-- seq.lib
|-- rtl_sources.ys
|-- synth.ys
|-- top_design.il
|-- top_design.json
|-- top_design.sdc
`-- top_design_yosys.log
```

The copied SDC and generated scripts preserve the exact setup used for each
run. Standalone merged libraries are independent of these snapshots.

## Report Scope and Limitations

The timing report is generated by ABC from NLDM cell data before placement and
routing. It does not include extracted interconnect parasitics, clock-tree
delay, signal integrity, or sign-off STA analysis. The SRAM is kept as a macro
and is not part of the ABC combinational critical-path trace; its Liberty timing
table ranges are reported separately in the QoR summary.

### Timing metrics in the QoR summary

The flow saves the mapped combinational network as `abc_mapped.blif`. A separate
`yosys-abc` process reads this snapshot with the same Liberty, input driver and
output load. It reports node arrivals and writes the connectivity graph without
remapping. The summary checks the replayed maximum delay against the original
ABC report. Missing or inconsistent endpoint data gives `N/A` for aggregate
metrics, including when summarizing older runs.

| Field | Definition |
|---|---|
| Worst path slack | Signed difference between the SDC period and maximum ABC delay |
| WNS | Minimum of zero and the worst path slack |
| TNS | Sum of all negative endpoint slacks |
| Violating paths | Count of endpoints with negative slack, one worst path per endpoint |
| Worst path logic levels | Gates in the worst path trace, including buffers and inverters and excluding the input |

`rpt/top_design_endpoints.rpt` lists the ABC outputs in order of increasing slack.
Each output has the same period budget. ABC prints node times to 0.1 ps and its
maximum delay to 0.01 ps, so results near zero slack are approximate. These
metrics cover only the combinational network sent to ABC. They exclude
clock-to-Q, setup, hold, SRAM timing, and routing. The uncertainty and I/O
margins are separate estimates. The violation count does not enumerate every
possible route through the logic.
