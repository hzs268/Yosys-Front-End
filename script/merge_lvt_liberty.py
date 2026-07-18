#!/usr/bin/env python3
"""Merge the split ASAP7 LVT Liberty files into one ABC-compatible library."""

from __future__ import annotations

import re
import sys
from pathlib import Path


LIB_DIR = Path("techlib/ASAP7-Front-End/lib")
SOURCE_NAMES = [
    "asap7sc6t_INVBUF_LVT_TT_nldm_211010.lib",
    "asap7sc6t_SIMPLE_LVT_TT_nldm_211010.lib",
    "asap7sc6t_AO_LVT_TT_nldm_211010.lib",
    "asap7sc6t_OA_LVT_TT_nldm_211010.lib",
    "asap7sc6t_CKINVDC_LVT_TT_nldm_211010.lib",
    "asap7sc6t_SEQ_LVT_TT_nldm_211010.lib",
]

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
            for char in lines[index]:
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


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: merge_lvt_liberty.py OUTPUT.lib")

    output = Path(sys.argv[1])
    sources = [LIB_DIR / name for name in SOURCE_NAMES]
    missing = [str(path) for path in sources if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing LVT Liberty files: " + ", ".join(missing))

    base = sources[0].read_text(encoding="utf-8")
    closing_brace = base.rfind("}")
    if closing_brace < 0:
        raise ValueError(f"No library closing brace in {sources[0]}")

    merged_prefix = base[:closing_brace].rstrip()
    merged_prefix = re.sub(
        r"library\s*\([^)]*\)",
        "library (asap7sc6t_LVT_TT_merged)",
        merged_prefix,
        count=1,
    )

    known = {key for key, _ in extract_groups(base)}
    additions: list[str] = []
    for source in sources[1:]:
        for key, group in extract_groups(source.read_text(encoding="utf-8")):
            if key not in known:
                known.add(key)
                additions.append(group.rstrip())

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        merged_prefix + "\n\n" + "\n\n".join(additions) + "\n}\n",
        encoding="utf-8",
        newline="\n",
    )
    cell_count = sum(1 for kind, _ in known if kind == "cell")
    print(f"Generated {output} with {cell_count} unique LVT cells.")


if __name__ == "__main__":
    main()
