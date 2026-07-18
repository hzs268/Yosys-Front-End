#!/usr/bin/env python3
"""Repair units, bus widths, and LEF-derived areas in ASAP7 SRAM Liberty files."""

from __future__ import annotations

import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


DEFAULT_LIB = Path("techlib/ASAP7-Front-End/lib/srambank_64x4x32_6t122.lib")

BAD_SLEW_AXIS = 'index_1 ("5, 10, 20, 40, 80, 160, 320");'
GOOD_SLEW_AXIS = 'index_1 ("0.005, 0.01, 0.02, 0.04, 0.08, 0.16, 0.32");'
BAD_LOAD_AXIS = (
    'index_2 ("5.76, 11.52, 23.04, 46.08, 92.16, 184.32, 368.64");'
)
GOOD_LOAD_AXIS = (
    'index_2 ("0.00576, 0.01152, 0.02304, 0.04608, 0.09216, 0.18432, 0.36864");'
)

DELAY_GROUP = re.compile(
    r"^\s*(cell_rise|cell_fall|rise_transition|fall_transition)\s*\([^)]*\)\s*\{",
    flags=re.MULTILINE,
)
ADDRESS_TYPE_GROUP = re.compile(
    r"^\s*type\s*\([^)]*address[^)]*\)\s*\{",
    flags=re.MULTILINE | re.IGNORECASE,
)
VALUES = re.compile(r"values\s*\((.*?)\);", flags=re.DOTALL)
NUMBER = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
AREA = re.compile(r"(?m)^(\s*area\s*:\s*)([-+]?\d+(?:\.\d+)?)(\s*;)")
LEF_MACRO = re.compile(r"(?m)^\s*MACRO\s+(\S+)\s*$")
LEF_SIZE = re.compile(
    r"(?m)^\s*SIZE\s+([0-9]+(?:\.[0-9]+)?)\s+BY\s+"
    r"([0-9]+(?:\.[0-9]+)?)\s*;"
)


