# Yosys-Front-End

Yosys-Front-End is a compact RTL synthesis project built around Yosys and ABC.
It demonstrates a reproducible front-end flow that maps synthesizable Verilog
to the ASAP7 6-track low-threshold-voltage (LVT) standard-cell library while
preserving an ASAP7 SRAM macro.

The included `top_design` example contains a small 32-bit arithmetic/logic
datapath, registered outputs, and one 256 x 32-bit synchronous SRAM instance.
Each synthesis run produces a mapped gate-level netlist, detailed area and
pre-layout timing reports, a concise QoR summary, intermediate design formats,
and a complete Yosys log.

## Features

- Recursive Verilog/SystemVerilog source loading through `rtl/rtl.lst`.
- Mapping to the ASAP7 6-track LVT TT NLDM libraries.
- Preservation and reporting of the `srambank_64x4x32_6t122` SRAM macro.
- Parameterized clock, uncertainty, and I/O-delay settings in SDC.
- Automatic conversion of the SDC clock period into the ABC delay target.
- Cached merging of the split ASAP7 LVT Liberty files.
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
|   |-- abc.constr              # ABC driver and output-load settings
|   `-- *.py                    # File-list, Liberty, script, and QoR helpers
|-- techlib/
|   `-- ASAP7-Front-End/        # ASAP7 library Git submodule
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
- Git with submodule support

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

## Clone the Project

Clone the main repository together with the ASAP7 library submodule:

```bash
git clone --recurse-submodules <repository-url> Yosys-Front-End
cd Yosys-Front-End
```

If the project was cloned without submodules, initialize the library with:

```bash
git submodule update --init --recursive
```

The synthesis scripts expect the Liberty files under:

```text
techlib/ASAP7-Front-End/lib/
```

## Run Synthesis

From the project root in an MSYS2 UCRT64 terminal, run:

```bash
bash script/run_synthesis.sh
```

The script performs the following operations:

1. Expands `rtl/rtl.lst` into Yosys `read_verilog` commands.
2. Reads the SDC variables and generates the ABC delay target.
3. Generates a run-specific Yosys script.
4. Creates `syn/asap7_lvt_tt_merged.lib` when the cached merged library is not
   already available.
5. Synthesizes `top_design`, maps registers and combinational logic to ASAP7
   LVT cells, and preserves the SRAM macro.
6. Writes the netlist, reports, intermediate formats, and QoR summary into a
   new timestamped run directory.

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
set period            0.625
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
|   |-- top_design_timing.rpt
|   `-- top_design_qor_summary.rpt
|-- tmp/
|-- abc_mapping.ys
|-- rtl_sources.ys
|-- synth.ys
|-- top_design.il
|-- top_design.json
|-- top_design.sdc
`-- top_design_yosys.log
```

The copied SDC and generated scripts preserve the exact setup used for each
run. The merged standard-cell Liberty remains at
`syn/asap7_lvt_tt_merged.lib` and is reused by later runs when present.

## Report Scope and Limitations

The timing report is generated by ABC from NLDM cell data before placement and
routing. It does not include extracted interconnect parasitics, clock-tree
delay, signal integrity, or sign-off STA analysis. The SRAM is kept as a macro
and is not part of the ABC combinational critical-path trace; its Liberty timing
table ranges are reported separately in the QoR summary.

The QoR summary reports raw clock-period slack as well as margins after applying
the configured clock uncertainty and maximum I/O delay. These values are useful
for synthesis exploration but should not be treated as sign-off results.

## Technology Library

`techlib/ASAP7-Front-End` is maintained as a separate Git submodule. Its source,
modifications, copyright notices, and license terms are documented in that
repository. Update and push the submodule repository before committing a new
submodule revision in Yosys-Front-End.
