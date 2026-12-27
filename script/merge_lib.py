#!/usr/bin/env python3
"""Merge ASAP7 7.5T TT NLDM standard cells for Yosys and ABC."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
LIB_DIR = SCRIPT_DIR.parent / "techlib/asap7/stdcell/lib"
VT_SUFFIX = {"rvt": "R", "lvt": "L", "slvt": "SL"}
CONFIGS = (*VT_SUFFIX, "rvt+lvt", "rvt+lvt+slvt")
DEFAULT_VT = "rvt+lvt"
FAMILIES = ("INVBUF", "SIMPLE", "AO", "OA", "ADDED", "SEQ", "TBUF")

GROUP_START = re.compile(
    r"^  (cell|lu_table_template|power_lut_template|output_current_template|type)"
    r"\s*\(([^)]*)\)\s*\{"
)


def extract_groups(text: str) -> list[tuple[tuple[str, str], str]]:
    lines = text.splitlines(keepends=True)
    groups: list[tuple[tuple[str, str], str]] = []
    index = 0
    while index < len(lines):
        match = GROUP_START.match(lines[index])
        if not match:
            index += 1
            continue

        start = index
        depth = 0
        in_quote = False
        escaped = False
        while index < len(lines):
            line = lines[index]
            # Numeric table rows dominate these libraries and contain no braces.
            if (not in_quote and "{" not in line and "}" not in line
                    and line.count('"') % 2 == 0 and '\\"' not in line):
                index += 1
                continue
            for char in line:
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
            index += 1
            if depth == 0:
                break

        if depth != 0:
            raise ValueError(f"Unbalanced Liberty group: {match.group(0)}")
        key = (match.group(1), match.group(2).strip())
        groups.append((key, "".join(lines[start:index])))
    return groups


def source_file(family: str, vt: str) -> Path:
    pattern = f"asap7sc7p5t_{family}_{vt.upper()}_TT_nldm_*.lib"
    matches = sorted(LIB_DIR.glob(pattern))
    if len(matches) != 1:
        raise ValueError(f"Expected one {LIB_DIR / pattern}, found {matches}")
    return matches[0]


def merge(output: Path, config: str) -> None:
    vts = config.split("+")
    sources = [(vt, source_file(family, vt)) for vt in vts for family in FAMILIES]
    if output.resolve().is_relative_to(LIB_DIR):
        raise ValueError("Write merged libraries outside the source directory")
    library_name = "asap7sc7p5t_" + config.upper().replace("+", "_") + "_TT_merged"

    # Keep INVBUF's units, 320 ps default, voltage groups and driver waveforms.
    # SEQ uses additional table names that must be declared before any cells.
    base = sources[0][1].read_text(encoding="utf-8")
    prefix = base[:base.index("\n  cell (")]
    prefix, count = re.subn(
        r"(?m)^library\s*\([^)]*\)", f"library ({library_name})", prefix
    )
    if count != 1:
        raise ValueError(f"Expected one library header in {sources[0][1]}")
    templates = dict(extract_groups(prefix))
    sections = [prefix.rstrip()]
    cells: dict[str, str] = {}
    for vt, source in sources:
        text = base if source == sources[0][1] else source.read_text(encoding="utf-8")
        before = len(cells)
        for key, group in extract_groups(text):
            kind, name = key
            if kind == "cell":
                if not name.endswith(f"_ASAP7_75t_{VT_SUFFIX[vt]}") or name in cells:
                    raise ValueError(f"Unexpected or duplicate cell {name} in {source}")
                cells[name] = group.rstrip()
            elif key not in templates:
                templates[key] = group
                sections.append(group.rstrip())
            elif templates[key].split() != group.split():
                raise ValueError(f"Conflicting template {key} in {source}")
        if len(cells) == before:
            raise ValueError(f"No cells found in {source}")
        print(f"{source.name}: {len(cells) - before} cells")

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n\n".join(sections))
        for cell in cells.values():
            stream.write("\n\n")
            stream.write(cell)
        stream.write("\n}\n")
    print(f"Generated {output} with {len(cells)} unique {config.upper()} cells.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vt", type=str.lower, choices=CONFIGS, default=DEFAULT_VT,
                        help="threshold configuration (default: %(default)s)")
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument("output", nargs="?", type=Path, metavar="OUTPUT.lib",
                      help="merged library (default: syn/asap7_tt_merged.lib)")
    dest.add_argument("--run-dir", type=Path,
                      help="also prepare the register library and ABC constraints for a run")
    args = parser.parse_args()
    if args.run_dir is None:
        merge(args.output or Path("syn/asap7_tt_merged.lib"), args.vt)
        return

    # Pin DFFs and the reference input driver to RVT for both mixed modes.
    primary = args.vt.split("+")[0]
    merge(args.run_dir / "asap7_tt_merged.lib", args.vt)
    shutil.copyfile(source_file("SEQ", primary), args.run_dir / "seq.lib")
    constraints = (SCRIPT_DIR / "abc.constr").read_text(encoding="utf-8")
    constraints, count = re.subn(r"(_ASAP7_75t_)(?:SL|L|R)\b",
                                 rf"\g<1>{VT_SUFFIX[primary]}", constraints)
    if count != 1:
        raise ValueError("Expected one ASAP7 7.5T driver in abc.constr")
    (args.run_dir / "abc.constr").write_text(constraints, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