def balanced_group_end(text: str, start: int) -> int:
    open_brace = text.find("{", start)
    if open_brace < 0:
        raise ValueError("Liberty group has no opening brace")
    depth = 0
    in_quote = False
    escaped = False
    for index in range(open_brace, len(text)):
        char = text[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quote:
            escaped = True
        elif char == '"':
            in_quote = not in_quote
        elif not in_quote and char == "{":
            depth += 1
        elif not in_quote and char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    raise ValueError("Unbalanced Liberty group")


def divide_number(token: re.Match[str]) -> str:
    value = Decimal(token.group(0)) / Decimal(1000)
    result = format(value, "f").rstrip("0").rstrip(".")
    if result in {"", "-0"}:
        return "0"
    if result.startswith("."):
        return "0" + result
    if result.startswith("-."):
        return "-0" + result[1:]
    return result


def scale_delay_values(text: str) -> tuple[str, dict[str, int]]:
    matches = list(DELAY_GROUP.finditer(text))
    names = [match.group(1) for match in matches]
    expected = {"cell_rise", "cell_fall", "rise_transition", "fall_transition"}
    if set(names) != expected or len(matches) != 4:
        raise ValueError(f"Expected one of each delay group, found: {names}")

    counts: dict[str, int] = {}
    for match in reversed(matches):
        end = balanced_group_end(text, match.start())
        block = text[match.start() : end]
        value_groups = list(VALUES.finditer(block))
        if len(value_groups) != 1:
            raise ValueError(f"Expected one values table in {match.group(1)}")
        number_count = len(NUMBER.findall(value_groups[0].group(1)))
        if number_count != 49:
            raise ValueError(
                f"Expected 49 values in {match.group(1)}, found {number_count}"
            )
        scaled = VALUES.sub(
            lambda values_match: "values ("
            + NUMBER.sub(divide_number, values_match.group(1))
            + ");",
            block,
            count=1,
        )
        text = text[: match.start()] + scaled + text[end:]
        counts[match.group(1)] = number_count
    return text, counts


def repair_address_bus_widths(text: str) -> tuple[str, int]:
    """Make each address bus bit_width agree with its bit_from/bit_to range."""
    matches = list(ADDRESS_TYPE_GROUP.finditer(text))
    if len(matches) != 1:
        raise ValueError(f"Expected one address bus type, found {len(matches)}")

    repairs = 0
    for match in reversed(matches):
        end = balanced_group_end(text, match.start())
        block = text[match.start() : end]
        attributes: dict[str, re.Match[str]] = {}
        for name in ("bit_width", "bit_from", "bit_to"):
            found = list(re.finditer(rf"\b{name}\s*:\s*(\d+)\s*;", block))
            if len(found) != 1:
                raise ValueError(f"Expected one {name} in address bus type")
            attributes[name] = found[0]

        bit_from = int(attributes["bit_from"].group(1))
        bit_to = int(attributes["bit_to"].group(1))
        actual_width = int(attributes["bit_width"].group(1))
        expected_width = abs(bit_from - bit_to) + 1
        if actual_width == expected_width:
            continue

        width_match = attributes["bit_width"]
        number_start, number_end = width_match.span(1)
        block = block[:number_start] + str(expected_width) + block[number_end:]
        text = text[: match.start()] + block + text[end:]
        repairs += 1
    return text, repairs


def format_area(value: Decimal) -> str:
    """Round away LEF generator floating-point noise and emit a compact value."""
    rounded = value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return format(rounded, "f").rstrip("0").rstrip(".")


def repair_area_from_lef(path: Path, text: str) -> tuple[str, str | None]:
    """Set cell area to the matching unscaled LEF macro width times height."""
    lef_path = path.parent.parent / "lef" / f"{path.stem}.lef"
    if not lef_path.is_file():
        raise FileNotFoundError(f"{path}: matching ordinary LEF not found: {lef_path}")

    lef_text = lef_path.read_bytes().decode("utf-8")
    macro_matches = list(LEF_MACRO.finditer(lef_text))
    size_matches = list(LEF_SIZE.finditer(lef_text))
    if len(macro_matches) != 1 or macro_matches[0].group(1) != path.stem:
        names = [match.group(1) for match in macro_matches]
        raise ValueError(f"{lef_path}: expected exactly MACRO {path.stem}, found {names}")
    if len(size_matches) != 1:
        raise ValueError(f"{lef_path}: expected one SIZE, found {len(size_matches)}")

    width = Decimal(size_matches[0].group(1))
    height = Decimal(size_matches[0].group(2))
    expected = format_area(width * height)

    area_matches = list(AREA.finditer(text))
    if len(area_matches) != 1:
        raise ValueError(f"{path}: expected one cell area, found {len(area_matches)}")
    current = Decimal(area_matches[0].group(2))
    if current == Decimal(expected):
        return text, None
    if current != 0:
        raise ValueError(
            f"{path}: refusing to overwrite non-zero area {current}; LEF implies {expected}"
        )

    repaired = AREA.sub(
        lambda match: match.group(1) + expected + match.group(3), text, count=1
    )
    return repaired, f"area={expected} um^2 from LEF SIZE {width} BY {height}"


def repair_text(path: Path, original: str) -> tuple[str | None, str]:
    if 'time_unit : "1ns";' not in original:
        raise ValueError(f"{path}: expected time_unit 1ns")
    if "capacitive_load_unit (1,pf);" not in original:
        raise ValueError(f"{path}: expected capacitive_load_unit 1pf")

    bad_slew_count = original.count(BAD_SLEW_AXIS)
    bad_load_count = original.count(BAD_LOAD_AXIS)
    bad_cap_count = len(
        re.findall(r"max_capacitance\s*:\s*368\.64\s*;", original)
    )
    repaired = original
    details: list[str] = []
    if (bad_slew_count, bad_load_count, bad_cap_count) == (8, 8, 1):
        repaired, scaled_counts = scale_delay_values(repaired)
        repaired = repaired.replace(BAD_SLEW_AXIS, GOOD_SLEW_AXIS)
        repaired = repaired.replace(BAD_LOAD_AXIS, GOOD_LOAD_AXIS)
        repaired, replacements = re.subn(
            r"max_capacitance\s*:\s*368\.64\s*;",
            "max_capacitance : 0.36864;",
            repaired,
        )
        if replacements != 1:
            raise ValueError(
                f"Expected one max_capacitance replacement, got {replacements}"
            )
        scaled_details = ", ".join(
            f"{name}={count}" for name, count in sorted(scaled_counts.items())
        )
        details.append(
            "8 slew axes, 8 load axes, 1 max_capacitance; "
            f"scaled values: {scaled_details}"
        )
    elif (bad_slew_count, bad_load_count, bad_cap_count) != (0, 0, 0):
        raise ValueError(
            f"{path}: unexpected repair target counts: "
            f"slew={bad_slew_count}, load={bad_load_count}, max_cap={bad_cap_count}"
        )

    if BAD_SLEW_AXIS in repaired or BAD_LOAD_AXIS in repaired:
        raise ValueError(f"{path}: unnormalized axes remain after repair")

    repaired, bus_width_repairs = repair_address_bus_widths(repaired)
    if bus_width_repairs:
        details.append(f"{bus_width_repairs} address bus bit_width")

    repaired, area_details = repair_area_from_lef(path, repaired)
    if area_details:
        details.append(area_details)

    if repaired == original:
        return None, "already normalized"
    return repaired, "; ".join(details)


def main() -> None:
    if len(sys.argv) == 1:
        paths = [DEFAULT_LIB]
    elif len(sys.argv) == 2 and sys.argv[1] == "--all":
        paths = sorted(DEFAULT_LIB.parent.glob("srambank_*.lib"))
        if not paths:
            raise FileNotFoundError(f"No srambank Liberty files in {DEFAULT_LIB.parent}")
    elif len(sys.argv) == 2:
        paths = [Path(sys.argv[1])]
    else:
        raise SystemExit("usage: fix_sram_lib_units.py [--all | SRAM.lib]")

    # Stage every repair in memory first. No file is written unless all files
    # pass the structure and target-count checks.
    staged: list[tuple[Path, str, str]] = []
    unchanged: list[Path] = []
    for path in paths:
        original = path.read_bytes().decode("utf-8")
        repaired, details = repair_text(path, original)
        if repaired is None:
            unchanged.append(path)
        else:
            staged.append((path, repaired, details))

    for path, repaired, details in staged:
        path.write_bytes(repaired.encode("utf-8"))
        print(f"Normalized {path} in place: {details}.")

    print(
        f"Completed: checked={len(paths)}, modified={len(staged)}, "
        f"already_normalized={len(unchanged)}."
    )


if __name__ == "__main__":
    main()
